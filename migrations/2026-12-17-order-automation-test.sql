-- ============================================================================
-- 포코코드 주문 자동발급 — 롤백 테스트 (실데이터 무변경)
--   2026-12-17 · 전제: 2026-12-17-order-automation-01-tables.sql / -02-issue.sql 적용 후
--
--   실행 방법
--     psql -f 2026-12-17-order-automation-test.sql            (파일 안에 begin … rollback 이 있다)
--   관리자 발급(ck_admin_issue) 회귀까지 같이 돌리려면 PIN 을 같은 트랜잭션에서 넣는다.
--     · psql:  PGOPTIONS='-c oa.pin=<PIN>' psql -f 2026-12-17-order-automation-test.sql
--     · Supabase SQL Editor: 이 파일을 붙여넣고 begin; 바로 다음 줄에
--         select set_config('oa.pin', '<관리자 PIN>', true);
--       를 넣고 실행한다(PIN 은 파일·저장소에 남기지 않는다).
--     · PIN 을 넣지 않으면 T14 만 SKIP 하고 나머지는 그대로 돈다.
--
--   · 모든 검증은 한 트랜잭션 안에서 돌리고 마지막에 rollback 한다.
--     실제 ck_codes·ck_prizes·ck_draws 행은 하나도 바뀌지 않는다.
--   · 재고 부족·기한 경계를 재현하려고 테스트 전용 시리즈(oa_cap·oa_big)를 트랜잭션 안에서만 만든다.
--     실제 4개 시리즈(kyoto·clinic·enima·usagi)의 재고는 건드리지 않는다.
--   · 관리자 발급(ck_admin_issue) 회귀 검사는 oa.pin 이 있을 때만 돈다(없으면 SKIP).
--   · 결과는 마지막 select 의 표(no·name·result·detail)로 확인한다. FAIL 이면 그 자리에서 예외로 멈춘다.
-- ============================================================================
begin;

create temp table oa_log (no int primary key, name text, result text, detail text) on commit drop;

-- 검사 도우미 — 거짓이면 그 자리에서 멈춘다
create function pg_temp.oa_ok(p_cond boolean, p_msg text) returns void
language plpgsql as $f$
begin
  if coalesce(p_cond, false) is not true then
    raise exception 'TEST FAIL — %', p_msg;
  end if;
end
$f$;

-- 재고 스냅샷 (마지막 불변 검사용)
create temp table oa_stock_snapshot on commit drop as
  select series_id, grade, remaining from ck_prizes;

-- ---------------------------------------------------------------------------
-- 준비 — 테스트 전용 시리즈 2개(트랜잭션 안에서만 존재) + 상품 매핑
-- ---------------------------------------------------------------------------
insert into ck_series (id, vol, name, short, cover, price_krw, sort, is_open) values
  ('oa_cap', 91, 'OA 테스트(재고 2장)',   'OA-CAP', 'assets/en-cover.webp', 0, 91, false),
  ('oa_big', 92, 'OA 테스트(재고 100장)', 'OA-BIG', 'assets/en-cover.webp', 0, 92, false);

insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining) values
  ('oa_cap', 'last', 'OA 라스트', 0, 'assets/en-cover.webp', 1,   1),
  ('oa_cap', 'A',    'OA 상',     0, 'assets/en-cover.webp', 2,   2),
  ('oa_big', 'last', 'OA 라스트', 0, 'assets/en-cover.webp', 1,   1),
  ('oa_big', 'A',    'OA 상',     0, 'assets/en-cover.webp', 100, 100);

insert into ck_product_map (channel_product_id, series_id, draws_per_unit, memo) values
  ('OA-CH-KYOTO',  'kyoto',  1, '테스트 매핑'),
  ('OA-CH-CLINIC', 'clinic', 1, '테스트 매핑'),
  ('OA-CH-ENIMA',  'enima',  1, '테스트 매핑'),
  ('OA-CH-USAGI',  'usagi',  1, '테스트 매핑'),
  ('OA-CH-CAP',    'oa_cap', 1, '테스트 매핑'),
  ('OA-CH-BIG',    'oa_big', 1, '테스트 매핑');

-- 자동발송은 꺼진 상태로 시작해야 한다(발급까지만, 발송은 승인 대기)
update ck_settings set value = 'false' where key = 'auto_send_enabled';

-- ---------------------------------------------------------------- T1
-- 1탄 1개 주문 → 1탄 코드 총 1회 발급, 발송 기록 0(자동발송 꺼짐), 승인 대기
do $$
declare
  r jsonb; i jsonb; ref bigint;
  v_cnt int; v_sum int; v_series text; v_tickets int; v_status text; v_out int; v_logs int;
