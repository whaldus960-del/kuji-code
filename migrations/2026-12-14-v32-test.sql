-- ============================================================================
-- 포코코드 v32 롤백 테스트 — 만료 직전 대기열 보호 8종 + 경계 요청 + 다중 코드
--   2026-12-14 · 실데이터 무변경(전부 트랜잭션 안에서 돌리고 rollback)
--
--   실행 방법
--     begin;
--       select set_config('v32.pin', '<관리자 PIN>', true);   -- PIN 은 파일에 쓰지 않는다
--       ... 이 파일 ...
--     rollback;
--
--   재고(99/99/120/199)와 draws 0건은 그대로 남는다. 대기열이 실제로 켜지지 않는
--   구간이라, 트랜잭션 안에서만 1탄(kyoto) 재고를 5장으로 낮춰 대기열을 켠다.
--   시간은 now()(트랜잭션 시작 시각)가 고정이므로, 만료 상황은 expires_at 을 과거로
--   옮기고 대기열의 joined_at 을 그보다 더 과거로 당겨서 재현한다(= "만료 전에 줄을 섰다").
-- ============================================================================
begin;

create temp table v32_log (no int primary key, name text, result text, detail text) on commit drop;

-- 대기열이 켜지는 구간(1~10장)으로 재고를 낮춘다 (트랜잭션 안에서만)
update ck_prizes set remaining = 0 where series_id = 'kyoto' and grade <> 'last';
update ck_prizes set remaining = 5 where series_id = 'kyoto' and grade = 'M';

-- 테스트 코드 (모두 이 트랜잭션 안에서만 존재)
insert into ck_codes (code, series_id, tickets, used, expires_at) values
  ('POKO-V32A-0001', 'kyoto', 3, 0, now() + interval '30 seconds'),  -- A: 만료 임박 (T1·T2·T6)
  ('POKO-V32B-0001', 'kyoto', 2, 0, now() + interval '30 seconds'),  -- B: 대기 중 만료 (T4·T5)
  ('POKO-V32C-0001', 'kyoto', 2, 0, now() - interval '1 minute'),    -- C: 이미 만료 (예약분 T7·T8)
  ('POKO-V32D-0001', 'kyoto', 2, 0, now() + interval '30 seconds'),  -- D: 대기 중 만료 (T4)
  ('POKO-V32E-0001', 'kyoto', 3, 0, now() + interval '1 hour'),      -- E: 살아 있는 코드 (T9·T10)
  ('POKO-V32F-0001', 'kyoto', 3, 0, now() - interval '1 minute');    -- F: 만료 코드 (T10)

-- ---------------------------------------------------------------- T1
-- 만료 전에 1순위가 되면, 만료 후에도 고정된 2분 보호 안에서는 뽑을 수 있다
do $$
declare
  q jsonb; r jsonb; g_before timestamptz; h_before timestamptz; g_after timestamptz; h_after timestamptz;
begin
  q := ck_queue_join('kyoto', 'S1', 'POKO-V32A-0001');
  if not coalesce((q->>'ok')::boolean, false) then raise exception 'T1 참여 실패: %', q; end if;
  if not coalesce(((q->'queue')->>'turn')::boolean, false) then raise exception 'T1 1순위 아님: %', q; end if;

  select grace_until, head_at into g_before, h_before
    from ck_queue where series_id = 'kyoto' and session_id = 'S1' and status = 'head';
  if g_before is null then raise exception 'T1 grace_until 이 비어 있음'; end if;

  -- '만료 전에 줄을 섰고, 지금 코드가 만료됐다' 상황 만들기
  update ck_codes set expires_at = now() - interval '1 second' where code = 'POKO-V32A-0001';
  update ck_queue set joined_at = now() - interval '1 minute'
   where series_id = 'kyoto' and session_id = 'S1' and status = 'head';

  r := ck_draw('POKO-V32A-0001', 1, 'S1');
  if not coalesce((r->>'ok')::boolean, false) then raise exception 'T1 보호 중 뽑기 거절됨: %', r; end if;
  if not coalesce((r->>'expired_code')::boolean, false) then raise exception 'T1 expired_code 표시 없음: %', r; end if;

  select grace_until, head_at into g_after, h_after
    from ck_queue where series_id = 'kyoto' and session_id = 'S1' and status = 'head';
  if g_after is distinct from g_before then raise exception 'T1 보호 시각이 연장됨(고정 실패): % -> %', g_before, g_after; end if;
  if h_after is distinct from h_before then raise exception 'T1 head_at 이 갱신됨(고정 실패): % -> %', h_before, h_after; end if;

  insert into v32_log values (1, 'T1 만료 전 1순위 → 만료 후 보호 내 뽑기', 'PASS',
    format('뽑기 성공 · 등급 %s · grace 고정 유지 · left %s', r->>'grade', r->>'left'));
