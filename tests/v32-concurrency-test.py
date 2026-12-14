#!/usr/bin/env python3
"""v32 경계 동시 요청 테스트 — 같은 번호를 두 세션이 '동시에' 뽑을 때 한 쪽만 성공하는지.

· 실 서비스와 같은 경로(Supabase REST /rpc)로 anon 키를 써서 동시에 두 번 호출한다.
· 대기열이 필요 없는 구간(3탄 enima, 잔여 120장)에서만 돌린다 → 공개 화면 수치가 잠깐 바뀌어도
  바로 원상복구한다.
· 테스트 코드는 POKO-V32 로 시작하고, 끝나면 ck_draws·ck_codes·ck_queue 를 지우고
  ck_prizes.remaining 을 호출 전 스냅샷 값으로 되돌린 뒤 검증한다.
"""
import json, sys, threading, urllib.request, urllib.error

SB = "https://upkwqbooknasjqdjmjhb.supabase.co"
ANON = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InVwa3dxYm9va25hc2pxZGptamhiIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTU3OTkzMTIsImV4cCI6MjExMTM3NTMxMn0.-pjM_D-mCs7JP88f2v-diApkl33GMHErG6l4JGPu0zQ"
HDR = {"apikey": ANON, "Authorization": "Bearer " + ANON, "Content-Type": "application/json"}


def rpc(fn, args, timeout=20):
    req = urllib.request.Request(SB + "/rest/v1/rpc/" + fn, data=json.dumps(args).encode(),
                                 headers=HDR, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        return {"__http": e.code, "body": e.read().decode()[:400]}


def sql(q):
    """Management API 쿼리(마이그레이션/검증용). _sq.sh 와 같은 경로."""
    pat = open("/workspace/.secrets/supabase-pat.txt").read().strip()
    req = urllib.request.Request(
        "https://api.supabase.com/v1/projects/upkwqbooknasjqdjmjhb/database/query",
        data=json.dumps({"query": q}).encode(),
        headers={"Authorization": "Bearer " + pat, "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode()
            return json.loads(body) if body.strip() else []
    except urllib.error.HTTPError as e:
        raise SystemExit("SQL ERROR: " + e.read().decode()[:800])


def snapshot():
    rows = sql("select series_id, grade, remaining from ck_prizes order by series_id, grade")
    return {(r["series_id"], r["grade"]): r["remaining"] for r in rows}


def totals():
    rows = sql("""select series_id, sum(remaining) filter (where grade<>'last')::int as rem,
                       sum(total) filter (where grade<>'last')::int as tot
                from ck_prizes group by 1 order by 1""")
    return {r["series_id"]: f"{r['rem']}/{r['tot']}" for r in rows}


def check_state(before):
    after = snapshot()
    bad = {k: (before[k], after.get(k)) for k in before if before[k] != after.get(k)}
    totals = sql("""select series_id, sum(remaining) filter (where grade<>'last') as rem
                    from ck_prizes group by 1 order by 1""")
    draws = sql("select count(*)::int as c from ck_draws")[0]["c"]
    left = sql("select count(*)::int as c from ck_codes where code like 'POKO-V32%'")[0]["c"]
    return bad, {r["series_id"]: r["rem"] for r in totals}, draws, left


def main():
    before = snapshot()
    draws_before = sql("select count(*)::int as c from ck_draws")[0]["c"]
    print("stock before:", totals(), "| total draws:", draws_before)

    # 3탄(enima) 잔여 120장 — 대기열이 켜지지 않는 구간
    free = sql("""select g as n from generate_series(1,120) g
                  where not exists (select 1 from ck_draws d
                                     where d.series_id='enima' and d.ticket_no=g)
                  order by random() limit 1""")
    no = free[0]["n"]
    sql("""insert into ck_codes (code, series_id, tickets, used, expires_at) values
             ('POKO-V32P-0001','enima',3,0, now() + interval '1 hour'),
             ('POKO-V32P-0002','enima',3,0, now() + interval '1 hour')""")

    results = {}

    def shot(tag, code, sess):
        results[tag] = rpc("ck_draw", {"p_code": code, "p_ticket_no": no, "p_session": sess})

    t1 = threading.Thread(target=shot, args=("A", "POKO-V32P-0001", "PAR-A"))
    t2 = threading.Thread(target=shot, args=("B", "POKO-V32P-0002", "PAR-B"))
    t1.start(); t2.start(); t1.join(); t2.join()
    print(f"같은 번호 {no} 동시 요청 결과:")
    for k in ("A", "B"):
        r = results[k]
        print("  ", k, "→", ("ok No.%s %s" % (r.get("ticket_no"), r.get("grade"))) if r.get("ok")
              else ("reason=%s" % r.get("reason") or r))

    oks = [k for k in results if results[k].get("ok")]
    fails = [k for k in results if not results[k].get("ok")]
    ok_pass = len(oks) == 1 and all(results[k].get("reason") == "ticket_taken" for k in fails)

    # 원상복구 — 이 스크립트가 만든 행만 지우고 재고를 스냅샷으로 되돌린다
    sql("begin;"
        "delete from ck_draws where code like 'POKO-V32%';"
        "delete from ck_queue where session_id like 'PAR-%';"
        "delete from ck_codes where code like 'POKO-V32%';"
        + "".join(
            "update ck_prizes set remaining = %d where series_id = '%s' and grade = '%s';"
            % (v, k[0], k[1]) for k, v in before.items())
        + "commit;")

    bad, totals_after, draws, leftover = check_state(before)
    print("stock after :", totals_after, "| total draws:", draws, "| 남은 테스트코드:", leftover)
    print("재고 불일치:", bad if bad else "없음")

    same_draws = (draws == draws_before)
    ok_all = ok_pass and not bad and same_draws and leftover == 0
    print("\nRESULT:", "PASS" if ok_all else "FAIL")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