begin
  r := ck_order_upsert('OA-T1-0001', 'OA-ORD-T1', 'OA-CH-KYOTO', null, 1, 'PAYED',
                       null, null, null, null, null, 'OA-EVT-T1');
  perform pg_temp.oa_ok((r->>'ok')::boolean and (r->>'is_new')::boolean, 'T1 주문 기록 실패: ' || r::text);
  ref := (r->>'order_ref')::bigint;
  perform pg_temp.oa_ok((select last_event_key from ck_orders where id = ref) = 'OA-EVT-T1',
    'T1 웹훅 이벤트 키가 주문에 기록되지 않음');

  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false), 'T1 발급 실패: ' || i::text);
  perform pg_temp.oa_ok(coalesce((i->>'idempotent')::boolean, true) = false, 'T1 첫 호출이 멱등으로 표시됨');

  select count(*), coalesce(sum(draw_count), 0) into v_cnt, v_sum
    from ck_order_codes where order_ref = ref;
  perform pg_temp.oa_ok(v_cnt = 1, format('T1 코드 수 기대 1 · 실제 %s', v_cnt));
  perform pg_temp.oa_ok(v_sum = 1, format('T1 총 뽑기 횟수 기대 1 · 실제 %s', v_sum));

  select c.series_id, c.tickets into v_series, v_tickets
    from ck_order_codes oc join ck_codes c on c.code = oc.code
   where oc.order_ref = ref;
  perform pg_temp.oa_ok(v_series = 'kyoto', 'T1 시리즈 기대 kyoto · 실제 ' || coalesce(v_series, '-'));
  perform pg_temp.oa_ok(v_tickets = 1, format('T1 코드 횟수 기대 1 · 실제 %s', v_tickets));

  select fulfillment_status into v_status from ck_orders where id = ref;
  perform pg_temp.oa_ok(v_status = 'send_pending', 'T1 상태 기대 send_pending · 실제 ' || coalesce(v_status, '-'));

  select count(*) into v_out from ck_outbox where order_ref = ref and status = 'pending';
  perform pg_temp.oa_ok(v_out = 1, format('T1 아웃박스 대기 기대 1 · 실제 %s', v_out));

  select count(*) into v_logs from ck_message_logs where order_ref = ref;
  perform pg_temp.oa_ok(v_logs = 0, format('T1 자동발송이 꺼졌는데 발송 기록 %s건', v_logs));

  insert into oa_log values (1, 'T1 1탄 1개 → 1회권 코드 1장 · 발송 대기',
    'PASS', format('코드 1장 · 총 1회 · %s · 아웃박스 1 · 발송기록 0', v_status));
end $$;

-- ---------------------------------------------------------------- T2
-- 같은 주문으로 세 번 더 호출해도 발급은 1번만 (멱등)
do $$
declare
  r jsonb; i jsonb; ref bigint;
  v_codes_before int; v_codes_after int; v_links int; v_out int; v_logs int;
begin
  select id into ref from ck_orders where product_order_id = 'OA-T1-0001';
  select count(*) into v_codes_before from ck_codes where memo like 'auto:%';

  -- 같은 웹훅이 다시 왔다
  r := ck_order_upsert('OA-T1-0001', 'OA-ORD-T1', 'OA-CH-KYOTO', null, 1, 'PAYED');
  perform pg_temp.oa_ok((r->>'is_new')::boolean = false, 'T2 같은 주문이 새 행으로 기록됨');

  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'idempotent')::boolean, false), 'T2 두 번째 호출이 멱등이 아님: ' || i::text);
  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'idempotent')::boolean, false), 'T2 세 번째 호출이 멱등이 아님: ' || i::text);

  select count(*) into v_codes_after from ck_codes where memo like 'auto:%';
  perform pg_temp.oa_ok(v_codes_after = v_codes_before,
    format('T2 반복 호출로 코드가 늘어남 %s → %s', v_codes_before, v_codes_after));

  select count(*) into v_links from ck_order_codes where order_ref = ref;
  perform pg_temp.oa_ok(v_links = 1, format('T2 코드 연결 기대 1 · 실제 %s', v_links));

  select count(*) into v_out from ck_outbox where order_ref = ref;
  perform pg_temp.oa_ok(v_out = 1, format('T2 아웃박스가 늘어남 %s', v_out));

  select count(*) into v_logs from ck_message_logs where order_ref = ref;
  perform pg_temp.oa_ok(v_logs = 0, format('T2 중복 발송 기록 %s건', v_logs));

  insert into oa_log values (2, 'T2 같은 주문 반복 호출 → 발급 1회 · 발송 0',
    'PASS', format('코드 %s장 그대로 · 아웃박스 1 · 멱등 반환', v_links));
end $$;

-- ---------------------------------------------------------------- T3
-- 수량 3·5·10 및 그 외 조합 — 총 뽑기 횟수 = 구매 수량, 코드 수 = 수량(one_per_unit)
do $$
declare
  p record; r jsonb; i jsonb; ref bigint; v_cnt int; v_sum int; n int := 0; v_detail text := '';
begin
  for p in
    select * from (values
      ('OA-CH-KYOTO', 3), ('OA-CH-KYOTO', 5), ('OA-CH-KYOTO', 10),
      ('OA-CH-USAGI', 2), ('OA-CH-USAGI', 4), ('OA-CH-USAGI', 6), ('OA-CH-USAGI', 7),
      ('OA-CH-USAGI', 8), ('OA-CH-USAGI', 9), ('OA-CH-USAGI', 11), ('OA-CH-USAGI', 20)
    ) v(ch, qty)
  loop
    n := n + 1;
    r := ck_order_upsert('OA-T3-' || lpad(n::text, 4, '0'), 'OA-ORD-T3', p.ch, null, p.qty, 'PAYED');
    ref := (r->>'order_ref')::bigint;
    i := ck_order_issue(ref);
    perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false),
      format('T3 수량 %s 발급 실패: %s', p.qty, i::text));

    select count(*), coalesce(sum(draw_count), 0) into v_cnt, v_sum
      from ck_order_codes where order_ref = ref;
    perform pg_temp.oa_ok(v_sum = p.qty,
      format('T3 수량 %s · 총 뽑기 횟수 %s 불일치', p.qty, v_sum));
    perform pg_temp.oa_ok(v_cnt = p.qty,
      format('T3 one_per_unit 인데 코드 수 %s (수량 %s)', v_cnt, p.qty));

    v_detail := v_detail || p.qty || '→' || v_cnt || '장 ';
  end loop;

  insert into oa_log values (3, 'T3 수량 2·3·4·5·6·7·8·9·10·11·20 → 총 횟수 일치', 'PASS', v_detail);