end $$;

-- ---------------------------------------------------------------- T2
-- 보호 시각이 지나면 잔여 횟수가 남아 있어도 만료로 처리된다
do $$
declare r jsonb; q jsonb;
begin
  update ck_queue set grace_until = clock_timestamp() - interval '1 second'
   where series_id = 'kyoto' and session_id = 'S1' and status = 'head';

  r := ck_draw('POKO-V32A-0001', 2, 'S1');
  if coalesce((r->>'ok')::boolean, false) then raise exception 'T2 보호 종료 후에도 뽑힘: %', r; end if;
  if r->>'reason' is distinct from 'expired' then raise exception 'T2 기대=expired 실제=%', r; end if;
  if coalesce((r->>'left')::int, 0) <= 0 then raise exception 'T2 잔여 횟수가 남아 있어야 함: %', r; end if;

  q := ck_queue_status('kyoto', 'S1');
  if coalesce((q->>'joined')::boolean, false) then raise exception 'T2 보호 종료 후에도 자리 유지: %', q; end if;

  insert into v32_log values (2, 'T2 보호 종료 후 만료 처리(잔여 남음)', 'PASS',
    format('reason=%s · 잔여 %s회 · 자리 정리됨', r->>'reason', r->>'left'));
end $$;

-- ---------------------------------------------------------------- T3
-- 만료된 코드는 대기열에 새로 설 수 없다 (만료 후 참여 거절)
do $$
declare q jsonb;
begin
  q := ck_queue_join('kyoto', 'S3', 'POKO-V32C-0001');
  if coalesce((q->>'ok')::boolean, false) then raise exception 'T3 만료 코드 참여가 통과됨: %', q; end if;
  if q->>'reason' is distinct from 'expired' then raise exception 'T3 기대=expired 실제=%', q; end if;
  insert into v32_log values (3, 'T3 만료 코드의 대기열 신규 참여 거절', 'PASS', format('reason=%s', q->>'reason'));
end $$;

-- ---------------------------------------------------------------- T4
-- 만료 전에 줄을 섰더라도 1순위가 아니면(대기 중) 보호 없이 정리된다
do $$
declare q jsonb; r jsonb; st text;
begin
  q := ck_queue_join('kyoto', 'S4', 'POKO-V32B-0001');      -- 1순위가 된다(앞 줄 없음)
  if not coalesce((q->>'ok')::boolean, false) then raise exception 'T4 참여 실패: %', q; end if;
  q := ck_queue_join('kyoto', 'S5', 'POKO-V32D-0001');      -- 뒤에서 대기
  if not coalesce((q->>'ok')::boolean, false) then raise exception 'T4 뒤 참여 실패: %', q; end if;

  -- 두 코드를 만료시키고, 두 세션 모두 '만료 전에 줄을 섰다'로 맞춘다
  update ck_codes set expires_at = now() - interval '1 second'
   where code in ('POKO-V32B-0001', 'POKO-V32D-0001');
  update ck_queue set joined_at = now() - interval '3 minutes'
   where series_id = 'kyoto' and session_id = 'S4' and status = 'head';
  update ck_queue set joined_at = now() - interval '2 minutes'
   where series_id = 'kyoto' and session_id = 'S5' and status = 'waiting';

  -- 상태 조회 → 대기 중(S5)은 보호 없이 만료 정리
  perform ck_queue_state('kyoto', 'S5');
  select status into st from ck_queue
   where series_id = 'kyoto' and session_id = 'S5' order by joined_at desc limit 1;
  if st is distinct from 'expired' then raise exception 'T4 대기 중 만료가 정리되지 않음: status=%', st; end if;

  r := ck_draw('POKO-V32D-0001', 3, 'S5');
  if r->>'reason' is distinct from 'expired' then raise exception 'T4 대기 세션의 만료 뽑기 기대=expired 실제=%', r; end if;

  insert into v32_log values (4, 'T4 대기 중(waiting) 만료는 보호 없음', 'PASS',
    format('대기 자리 status=%s · 뽑기 reason=%s', st, r->>'reason'));
end $$;

