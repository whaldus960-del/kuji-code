-- v1.0.1 — 만료 2분 보호 중 새로고침 복원 테스트 (전부 롤백되는 한 트랜잭션 안에서 실행)
--   do 블록 안에서만 데이터를 만들고, 마지막에 raise exception 으로 결과를 돌려주며 전부 되돌린다.
--   실서비스 데이터에는 아무 변화가 남지 않는다.
do $test$
declare
  v_res jsonb;
  c1 jsonb; c2 jsonb; c3 jsonb; d1 jsonb; q1 jsonb; q2 jsonb;
  v_code text := 'POKO-V101-PROT';
  v_sid  text := 'v101-protect-session';
begin
  -- 라스트 10장 구간으로 만들기 (usagi 판 — 트랜잭션 안에서만 바뀐다)
  update ck_prizes set remaining = 4 where series_id = 'usagi' and grade = 'A';
  update ck_prizes set remaining = 0 where series_id = 'usagi' and grade <> 'A';

  -- 사용기한이 이미 지난 코드 + 만료 전에 1순위가 된 대기열 행(보호 90초 남음)
  insert into ck_codes (code, series_id, tickets, used, expires_at, memo)
  values (v_code, 'usagi', 1, 0, now() - interval '60 seconds', 'v101-protect-test');

  insert into ck_queue (series_id, session_id, code, status, joined_at, head_at, grace_until)
  values ('usagi', v_sid, v_code, 'head',
          now() - interval '5 minutes', now() - interval '1 minute', now() + interval '90 seconds');

  -- 1) 보호 시간 안에서 새로고침(=ck_redeem 재호출) → 만료가 아니라 정상 진행 응답
  c1 := ck_redeem(v_code, v_sid);
  q1 := ck_queue_state('usagi', v_sid);

  -- 2) 그 상태에서 실제 뽑기 → 성공해야 한다(보호로 뽑은 것이므로 expired_code=true)
  d1 := ck_draw(v_code, null, v_sid);
  q2 := ck_queue_state('usagi', v_sid);

  -- 3) 보호 시간이 끝난 뒤 같은 세션이 다시 호출 → expired
  update ck_queue set grace_until = now() - interval '1 second'
   where series_id = 'usagi' and session_id = v_sid;
  c2 := ck_redeem(v_code, v_sid);

  -- 4) 다른 세션은 보호를 받지 못한다 → expired
  c3 := ck_redeem(v_code, 'v101-other-session');

  v_res := jsonb_build_object(
    'protected_ok',        c1 ->> 'ok',
    'protected_status',    c1 ->> 'status',
    'protected_flag',      c1 ->> 'protected',
    'protected_grace',     (c1 ->> 'grace_until') is not null,
    'protected_left',      c1 ->> 'left',
    'protected_tickets',   c1 ->> 'tickets',
    'protected_stock',     c1 ->> 'series_remaining',
    'protected_queue_turn', coalesce((c1 -> 'queue') ->> 'turn', 'null'),
    'queue_turn_after_state', q1 ->> 'turn',
    'draw_ok',             d1 ->> 'ok',
    'draw_expired_code',   d1 ->> 'expired_code',
    'queue_turns_after_draw', q2 ->> 'turns',
    'after_grace_ok',      c2 ->> 'ok',
    'after_grace_reason',  c2 ->> 'reason',
    'after_grace_protected', c2 ->> 'protected',
    'other_session_ok',    c3 ->> 'ok',
    'other_session_reason', c3 ->> 'reason'
  );

  raise exception 'V101_PROTECT_RESULT %', v_res::text;
end
$test$;