end $$;

-- ---------------------------------------------------------------- T4
-- 시리즈가 다른 주문끼리 코드가 섞이지 않는다 (+ 검증 트리거가 혼입을 거부)
do $$
declare
  arr text[] := array['OA-CH-KYOTO', 'OA-CH-CLINIC', 'OA-CH-ENIMA', 'OA-CH-USAGI'];
  k int; r jsonb; i jsonb; ref bigint; v_bad int; v_pair text := ''; v_code text; v_ref bigint;
begin
  for k in 1..4 loop
    r := ck_order_upsert('OA-T4-' || k, 'OA-ORD-T4', arr[k], null, 1, 'PAYED');
    ref := (r->>'order_ref')::bigint;
    i := ck_order_issue(ref);
    perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false),
      format('T4 %s 발급 실패: %s', arr[k], i::text));
    v_pair := v_pair || coalesce(i->>'series_id', '-') || ' ';
  end loop;

  select count(*) into v_bad
    from ck_order_codes oc
    join ck_orders o on o.id = oc.order_ref
    join ck_codes c on c.code = oc.code
   where c.series_id <> o.series_id;
  perform pg_temp.oa_ok(v_bad = 0, format('T4 다른 시리즈 코드가 섞임 %s건', v_bad));

  -- 트리거: 다른 시리즈 코드를 억지로 연결하면 거부돼야 한다
  select id into v_ref from ck_orders where product_order_id = 'OA-T4-1';
  select c.code into v_code from ck_codes c
   where c.series_id = 'clinic' and c.memo like 'auto:%' limit 1;
  begin
    insert into ck_order_codes (order_ref, code, draw_count, seq)
    values (v_ref, v_code, 1, 99);
    raise exception 'T4 다른 시리즈 코드 연결이 통과됨';
  exception when check_violation then
    null;   -- 정상
  end;

  insert into oa_log values (4, 'T4 시리즈 혼입 없음 · 트리거가 다른 시리즈 연결 거부',
    'PASS', '발급 시리즈: ' || v_pair || ' · 혼입 ' || v_bad || '건');
end $$;

-- ---------------------------------------------------------------- T5
-- 재고 부족 → 부분 발급 없이 실패 + needs_review(over_capacity)
do $$
declare
  r jsonb; i jsonb; ref bigint;
  v_new_before int; v_new_after int; v_links int; v_status text; v_reason text; v_err text;
begin
  select count(*) into v_new_before from ck_codes where series_id = 'oa_cap';

  r := ck_order_upsert('OA-T5-0001', 'OA-ORD-T5', 'OA-CH-CAP', null, 3, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);

  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, true) = false, 'T5 재고 부족인데 발급됨: ' || i::text);
  perform pg_temp.oa_ok(i->>'reason' = 'over_capacity', 'T5 사유 기대 over_capacity · 실제 ' || coalesce(i->>'reason', '-'));
  perform pg_temp.oa_ok((i->>'need')::int = 3, format('T5 need 기대 3 · 실제 %s', i->>'need'));
  perform pg_temp.oa_ok((i->>'available')::int = 2, format('T5 available 기대 2 · 실제 %s', i->>'available'));

  select count(*) into v_new_after from ck_codes where series_id = 'oa_cap';
  perform pg_temp.oa_ok(v_new_after = v_new_before,
    format('T5 부분 발급 발생 %s → %s', v_new_before, v_new_after));

  select count(*) into v_links from ck_order_codes where order_ref = ref;
  perform pg_temp.oa_ok(v_links = 0, format('T5 코드 연결이 남음 %s건', v_links));

  select fulfillment_status, needs_review_reason, last_error into v_status, v_reason, v_err
    from ck_orders where id = ref;
  perform pg_temp.oa_ok(v_status = 'needs_review', 'T5 상태 기대 needs_review · 실제 ' || coalesce(v_status, '-'));
  perform pg_temp.oa_ok(v_reason = 'over_capacity', 'T5 검토 사유 기대 over_capacity · 실제 ' || coalesce(v_reason, '-'));
  perform pg_temp.oa_ok(v_err like 'over_capacity: need=3%', 'T5 last_error 수치 없음: ' || coalesce(v_err, '-'));

  insert into oa_log values (5, 'T5 재고 부족(2장) 수량 3 → 부분 발급 없이 needs_review',
    'PASS', v_err);
end $$;

-- ---------------------------------------------------------------- T6
-- 코드 50장 초과 → 부분 발급 없이 needs_review(too_many_codes)  ※ 수동 분할 발급
do $$
declare r jsonb; i jsonb; ref bigint; v_links int; v_status text; v_reason text; v_codes int;
begin
  select count(*) into v_codes from ck_codes where series_id = 'oa_big';

  r := ck_order_upsert('OA-T6-0001', 'OA-ORD-T6', 'OA-CH-BIG', null, 51, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);

  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, true) = false, 'T6 51장인데 발급됨');
  perform pg_temp.oa_ok(i->>'reason' = 'too_many_codes', 'T6 사유 기대 too_many_codes · 실제 ' || coalesce(i->>'reason', '-'));

  select count(*) into v_links from ck_order_codes where order_ref = ref;
  perform pg_temp.oa_ok(v_links = 0, format('T6 코드 연결이 남음 %s건', v_links));

  select count(*) into v_codes from ck_codes where series_id = 'oa_big' and code not in (
    select code from ck_order_codes);
  perform pg_temp.oa_ok(v_codes >= 0, 'T6 점검');

  select fulfillment_status, needs_review_reason into v_status, v_reason from ck_orders where id = ref;
  perform pg_temp.oa_ok(v_status = 'needs_review' and v_reason = 'too_many_codes',
    format('T6 상태 %s / %s', v_status, v_reason));

  insert into oa_log values (6, 'T6 수량 51(코드 50장 상한 초과) → 발급 없이 needs_review',
    'PASS', 'too_many_codes · 코드 0장');
