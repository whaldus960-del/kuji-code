-- v17 대기열 '코드 1개 = 1자리' 롤백 테스트 (실데이터 무변경)
-- 라이브 재고가 99장 이상이라 대기열이 꺼져 있으므로, 트랜잭션 안에서만 재고를 10장으로 낮춰 검증하고 되돌린다.
begin;

update ck_prizes set remaining = 0 where series_id = 'kyoto' and grade <> 'last';
update ck_prizes set remaining = 10 where series_id = 'kyoto' and grade = 'A';

do $$
declare
  a jsonb; b jsonb; c jsonb; d jsonb; e jsonb; g jsonb; r jsonb; st jsonb;
begin
  -- 1) 첫 참여
  a := ck_queue_join('kyoto', 'tA', 'CHII-TEST-0001');
  if not coalesce((a->>'ok')::bool, false) then raise exception 'A(첫 참여) 실패: %', a; end if;
  if not coalesce(((a->'queue')->>'joined')::bool, false) then raise exception 'A 가 대기열에 없음: %', a; end if;

  -- 2) 같은 코드, 다른 세션 → code_in_use
  b := ck_queue_join('kyoto', 'tB', 'CHII-TEST-0001');
  if b->>'reason' is distinct from 'code_in_use' then raise exception 'B(중복 코드) 기대=code_in_use 실제=%', b; end if;

  -- 3) 같은 세션 재요청 → 그대로 유지
  c := ck_queue_join('kyoto', 'tA', 'CHII-TEST-0001');
  if not coalesce((c->>'ok')::bool, false) then raise exception 'C(같은 세션 재요청) 실패: %', c; end if;

  -- 4) 다른 코드, 다른 세션 → 정상 참여
  d := ck_queue_join('kyoto', 'tB', 'CHII-TEST-0002');
  if not coalesce((d->>'ok')::bool, false) then raise exception 'D(다른 코드) 실패: %', d; end if;

  -- 5) 코드 없는 참여 → no_code
  e := ck_queue_join('kyoto', 'tE', null);
  if e->>'reason' is distinct from 'no_code' then raise exception 'E(코드 없음) 기대=no_code 실제=%', e; end if;

  -- 6) ck_redeem 이 거절 사유를 함께 전달
  r := ck_redeem('CHII-TEST-0001', 'tB');
  if not coalesce((r->>'ok')::bool, false) then raise exception 'R(코드 확인) 실패: %', r; end if;
  if r->>'queue_reason' is distinct from 'code_in_use' then raise exception 'R queue_reason 기대=code_in_use 실제=%', r; end if;

  -- 7) 5분 넘게 조용한 자리는 상태 조회 때 만료되고, 같은 코드로 새 세션이 들어온다
  update ck_queue set seen_at = clock_timestamp() - interval '6 minutes' where session_id = 'tA';
  st := ck_queue_status('kyoto', 'tB');
  g := ck_queue_join('kyoto', 'tC', 'CHII-TEST-0001');
  if not coalesce((g->>'ok')::bool, false) then raise exception 'G(만료 후 재참여) 실패: %', g; end if;

  raise notice 'v17 queue lock test PASS · 상태=%', st;
end $$;

select 'PASS' as result;
rollback;