-- ---------------------------------------------------------------- T5
-- 보호는 '그 코드 · 그 세션'에만 적용된다 (다른 세션은 같은 코드라도 거절)
do $$
declare q jsonb; r jsonb; r2 jsonb; g timestamptz;
begin
  -- S4 는 B 코드 1순위로 보호 유지 중 (만료 전에 줄을 섰고 grace 가 살아 있다)
  update ck_queue set grace_until = clock_timestamp() + interval '90 seconds'
   where series_id = 'kyoto' and session_id = 'S4' and status = 'head';
  select grace_until into g from ck_queue where series_id='kyoto' and session_id='S4' and status='head';

  -- 다른 세션 SX 가 같은 코드 B 로 뽑기 시도 → 거절
  r := ck_draw('POKO-V32B-0001', 4, 'SX');
  if r->>'reason' is distinct from 'expired' then raise exception 'T5 다른 세션에 보호가 적용됨: %', r; end if;

  -- 보호 중인 S4 는 같은 코드로 뽑을 수 있어야 한다
  q := ck_queue_state('kyoto', 'S4');
  if not coalesce((q->>'turn')::boolean, false) then raise exception 'T5 보호 세션이 1순위가 아님: %', q; end if;
  r2 := ck_draw('POKO-V32B-0001', 4, 'S4');
  if not coalesce((r2->>'ok')::boolean, false) then raise exception 'T5 보호 세션 뽑기 실패: %', r2; end if;

  insert into v32_log values (5, 'T5 보호는 해당 코드·해당 세션에만', 'PASS',
    format('다른 세션 reason=%s · 보호 세션 성공(grace %s, 남은 %s초)', r->>'reason', g, q->>'expires_in'));
end $$;

-- ---------------------------------------------------------------- T6
-- 보호가 끝난 세션은 그 코드로 다시 뽑을 수 없다
do $$
declare r jsonb;
begin
  r := ck_draw('POKO-V32A-0001', 5, 'S1');   -- S1 의 A 코드는 T2 에서 보호가 끝났다
  if r->>'reason' is distinct from 'expired' then raise exception 'T6 기대=expired 실제=%', r; end if;
  insert into v32_log values (6, 'T6 보호 종료 세션의 재시도 거절', 'PASS', format('reason=%s', r->>'reason'));
end $$;

-- ---------------------------------------------------------------- T7
-- 예약분: 만료됐어도 보호 시간이 남은 코드는 발급 가능 수량에서 계속 차감된다
do $$
declare v_base int; v_res int; v_rem int; s jsonb; iss jsonb; pin text := coalesce(current_setting('v32.pin', true), '');
begin
  update ck_queue set status = 'done' where series_id = 'kyoto';
  v_base := ck_reserved_qty('kyoto');

  -- C 코드(2회, 이미 만료)에 1순위 보호를 만들어 둔다
  insert into ck_queue (series_id, session_id, code, status, head_at, grace_until, seen_at)
  values ('kyoto', 'S7', 'POKO-V32C-0001', 'head', clock_timestamp(), clock_timestamp() + interval '90 seconds', clock_timestamp());

  v_res := ck_reserved_qty('kyoto');
  select coalesce(sum(remaining),0)::int into v_rem from ck_prizes where series_id='kyoto' and grade<>'last';

  if v_res is distinct from v_base + 2 then
    raise exception 'T7 보호 중 코드의 예약분이 반영되지 않음: base=% after=%', v_base, v_res;
  end if;

  if pin <> '' then
    s := ck_admin_stats(pin, 'v32-test');
    iss := ck_admin_issue(pin, 'kyoto', 1, 'v32test', 'V32-TEST', null, 1, 'v32-test');
    if coalesce((s->>'ok')::boolean, false) is not true then raise exception 'T7 ck_admin_stats 실패: %', s; end if;
    if iss->>'reason' is distinct from 'over_capacity' then raise exception 'T7 발급 한도 검사 기대=over_capacity 실제=%', iss; end if;
    if (iss->>'reserved')::int is distinct from (select (x->>'reserved')::int from jsonb_array_elements(s->'series') x where x->>'id' = 'kyoto') then
      raise exception 'T7 stats/issue 예약분 불일치: issue=% stats=%', iss->>'reserved', s->'series';
    end if;
    if (iss->>'reserved')::int is distinct from v_res then
      raise exception 'T7 issue 예약분 기대=% 실제=%', v_res, iss->>'reserved';
    end if;
    insert into v32_log values (7, 'T7 보호 중 코드 예약분 유지 + stats/issue 동일 기준', 'PASS',
      format('reserved %s → %s · remaining %s · issue available %s', v_base, v_res, v_rem, iss->>'available'));
  else
    insert into v32_log values (7, 'T7 보호 중 코드 예약분 유지', 'PASS',
      format('reserved %s → %s (PIN 미설정으로 관리자 함수 검사 생략)', v_base, v_res));
  end if;