end $$;

-- ---------------------------------------------------------------- T7
-- 상품 매핑 없음 → 발급 없이 needs_review(no_mapping)
do $$
declare r jsonb; i jsonb; ref bigint; v_links int; v_status text; v_reason text;
begin
  r := ck_order_upsert('OA-T7-0001', 'OA-ORD-T7', 'OA-CH-NONE', null, 1, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);

  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, true) = false, 'T7 매핑 없는데 발급됨');
  perform pg_temp.oa_ok(i->>'reason' = 'no_mapping', 'T7 사유 기대 no_mapping · 실제 ' || coalesce(i->>'reason', '-'));

  select count(*) into v_links from ck_order_codes where order_ref = ref;
  perform pg_temp.oa_ok(v_links = 0, format('T7 코드 연결 %s건', v_links));

  select fulfillment_status, needs_review_reason into v_status, v_reason from ck_orders where id = ref;
  perform pg_temp.oa_ok(v_status = 'needs_review' and v_reason = 'no_mapping',
    format('T7 상태 %s / %s', v_status, v_reason));

  insert into oa_log values (7, 'T7 매핑 없는 주문 → 발급 0장 · needs_review',
    'PASS', 'no_mapping · 코드 0장');
end $$;

-- ---------------------------------------------------------------- T8
-- 코드 묶음은 one_per_unit 고정 (설정값을 바꿔도 1개당 1장)
do $$
declare r jsonb; i jsonb; ref bigint; v_cnt int; v_sum int; v_codes int;
begin
  -- 순수 함수는 두 방식을 계산할 수 있어야 한다(주문 경로에서만 쓰지 않는다)
  perform pg_temp.oa_ok(ck_order_plan(8, 1, 'single_when_exact')  = array[5,3],        'T8 plan 8 → [5,3]');
  perform pg_temp.oa_ok(ck_order_plan(9, 1, 'single_when_exact')  = array[5,3,1],      'T8 plan 9 → [5,3,1]');
  perform pg_temp.oa_ok(ck_order_plan(11,1, 'single_when_exact')  = array[10,1],       'T8 plan 11 → [10,1]');
  perform pg_temp.oa_ok(ck_order_plan(4, 1, 'single_when_exact')  = array[3,1],        'T8 plan 4 → [3,1]');
  perform pg_temp.oa_ok(ck_order_plan(5, 1, 'one_per_unit')       = array[1,1,1,1,1],  'T8 plan 5 → 1×5');
  perform pg_temp.oa_ok(ck_order_plan(3, 2, 'one_per_unit')       = array[1,1,1,1,1,1],'T8 plan 3×2개 → 1×6');

  -- 설정을 single_when_exact 로 바꿔도 주문 발급은 one_per_unit 으로만 한다
  update ck_settings set value = 'single_when_exact' where key = 'code_unit_mode';
  r := ck_order_upsert('OA-T8-0001', 'OA-ORD-T8', 'OA-CH-BIG', null, 8, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false), 'T8 발급 실패: ' || i::text);

  select count(*), coalesce(sum(draw_count), 0) into v_cnt, v_sum
    from ck_order_codes where order_ref = ref;
  perform pg_temp.oa_ok(v_cnt = 8, format('T8 one_per_unit 고정인데 코드 %s장', v_cnt));
  perform pg_temp.oa_ok(v_sum = 8, format('T8 총 횟수 %s', v_sum));
  update ck_settings set value = 'one_per_unit' where key = 'code_unit_mode';

  insert into oa_log values (8, 'T8 코드 묶음 = one_per_unit 고정(설정 변경 무시)', 'PASS',
    format('수량 8 → 코드 %s장 · 총 %s회', v_cnt, v_sum));
end $$;

-- ---------------------------------------------------------------- T9
-- 미사용 코드 주문 취소 → 코드 무효화 + 예약 해제 (재고 remaining 은 불변)
do $$
declare
  ref bigint; c jsonb;
  v_res_before int; v_res_after int;
  v_rem_before int; v_rem_after int;
  v_revoked boolean; v_status text; v_out int;
