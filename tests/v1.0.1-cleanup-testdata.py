#!/usr/bin/env python3
"""v1.0.1 — 실DB 테스트 데이터 정리 + 재고 원복 + 전수 대조

대상: CHII-TEST-0001~0005 · POKO-7J9J-T6T3 · POKO-PN3Q-GXMK · POKO-HNR8-PFVN (8건)

  1) 사전 조회(SELECT) — 코드·연결된 ck_draws·ck_queue 정체 확인
  2) 트랜잭션 롤백 시험 — ck_queue → ck_draws → ck_codes 삭제 순서가 외래키에 걸리지 않는지
  3) 실제 삭제 + ck_prizes.remaining 원복, 트랜잭션 안에서 전수 대조 후 커밋
  4) 커밋 후 다시 전수 대조

  --apply 없이 실행하면 1)·2)만 하고 끝난다(데이터 변화 없음).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../tools")
import _sqhelper  # noqa: E402

TARGETS = [
    "CHII-TEST-0001", "CHII-TEST-0002", "CHII-TEST-0003", "CHII-TEST-0004", "CHII-TEST-0005",
    "POKO-7J9J-T6T3", "POKO-PN3Q-GXMK", "POKO-HNR8-PFVN",
]
IN_LIST = ",".join("'%s'" % c for c in TARGETS)

RECONCILE = """
  select s.id as series_id, s.vol,
         coalesce(p.rem, 0)::int as remaining,
         coalesce(p.tot, 0)::int as total,
         coalesce(d.c, 0)::int as draws,
         (coalesce(p.rem, 0) + coalesce(d.c, 0))::int as sum_check
  from ck_series s
  left join (select series_id, sum(remaining) as rem, sum(total) as tot
               from ck_prizes where grade <> 'last' group by 1) p on p.series_id = s.id
  left join (select series_id, count(*) as c from ck_draws group by 1) d on d.series_id = s.id
  order by s.vol
"""


def show(title, q):
    print("\n--- " + title)
    r = _sqhelper.sql(q)
    if isinstance(r, dict):
        print("ERR:", json.dumps(r, ensure_ascii=False)[:600])
        return r
    for row in r:
        print("  " + json.dumps(row, ensure_ascii=False))
    return r


def pre_state():
    show("대상 코드", f"""
      select c.code, c.series_id, c.tickets, c.used, c.revoked, c.memo, c.expires_at,
             (select count(*) from ck_draws d where d.code = c.code) as draws
      from ck_codes c where c.code in ({IN_LIST}) order by c.code""")
    show("연결된 ck_draws", f"""
      select d.code, d.series_id, d.grade, d.ticket_no, d.prize_name, d.drawn_at
      from ck_draws d where d.code in ({IN_LIST}) order by d.drawn_at""")
    show("ck_queue 정체 (code is null 포함)", """
      select id, series_id, session_id, code, status, joined_at, head_at, grace_until
      from ck_queue order by joined_at""")


def reconcile(title):
    rows = show(title, RECONCILE)
    ok = True
    if isinstance(rows, list):
        for r in rows:
            good = r["remaining"] + r["draws"] == r["total"]
            if not good:
                ok = False
            print("     -> %s: %d + %d = %d / %d %s" % (
                r["series_id"], r["remaining"], r["draws"], r["remaining"] + r["draws"],
                r["total"], "OK" if good else "MISMATCH"))
    else:
        ok = False
    return ok


def main():
    apply = "--apply" in sys.argv
    print("=== 1) 사전 조회")
    pre_state()

    print("\n=== 2) 트랜잭션 롤백 시험 (ck_queue → ck_draws → ck_codes)")
    trial = f"""
    begin;
      delete from ck_queue where code in ({IN_LIST});
      delete from ck_draws  where code in ({IN_LIST});
      delete from ck_codes  where code in ({IN_LIST});
      select (select count(*) from ck_codes where code in ({IN_LIST}))::int as codes_left,
             (select count(*) from ck_draws where code in ({IN_LIST}))::int as draws_left;
    rollback;
    """
    r = _sqhelper.sql(trial)
    print("  결과:", json.dumps(r, ensure_ascii=False)[:400])
    show("롤백 후 대상 코드 수(그대로여야 함)",
         f"select count(*)::int as codes from ck_codes where code in ({IN_LIST})")

    if not apply:
        print("\n(--apply 없이 실행 — 여기까지. 데이터 변화 없음)")
        return 0

    print("\n=== 3) 실제 삭제 + 재고 원복 (한 트랜잭션 · 대조 실패 시 자동 롤백)")
    body = f"""
    begin;
      -- 되돌릴 재고를 먼저 계산해 둔다 (당첨 내역을 지운 뒤에는 셀 수 없다)
      create temp table _restore on commit drop as
        select series_id, grade, count(*)::int as c
          from ck_draws where code in ({IN_LIST}) group by 1, 2;

      delete from ck_queue where code in ({IN_LIST});
      delete from ck_draws  where code in ({IN_LIST});

      -- 지운 코드의 당첨 내역만큼 박스 재고를 되돌린다 (라스트상 보너스 포함)
      update ck_prizes p
         set remaining = p.remaining + x.c
        from _restore x
       where p.series_id = x.series_id and p.grade = x.grade;

      delete from ck_codes where code in ({IN_LIST});

      do $guard$
      declare bad text;
      begin
        select string_agg(format('%s:%s+%s<>%s', s.id, coalesce(p.rem,0), coalesce(d.c,0), coalesce(p.tot,0)), ', ')
          into bad
          from ck_series s
          left join (select series_id, sum(remaining) rem, sum(total) tot
                       from ck_prizes where grade <> 'last' group by 1) p on p.series_id = s.id
          left join (select series_id, count(*) c from ck_draws group by 1) d on d.series_id = s.id
         where coalesce(p.rem,0) + coalesce(d.c,0) <> coalesce(p.tot,0);
        if bad is not null then
          raise exception 'RECONCILE_FAIL %', bad;
        end if;
        if exists (select 1 from ck_codes where code in ({IN_LIST})) then
          raise exception 'CODES_LEFT';
        end if;
      end
      $guard$;
    commit;
    """
    r = _sqhelper.sql(body)
    if isinstance(r, dict):
        print("  커밋 실패(자동 롤백됨):", json.dumps(r, ensure_ascii=False)[:600])
        return 2
    print("  커밋 완료:", json.dumps(r, ensure_ascii=False)[:300])

    print("\n=== 4) 커밋 후 전수 대조")
    reconcile("[시리즈별 remaining + draws = total]")
    show("전체 카운트", """
      select (select count(*) from ck_codes)::int as codes,
             (select count(*) from ck_codes where code in (""" + IN_LIST + """))::int as test_codes,
             (select count(*) from ck_draws)::int as draws,
             (select count(*) from ck_queue)::int as queue,
             (select count(*) from ck_admin_fails)::int as admin_fails""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