end $$;

-- ---------------------------------------------------------------- T8
-- 보호 시간이 끝나면 예약분이 풀린다
do $$
declare v_before int; v_after int;
begin
  select ck_reserved_qty('kyoto') into v_before;
  update ck_queue set grace_until = clock_timestamp() - interval '1 second'
   where series_id = 'kyoto' and session_id = 'S7';
  select ck_reserved_qty('kyoto') into v_after;
  if v_after >= v_before then raise exception 'T8 보호 종료 후 예약분이 풀리지 않음: % -> %', v_before, v_after; end if;
  insert into v32_log values (8, 'T8 보호 종료 후 예약분 해제', 'PASS', format('reserved %s → %s', v_before, v_after));
end $$;

-- ---------------------------------------------------------------- T9 (경계)
-- 같은 번호에 대한 경계 요청: 먼저 뽑은 쪽만 성공하고 뒤 요청은 ticket_taken
do $$
declare q jsonb; r1 jsonb; r2 jsonb;
begin
  update ck_queue set status = 'done' where series_id = 'kyoto';
  q := ck_queue_join('kyoto', 'S9', 'POKO-V32E-0001');
  if not coalesce((q->>'ok')::boolean, false) then raise exception 'T9 참여 실패: %', q; end if;
  r1 := ck_draw('POKO-V32E-0001', 7, 'S9');
  if not coalesce((r1->>'ok')::boolean, false) then raise exception 'T9 첫 요청 실패: %', r1; end if;
  r2 := ck_draw('POKO-V32E-0001', 7, 'S9');
  if r2->>'reason' is distinct from 'ticket_taken' then raise exception 'T9 중복 번호 기대=ticket_taken 실제=%', r2; end if;
  insert into v32_log values (9, 'T9 같은 번호 경계 요청', 'PASS',
    format('첫 요청 성공(No.%s) · 둘째 reason=%s', r1->>'ticket_no', r2->>'reason'));
end $$;

-- ---------------------------------------------------------------- T10 (다중 코드)
-- 한 세션에 살아 있는 코드와 만료된 코드가 섞였을 때: 살아 있는 코드로는 뽑히고 만료 코드는 거절
do $$
declare a jsonb; b jsonb; r jsonb; d jsonb;
begin
  update ck_queue set status = 'done' where series_id = 'kyoto';
  a := ck_redeem('POKO-V32E-0001', 'S10');
  b := ck_redeem('POKO-V32F-0001', 'S10');
  if not coalesce((a->>'ok')::boolean, false) then raise exception 'T10 살아 있는 코드 확인 실패: %', a; end if;
  if b->>'reason' is distinct from 'expired' then raise exception 'T10 만료 코드 기대=expired 실제=%', b; end if;

  r := ck_draw('POKO-V32F-0001', 8, 'S10');
  if r->>'reason' is distinct from 'expired' then raise exception 'T10 만료 코드 뽑기 기대=expired 실제=%', r; end if;

  -- 살아 있는 코드는 그대로 뽑힌다 (남은 횟수 2회)
  d := ck_draw('POKO-V32E-0001', 8, 'S10');
  if not coalesce((d->>'ok')::boolean, false) then raise exception 'T10 살아 있는 코드 뽑기 실패: %', d; end if;
  -- T9 에서 1회 뽑았으므로(E: 3회 중 1회 사용) 남은 횟수는 1회다
  if (d->>'left')::int is distinct from 1 then raise exception 'T10 남은 횟수 기대=1 실제=%', d->>'left'; end if;

  insert into v32_log values (10, 'T10 다중 코드(살아 있음+만료) 혼합', 'PASS',
    format('만료 코드 reason=%s · 살아 있는 코드 성공(left %s)', b->>'reason', d->>'left'));
end $$;