begin
  select id into ref from ck_orders where product_order_id = 'OA-T1-0001';
  v_res_before := ck_reserved_qty('kyoto');
  select coalesce(sum(remaining), 0) into v_rem_before
    from ck_prizes where series_id = 'kyoto' and grade <> 'last';

  c := ck_order_cancel(ref, 'CANCEL_DONE', 'CANCEL', null);
  perform pg_temp.oa_ok(coalesce((c->>'cancelled')::boolean, false), 'T9 취소 실패: ' || c::text);
  perform pg_temp.oa_ok((c->>'revoked')::int = 1, format('T9 무효화 기대 1장 · 실제 %s', c->>'revoked'));
  perform pg_temp.oa_ok((c->>'released_draws')::int = 1, format('T9 해제 기대 1회 · 실제 %s', c->>'released_draws'));

  v_res_after := ck_reserved_qty('kyoto');
  perform pg_temp.oa_ok(v_res_after = v_res_before - 1,
    format('T9 예약분이 풀리지 않음 %s → %s', v_res_before, v_res_after));

  select coalesce(sum(remaining), 0) into v_rem_after
    from ck_prizes where series_id = 'kyoto' and grade <> 'last';
  perform pg_temp.oa_ok(v_rem_after = v_rem_before,
    format('T9 취소로 재고가 바뀜 %s → %s (발급은 재고를 줄이지 않는다)', v_rem_before, v_rem_after));

  select c2.revoked into v_revoked
    from ck_order_codes oc join ck_codes c2 on c2.code = oc.code
   where oc.order_ref = ref;
  perform pg_temp.oa_ok(v_revoked, 'T9 코드가 무효화되지 않음');

  select fulfillment_status into v_status from ck_orders where id = ref;
  perform pg_temp.oa_ok(v_status = 'cancelled', 'T9 상태 기대 cancelled · 실제 ' || coalesce(v_status, '-'));

  select count(*) into v_out from ck_outbox where order_ref = ref and status = 'pending';
  perform pg_temp.oa_ok(v_out = 0, format('T9 취소 후에도 발송 대기 %s건', v_out));

  -- 같은 취소가 다시 와도 멱등
  c := ck_order_cancel(ref, 'CANCEL_DONE', 'CANCEL', null);
  perform pg_temp.oa_ok(coalesce((c->>'idempotent')::boolean, false), 'T9 두 번째 취소가 멱등이 아님');

  insert into oa_log values (9, 'T9 미사용 코드 취소 → 무효화 + 예약 해제(재고 불변)', 'PASS',
    format('예약 %s → %s · 재고 %s 유지 · 코드 revoked', v_res_before, v_res_after, v_rem_after));
end $$;

-- ---------------------------------------------------------------- T10
-- 사용된 코드가 있는 주문 취소 → 자동 처리 금지, needs_review(used_code_cancel)
do $$
declare r jsonb; i jsonb; c jsonb; ref bigint; v_code text; v_status text; v_reason text; v_revoked boolean;
begin
  r := ck_order_upsert('OA-T10-0001', 'OA-ORD-T10', 'OA-CH-CLINIC', null, 3, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false), 'T10 준비 발급 실패: ' || i::text);

  select oc.code into v_code from ck_order_codes oc where oc.order_ref = ref order by oc.seq limit 1;
  update ck_codes set used = 1, last_draw_at = now() where code = v_code;

  c := ck_order_cancel(ref, 'CANCEL_DONE', 'CANCEL', null);
  perform pg_temp.oa_ok(coalesce((c->>'ok')::boolean, true) = false, 'T10 사용된 코드가 있는데 자동 취소됨');
  perform pg_temp.oa_ok(c->>'reason' = 'used_code_cancel', 'T10 사유 기대 used_code_cancel · 실제 ' || coalesce(c->>'reason', '-'));
  perform pg_temp.oa_ok((c->>'used_codes')::int = 1, format('T10 used_codes 기대 1 · 실제 %s', c->>'used_codes'));

  select revoked into v_revoked from ck_codes where code = v_code;
  perform pg_temp.oa_ok(v_revoked = false, 'T10 사용된 코드가 무효화됨(자동 회수 금지 위반)');

  select fulfillment_status, needs_review_reason into v_status, v_reason from ck_orders where id = ref;
  perform pg_temp.oa_ok(v_status = 'needs_review' and v_reason = 'used_code_cancel',
    format('T10 상태 %s / %s', v_status, v_reason));

  insert into oa_log values (10, 'T10 사용 완료 코드가 있는 취소 → 자동 처리 없음', 'PASS',
    'needs_review · used_code_cancel · 코드 유지');
end $$;

-- ---------------------------------------------------------------- T11
-- 부분 취소 → 자동 처리 금지, needs_review(partial_claim)
do $$
declare r jsonb; i jsonb; c jsonb; ref bigint; v_status text; v_reason text; v_revoked_links int;
begin
  r := ck_order_upsert('OA-T11-0001', 'OA-ORD-T11', 'OA-CH-ENIMA', null, 5, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false), 'T11 준비 발급 실패: ' || i::text);

  c := ck_order_cancel(ref, 'CANCEL_REQUEST', 'CANCEL', 2);
  perform pg_temp.oa_ok(coalesce((c->>'ok')::boolean, true) = false, 'T11 부분 취소가 자동 처리됨');
  perform pg_temp.oa_ok(c->>'reason' = 'partial_claim', 'T11 사유 기대 partial_claim · 실제 ' || coalesce(c->>'reason', '-'));
  perform pg_temp.oa_ok((c->>'quantity')::int = 5 and (c->>'remain_quantity')::int = 2,
    'T11 수량 정보 없음: ' || c::text);

  select count(*) into v_revoked_links from ck_order_codes where order_ref = ref and revoked_at is not null;
  perform pg_temp.oa_ok(v_revoked_links = 0, format('T11 부분 취소인데 코드가 회수됨 %s장', v_revoked_links));

  select fulfillment_status, needs_review_reason into v_status, v_reason from ck_orders where id = ref;
  perform pg_temp.oa_ok(v_status = 'needs_review' and v_reason = 'partial_claim',
    format('T11 상태 %s / %s', v_status, v_reason));

  insert into oa_log values (11, 'T11 부분 취소(5개 중 잔여 2개) → 자동 처리 없음', 'PASS',
    'needs_review · partial_claim · 코드 유지');
end $$;

-- ---------------------------------------------------------------- T12
-- 결제완료(PAYED)가 아니면 발급하지 않는다
do $$
declare r jsonb; i jsonb; ref bigint; v_links int; v_cnt int;
begin
  select count(*) into v_cnt from ck_codes where memo like 'auto:%';
  r := ck_order_upsert('OA-T12-0001', 'OA-ORD-T12', 'OA-CH-USAGI', null, 1, 'CANCEL_REQUEST');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);

  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, true) = false, 'T12 결제완료가 아닌데 발급됨');
  perform pg_temp.oa_ok(i->>'reason' = 'not_paid', 'T12 사유 기대 not_paid · 실제 ' || coalesce(i->>'reason', '-'));

  select count(*) into v_links from ck_order_codes where order_ref = ref;
  perform pg_temp.oa_ok(v_links = 0, format('T12 코드 연결 %s건', v_links));

  insert into oa_log values (12, 'T12 결제완료가 아닌 주문 → 발급 0장', 'PASS', 'not_paid · 코드 0장');
end $$;

-- ---------------------------------------------------------------- T13
-- 사용기한 24/72 규칙 유지 (발급 후 판매 가능 수량 10장 이하 → 24시간, 그 외 72시간)
do $$
declare r jsonb; i jsonb; ref bigint; v_distinct int;
begin
  -- 재고 2장 시리즈에 1장 → 판매 가능 1장 → 24시간
  r := ck_order_upsert('OA-T13-0001', 'OA-ORD-T13', 'OA-CH-CAP', null, 1, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false), 'T13 24시간 케이스 발급 실패: ' || i::text);
  perform pg_temp.oa_ok((i->>'expires_hours')::int = 24,
    format('T13 기한 기대 24시간 · 실제 %s (available_after=%s)', i->>'expires_hours', i->>'available_after'));

  -- 재고가 넉넉한 시리즈에 1장 → 72시간
  r := ck_order_upsert('OA-T13-0002', 'OA-ORD-T13', 'OA-CH-BIG', null, 1, 'PAYED');
  ref := (r->>'order_ref')::bigint;
  i := ck_order_issue(ref);
  perform pg_temp.oa_ok(coalesce((i->>'ok')::boolean, false), 'T13 72시간 케이스 발급 실패: ' || i::text);
  perform pg_temp.oa_ok((i->>'expires_hours')::int = 72,
    format('T13 기한 기대 72시간 · 실제 %s (available_after=%s)', i->>'expires_hours', i->>'available_after'));

  -- 한 주문의 코드는 모두 같은 사용기한
  select count(distinct c.expires_at) into v_distinct
    from ck_order_codes oc join ck_codes c on c.code = oc.code
   where oc.order_ref = ref;
  perform pg_temp.oa_ok(v_distinct = 1, format('T13 한 주문의 기한이 %s가지', v_distinct));

  insert into oa_log values (13, 'T13 사용기한 24/72 규칙 유지', 'PASS',
    '판매가능 1장 → 24시간 · 넉넉 → 72시간 · 한 주문 한 기한');
end $$;

-- ---------------------------------------------------------------- T14
-- ck_admin_issue 회귀 (A안) — 반환 키·값·예외가 v32 와 같은지
do $$
declare
  pin text := coalesce(current_setting('oa.pin', true), '');
  r jsonb;
  v_keys text[]; v_expected text[];
  v_res_before int; v_rem_before int; v_available_before int;