-- ---------------------------------------------------------------- T11 (발급 24시간)
-- 24시간 기준은 '잔여 재고'가 아니라 '판매 가능 수량'(재고-예약-이번 발급) 10장 이하다
--   예: 재고 50장 · 미사용 예약 40개 · 신규 1개 발급 → 50-40-1 = 9 ≤ 10 → 24시간
do $$
declare pin text := coalesce(current_setting('v32.pin', true), ''); r jsonb; v_res int;
begin
  if pin = '' then
    insert into v32_log values (11, 'T11 24시간 기준 = 판매 가능 수량', 'SKIP', 'PIN 미설정');
    return;
  end if;

  -- 이 시리즈의 '실제 코드'(CHII-TEST-*·POKO-7J9J-*)는 트랜잭션 안에서만 만료로 돌려 예약분에서 뺀다
  update ck_codes set expires_at = now() - interval '1 hour'
   where series_id = 'kyoto' and code <> all (array['POKO-V32C-0001']);
  delete from ck_codes where code like 'POKO-V32%';
  -- ck_codes.tickets 는 (1,3,5,10) 만 허용되므로 10회짜리 4개로 예약 40회를 만든다
  insert into ck_codes (code, series_id, tickets, used, expires_at) values
    ('POKO-V32R-0001', 'kyoto', 10, 0, now() + interval '3 days'),
    ('POKO-V32R-0002', 'kyoto', 10, 0, now() + interval '3 days'),
    ('POKO-V32R-0003', 'kyoto', 10, 0, now() + interval '3 days'),
    ('POKO-V32R-0004', 'kyoto', 10, 0, now() + interval '3 days');

  v_res := ck_reserved_qty('kyoto');
  if v_res <> 40 then raise exception 'T11 예약분 준비 실패: %', v_res; end if;

  update ck_prizes set remaining = 0 where series_id = 'kyoto' and grade <> 'last';
  update ck_prizes set remaining = 50 where series_id = 'kyoto' and grade = 'M';

  r := ck_admin_issue(pin, 'kyoto', 1, 'v32test', 'V32-T11', null, 1, 'v32-test');
  if not coalesce((r->>'ok')::boolean, false) then raise exception 'T11 발급 실패: %', r; end if;
  if (r->>'expires_hours')::int is distinct from 24 then
    raise exception 'T11 재고 50·예약 40·1개 발급 → 24시간이어야 함(실제 %시간, available_after=%)',
      r->>'expires_hours', r->>'available_after';
  end if;
  insert into v32_log values (11, 'T11 24시간 기준 = 판매 가능 수량', 'PASS',
    format('재고 50 · 예약 40 · 1개 발급 → available_after %s → %s시간', r->>'available_after', r->>'expires_hours'));
end $$;

-- ---------------------------------------------------------------- T12 (경계 10/11)
-- 판매 가능 수량이 딱 10장이면 24시간, 11장이면 72시간
do $$
declare pin text := coalesce(current_setting('v32.pin', true), ''); r jsonb; v_res int;
begin
  if pin = '' then
    insert into v32_log values (12, 'T12 판매 가능 수량 경계(10/11)', 'SKIP', 'PIN 미설정');
    return;
  end if;

  update ck_codes set revoked = true where code like 'POKO-V32%';   -- 직전 발급분을 예약에서 뺀다
  v_res := ck_reserved_qty('kyoto');

  -- 경계 ①: 발급 후 판매 가능 10장 → 24시간
  update ck_prizes set remaining = v_res + 11 where series_id = 'kyoto' and grade = 'M';
  r := ck_admin_issue(pin, 'kyoto', 1, 'v32test', 'V32-T12a', null, 1, 'v32-test');
  if (r->>'expires_hours')::int is distinct from 24 then
    raise exception 'T12 경계10 기대=24 실제=% (available_after=%)', r->>'expires_hours', r->>'available_after';
  end if;

  -- 경계 ②: 발급 후 판매 가능 11장 → 72시간
  update ck_codes set revoked = true where code like 'POKO-V32%';
  v_res := ck_reserved_qty('kyoto');
  update ck_prizes set remaining = v_res + 12 where series_id = 'kyoto' and grade = 'M';
  r := ck_admin_issue(pin, 'kyoto', 1, 'v32test', 'V32-T12b', null, 1, 'v32-test');
  if (r->>'expires_hours')::int is distinct from 72 then
    raise exception 'T12 경계11 기대=72 실제=% (available_after=%)', r->>'expires_hours', r->>'available_after';
  end if;

  insert into v32_log values (12, 'T12 판매 가능 수량 경계(10/11)', 'PASS',
    format('발급 후 10장 → 24시간 · 11장 → 72시간 (마지막 available_after=%s)', r->>'available_after'));
end $$;

select no, name, result, detail from v32_log order by no;

rollback;