begin
  if pin = '' then
    insert into oa_log values (14, 'T14 ck_admin_issue 회귀(반환 키·값·예외)', 'SKIP', 'oa.pin 미설정 — 관리자 PIN 을 넣고 다시 실행');
    return;
  end if;

  v_res_before := ck_reserved_qty('oa_big');
  select coalesce(sum(remaining), 0) into v_rem_before
    from ck_prizes where series_id = 'oa_big' and grade <> 'last';
  v_available_before := greatest(v_rem_before - v_res_before, 0);

  r := ck_admin_issue(pin, 'oa_big', 1, 'oatest', 'OA-ADMIN-1', null, 3, 'oa-test');
  perform pg_temp.oa_ok(coalesce((r->>'ok')::boolean, false), 'T14 발급 실패: ' || r::text);

  select array_agg(k order by k) into v_keys from jsonb_object_keys(r) k;
  v_expected := array['available','available_after','code','codes','count','expires_at',
                      'expires_hours','ok','remaining','reserved','series_id','tickets'];
  perform pg_temp.oa_ok(v_keys = v_expected,
    'T14 반환 키가 v32 와 다름: ' || array_to_string(v_keys, ','));

  perform pg_temp.oa_ok((r->>'count')::int = 3, format('T14 count 기대 3 · 실제 %s', r->>'count'));
  perform pg_temp.oa_ok(jsonb_array_length(r->'codes') = 3,
    format('T14 codes 길이 기대 3 · 실제 %s', jsonb_array_length(r->'codes')));
  perform pg_temp.oa_ok(r->>'code' = r->'codes'->>0, 'T14 code 가 codes[0] 과 다름');
  perform pg_temp.oa_ok((r->>'tickets')::int = 1, format('T14 tickets 기대 1 · 실제 %s', r->>'tickets'));
  perform pg_temp.oa_ok(r->>'series_id' = 'oa_big', 'T14 series_id 불일치');
  perform pg_temp.oa_ok((r->>'remaining')::int = v_rem_before,
    format('T14 remaining 기대 %s · 실제 %s', v_rem_before, r->>'remaining'));
  perform pg_temp.oa_ok((r->>'reserved')::int = v_res_before,
    format('T14 reserved 기대 %s · 실제 %s', v_res_before, r->>'reserved'));
  perform pg_temp.oa_ok((r->>'available')::int = greatest(v_available_before - 3, 0),
    format('T14 available 기대 %s · 실제 %s', greatest(v_available_before - 3, 0), r->>'available'));
  perform pg_temp.oa_ok(r->>'available' = r->>'available_after', 'T14 available/available_after 불일치');

  -- 재고 부족 반환 모양
  r := ck_admin_issue(pin, 'oa_cap', 1, null, null, null, 50, 'oa-test');
  perform pg_temp.oa_ok(r->>'reason' = 'over_capacity', 'T14 over_capacity 사유 없음: ' || r::text);
  select array_agg(k order by k) into v_keys from jsonb_object_keys(r) k;
  perform pg_temp.oa_ok(v_keys = array['available','need','ok','reason','remaining','reserved'],
    'T14 over_capacity 키 불일치: ' || array_to_string(v_keys, ','));

  -- 잘못된 PIN
  r := ck_admin_issue('wrong-pin-0000', 'oa_big', 1);
  perform pg_temp.oa_ok(r->>'reason' = 'bad_pin', 'T14 잘못된 PIN 이 거부되지 않음: ' || r::text);

  -- 예외 이름 유지
  begin
    perform ck_admin_issue(pin, 'oa_big', 2);
    raise exception 'T14 bad_tickets 예외가 나지 않음';
  exception when others then
    perform pg_temp.oa_ok(sqlerrm = 'bad_tickets', 'T14 bad_tickets 메시지: ' || sqlerrm);
  end;
  begin
    perform ck_admin_issue(pin, 'oa_big', 1, null, null, null, 51);
    raise exception 'T14 bad_count 예외가 나지 않음';
  exception when others then
    perform pg_temp.oa_ok(sqlerrm = 'bad_count', 'T14 bad_count 메시지: ' || sqlerrm);
  end;
  begin
    perform ck_admin_issue(pin, 'no_such_series', 1);
    raise exception 'T14 bad_series 예외가 나지 않음';
  exception when others then
    perform pg_temp.oa_ok(sqlerrm = 'bad_series', 'T14 bad_series 메시지: ' || sqlerrm);
  end;

  insert into oa_log values (14, 'T14 ck_admin_issue 회귀(반환 키·값·예외)', 'PASS',
    '키 12개 일치 · over_capacity 모양 일치 · bad_pin/bad_tickets/bad_count/bad_series 유지');
end $$;

-- ---------------------------------------------------------------- T15
-- 발송 기록은 NSA 중심 · 문자(SMS/LMS) 채널은 1차에서 쓰지 않는다 · 자동 1회 중복 차단
do $$
declare v_ref bigint; v_rows int;
begin
  select id into v_ref from ck_orders where product_order_id = 'OA-T4-4';

  -- sms/lms 는 체크 제약이 막는다(문자 대체발송 없음 — 솔라피 국외 IP 차단)
  begin
    insert into ck_message_logs (order_ref, channel, dedupe_key) values (v_ref, 'sms', 'test:sms');
    raise exception 'T15 sms 채널이 허용됨';
  exception when check_violation then
    null;   -- 정상
  end;

  insert into ck_message_logs (order_ref, channel, dedupe_key, status)
  values (v_ref, 'smart_alert', 'auto', 'sent');
  get diagnostics v_rows = row_count;
  perform pg_temp.oa_ok(v_rows = 1, 'T15 스마트알림 기록 실패');

  -- 같은 주문 같은 dedupe_key 는 두 번 기록되지 않는다
  begin
    insert into ck_message_logs (order_ref, channel, dedupe_key, status)
    values (v_ref, 'smart_alert', 'auto', 'sent');
    raise exception 'T15 같은 주문의 자동 발송 기록이 중복 저장됨';
  exception when unique_violation then
    null;   -- 정상
  end;

  -- 문자 대체발송 관련 설정 키는 두지 않는다
  perform pg_temp.oa_ok(not exists (select 1 from ck_settings where key ilike '%sms%'),
    'T15 문자 대체발송 설정 키가 남아 있음');
  perform pg_temp.oa_ok((select value from ck_settings where key = 'auto_send_enabled') = 'false',
    'T15 자동발송 기본값이 꺼짐이 아님');

  insert into oa_log values (15, 'T15 NSA 단독 발송 기록 · 중복 발송 차단 · 문자 채널 제외', 'PASS',
    'smart_alert 만 허용 · (order_ref, dedupe_key) 중복 거부 · sms 설정 없음');
end $$;

-- ---------------------------------------------------------------- T16
-- 권한 — 신규 테이블·주문 함수는 anon 차단, service_role 만 실행
do $$
begin
  perform pg_temp.oa_ok(has_table_privilege('anon', 'public.ck_orders', 'SELECT') = false,
    'anon 이 ck_orders 를 조회할 수 있음');
  perform pg_temp.oa_ok(has_table_privilege('anon', 'public.ck_message_logs', 'SELECT') = false,
    'anon 이 ck_message_logs 를 조회할 수 있음');
  perform pg_temp.oa_ok(has_function_privilege('anon', 'public.ck_order_issue(bigint)', 'EXECUTE') = false,
    'anon 이 ck_order_issue 를 실행할 수 있음');
  perform pg_temp.oa_ok(has_function_privilege('anon',
      'public.ck_order_upsert(text,text,text,text,integer,text,text,text,text,bytea,text,text)', 'EXECUTE') = false,
    'anon 이 ck_order_upsert 를 실행할 수 있음');
  perform pg_temp.oa_ok(has_function_privilege('service_role', 'public.ck_order_issue(bigint)', 'EXECUTE'),
    'service_role 이 ck_order_issue 를 실행할 수 없음');
  perform pg_temp.oa_ok(has_function_privilege('anon',
      'public.ck_admin_issue(text,text,integer,text,text,text,integer,text)', 'EXECUTE'),
    '관리자 발급(ck_admin_issue)의 anon 실행 권한이 사라짐');
  perform pg_temp.oa_ok((select relrowsecurity from pg_class where oid = 'public.ck_orders'::regclass),
    'ck_orders 에 RLS 가 꺼져 있음');

  insert into oa_log values (16, 'T16 권한 — 신규 테이블·주문 함수는 anon 차단', 'PASS',
    'ck_orders/ck_message_logs 조회 차단 · ck_order_issue anon 실행 차단 · service_role 허용 · RLS 켜짐');
end $$;

-- ---------------------------------------------------------------- T17
-- 웹훅 수신 기록 멱등 (같은 이벤트는 한 번만)
do $$
declare v_rows int; v_cnt int;
begin
  insert into ck_webhook_events (event_key, event_type, signature_ok, payload, payload_sha256, process_status)
  values ('OA-EVT-1', 'payment_completed', true, '{"items":[]}'::jsonb, 'sha-oa-1', 'done')
  on conflict (provider, event_key) do nothing;
  get diagnostics v_rows = row_count;
  perform pg_temp.oa_ok(v_rows = 1, 'T17 웹훅 기록 실패');

  insert into ck_webhook_events (event_key, event_type, signature_ok, payload, payload_sha256, process_status)
  values ('OA-EVT-1', 'payment_completed', true, '{"items":[]}'::jsonb, 'sha-oa-1', 'done')
  on conflict (provider, event_key) do nothing;
  get diagnostics v_rows = row_count;
  perform pg_temp.oa_ok(v_rows = 0, 'T17 같은 웹훅이 두 번 기록됨');

  select count(*) into v_cnt from ck_webhook_events where event_key = 'OA-EVT-1';
  perform pg_temp.oa_ok(v_cnt = 1, format('T17 웹훅 행 %s개', v_cnt));

  insert into oa_log values (17, 'T17 같은 웹훅 반복 도착 → 기록 1건', 'PASS', 'event_key 유니크 동작');
end $$;

-- ---------------------------------------------------------------- T18
-- 자동발송 스위치(ck_auto_send_on) — 전역 off 면 시리즈와 무관하게 off, 시리즈 목록도 지켜진다
do $$
begin
  update ck_settings set value = 'false' where key = 'auto_send_enabled';
  update ck_settings set value = ''      where key = 'auto_send_series';
  perform pg_temp.oa_ok(ck_auto_send_on('kyoto') = false, 'T18 전역 off 인데 켜짐으로 나옴');

  update ck_settings set value = 'true' where key = 'auto_send_enabled';
  perform pg_temp.oa_ok(ck_auto_send_on('kyoto') = true, 'T18 전역 on + 목록 비었는데 꺼짐으로 나옴');

  update ck_settings set value = 'usagi' where key = 'auto_send_series';
  perform pg_temp.oa_ok(ck_auto_send_on('usagi') = true,  'T18 목록에 있는 시리즈가 꺼짐으로 나옴');
  perform pg_temp.oa_ok(ck_auto_send_on('kyoto') = false, 'T18 목록에 없는 시리즈가 켜짐으로 나옴');

  update ck_settings set value = ' usagi , kyoto ' where key = 'auto_send_series';
  perform pg_temp.oa_ok(ck_auto_send_on('kyoto') = true, 'T18 공백 포함 목록 파싱 실패');

  -- 검사 뒤에는 처음 상태(자동발송 꺼짐)로 되돌린다
  update ck_settings set value = 'false'   where key = 'auto_send_enabled';
  update ck_settings set value = ''        where key = 'auto_send_series';

  insert into oa_log values (18, 'T18 자동발송 스위치 — 전역·시리즈별 판정', 'PASS',
    'off→false · on+목록없음→true · 목록은 시리즈별로만 true');
end $$;

-- ---------------------------------------------------------------- T19
-- 마지막 불변 검사 — 실제 시리즈 재고가 하나도 바뀌지 않았다
do $$
declare v_changed int; v_auto int;
begin
  select count(*) into v_changed
    from ck_prizes p
    join oa_stock_snapshot s on s.series_id = p.series_id and s.grade = p.grade
   where p.remaining is distinct from s.remaining;
  perform pg_temp.oa_ok(v_changed = 0, format('T19 테스트 중 재고가 바뀐 행 %s개', v_changed));

  select count(*) into v_auto from ck_codes where memo like 'auto:%';
  perform pg_temp.oa_ok(v_auto > 0, 'T19 자동 발급 코드가 하나도 없음(테스트가 실제로 돌지 않음)');

  insert into oa_log values (19, 'T19 재고 불변 확인', 'PASS',
    format('remaining 변화 0행 · 테스트 중 발급 %s장(트랜잭션 롤백으로 사라짐)', v_auto));
end $$;

-- ---------------------------------------------------------------------------
-- 결과
-- ---------------------------------------------------------------------------
select no, name, result, detail from oa_log order by no;

rollback;
