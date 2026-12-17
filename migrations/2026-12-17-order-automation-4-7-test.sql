-- ============================================================================
-- 포코코드 주문 자동화 — 4~7단계 롤백 테스트 (실데이터 무변경)
--   2026-12-17 · 전제: 01-tables / 02-issue / 03-cron / 04-admin 적용 후
--
--   실행 방법
--     psql -f 2026-12-17-order-automation-4-7-test.sql
--   관리자 RPC(04-admin) 검사까지 돌리려면 관리자 PIN 을 같은 트랜잭션에서 넣는다.
--     · psql:  PGOPTIONS='-c oa.pin=<PIN>' psql -f 2026-12-17-order-automation-4-7-test.sql
--     · Supabase SQL Editor: 이 파일을 붙여넣고 begin; 바로 다음 줄에
--         select set_config('oa.pin', '<관리자 PIN>', true);
--       를 넣고 실행한다(PIN 은 파일·저장소에 남기지 않는다).
--     · PIN 을 넣지 않으면 T25(관리자 RPC)만 SKIP 하고 나머지는 그대로 돈다.
--
--   · 모든 검증은 한 트랜잭션 안에서 돌리고 마지막에 rollback 한다(실제 행 무변경).
--   · 테스트 전용 시리즈 oa47_cap·oa47_big 를 트랜잭션 안에서만 만든다.
--   · 결과는 마지막 select 의 표(no·name·result·detail)로 확인한다. FAIL 이면 예외로 멈춘다.
-- ============================================================================
begin;

create temp table oa47_log (no int primary key, name text, result text, detail text) on commit drop;

create function pg_temp.oa47_ok(p_cond boolean, p_msg text) returns void
language plpgsql as $f$
begin
  if coalesce(p_cond, false) is not true then
    raise exception 'TEST FAIL — %', p_msg;
  end if;
end
$f$;

-- 재고 불변 대조용 스냅샷
create temp table oa47_stock_snapshot on commit drop as
  select series_id, grade, remaining from ck_prizes;

-- ---------------------------------------------------------------------------
-- 준비 — 테스트 전용 시리즈 2개 + 상품 매핑
-- ---------------------------------------------------------------------------
insert into ck_series (id, vol, name, short, cover, price_krw, sort, is_open) values
  ('oa47_cap', 93, 'OA47 테스트(재고 2장)',   'OA47-CAP', 'assets/en-cover.webp', 0, 93, false),
  ('oa47_big', 94, 'OA47 테스트(재고 100장)', 'OA47-BIG', 'assets/en-cover.webp', 0, 94, false);

insert into ck_prizes (series_id, grade, name, value_krw, img, total, remaining) values
  ('oa47_cap', 'last', 'OA47 라스트', 0, 'assets/en-cover.webp', 1,   1),
  ('oa47_cap', 'A',    'OA47 상',     0, 'assets/en-cover.webp', 2,   2),
  ('oa47_big', 'last', 'OA47 라스트', 0, 'assets/en-cover.webp', 1,   1),
  ('oa47_big', 'A',    'OA47 상',     0, 'assets/en-cover.webp', 100, 100);

insert into ck_product_map (channel_product_id, series_id, draws_per_unit, memo) values
  ('OA47-CH-KYOTO',  'kyoto',    1, 'OA47 테스트 매핑'),
  ('OA47-CH-CLINIC', 'clinic',   1, 'OA47 테스트 매핑'),
  ('OA47-CH-BIG',    'oa47_big', 1, 'OA47 테스트 매핑'),
  ('OA47-CH-CAP',    'oa47_cap', 1, 'OA47 테스트 매핑');

-- 기본 상태 확인: 자동발송 꺼짐 · 웹훅 shadow
update ck_settings set value = 'false' where key = 'auto_send_enabled';
update ck_settings set value = ''      where key = 'auto_send_series';
update ck_settings set value = 'shadow' where key = 'webhook_mode';

-- ---------------------------------------------------------------- T20
-- claim · snapshot · release — 잠금(claim)과 시도 횟수(attempts) 의미
do $$
declare
  r jsonb; iss jsonb; snap jsonb; c jsonb; c2 jsonb; rel jsonb;
  ref bigint; v_out bigint; v_status text; v_locked timestamptz; v_attempts int;
  v_next timestamptz;
begin
  r := ck_order_upsert('OA47-T20', 'OA47-ORD-20', 'OA47-CH-KYOTO', null, 1, 'PAYED',
                       null, null, null, '\x010203040506'::bytea, '7629', 'OA47-EVT-20');
  perform pg_temp.oa47_ok(coalesce((r->>'ok')::boolean, false), 'T20 주문 기록 실패: ' || r::text);
  ref := (r->>'order_ref')::bigint;

  iss := ck_order_issue(ref);
  perform pg_temp.oa47_ok(coalesce((iss->>'ok')::boolean, false), 'T20 발급 실패: ' || iss::text);

  select id into v_out from ck_outbox where order_ref = ref and dedupe_key = 'auto:' || ref;
  perform pg_temp.oa47_ok(v_out is not null, 'T20 자동 아웃박스 행이 없음');

  -- 자동발송 꺼짐 → auto_send_on=false, 템플릿 미설정 상태
  snap := ck_outbox_snapshot(v_out);
  perform pg_temp.oa47_ok(coalesce((snap->>'ok')::boolean, false), 'T20 snapshot 실패: ' || snap::text);
  perform pg_temp.oa47_ok((snap->'settings'->>'auto_send_on')::boolean = false,
    'T20 자동발송이 꺼져 있는데 auto_send_on 이 참');
  perform pg_temp.oa47_ok((snap->'settings'->>'send_retry_max')::int = 5, 'T20 기본 재시도 한도가 5가 아님');
  perform pg_temp.oa47_ok(jsonb_array_length(snap->'codes') = 1, 'T20 snapshot codes 길이 1 기대');
  perform pg_temp.oa47_ok(snap->'series'->>'id' = 'kyoto', 'T20 snapshot series 불일치');
  perform pg_temp.oa47_ok(snap->'order'->>'fulfillment_status' = 'send_pending', 'T20 주문 상태 send_pending 기대');
  perform pg_temp.oa47_ok(left(coalesce(snap->'order'->>'buyer_phone_enc', ''), 2) = chr(92) || 'x',
    'T20 buyer_phone_enc 가 16진 문자열로 오지 않음: ' || coalesce(snap->'order'->>'buyer_phone_enc', 'null'));
  perform pg_temp.oa47_ok((snap->'order'->>'buyer_phone_last4') = '7629', 'T20 last4 불일치');

  -- 자동발송 켜기 → auto_send_on=true
  update ck_settings set value = 'true' where key = 'auto_send_enabled';
  snap := ck_outbox_snapshot(v_out);
  perform pg_temp.oa47_ok((snap->'settings'->>'auto_send_on')::boolean = true,
    'T20 자동발송을 켰는데 auto_send_on 이 거짓');

  -- claim — sending/locked_at, attempts 는 늘지 않는다
  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T20 claim 이 이 아웃박스 행을 잡지 않음: ' || c::text);
  select status, locked_at, attempts into v_status, v_locked, v_attempts from ck_outbox where id = v_out;
  perform pg_temp.oa47_ok(v_status = 'sending' and v_locked is not null, 'T20 claim 후 status/locked_at 이상');
  perform pg_temp.oa47_ok(v_attempts = 0, 'T20 claim 만으로 attempts 가 늘면 안 됨');

  -- 바로 다시 claim → 안 잡힘(잠금 중)
  c2 := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(not exists (select 1 from jsonb_array_elements(c2->'rows') e where (e->>'id')::bigint = v_out),
    'T20 잠근 행이 다시 claim 됨');

  -- release → pending, attempts 0 유지, next_retry_at 미래(지연)
  rel := ck_outbox_release(v_out, 600);
  perform pg_temp.oa47_ok(coalesce((rel->>'ok')::boolean, false) and rel->>'status' = 'pending',
    'T20 release 실패: ' || rel::text);
  select status, attempts, next_retry_at, locked_at into v_status, v_attempts, v_next, v_locked
    from ck_outbox where id = v_out;
  perform pg_temp.oa47_ok(v_status = 'pending' and v_locked is null, 'T20 release 후 상태');
  perform pg_temp.oa47_ok(v_attempts = 0, 'T20 release 가 attempts 를 바꿈');
  perform pg_temp.oa47_ok(v_next > now() + interval '9 minutes', 'T20 release 지연이 600초가 아님');
  perform pg_temp.oa47_ok(v_next <= now() + interval '11 minutes', 'T20 release 지연이 너무 큼');

  -- 아직 due 가 아니니 claim 안 됨
  c2 := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(not exists (select 1 from jsonb_array_elements(c2->'rows') e where (e->>'id')::bigint = v_out),
    'T20 release 후 지연 전인데 다시 claim 됨');

  -- 시험을 위해 due 로 당겨 둔다(T21 성공 기록에서 사용)
  update ck_outbox set next_retry_at = now() - interval '1 second' where id = v_out;

  insert into oa47_log values (20, 'T20 claim·snapshot·release (잠금·시도 횟수 의미)', 'PASS',
    'snapshot 문맥·16진 bytea · claim sending · 재claim 차단 · release 시 attempts 0 유지·600초 지연');
end $$;

-- ---------------------------------------------------------------- T21
-- 성공 기록 — outbox done · message_logs(sent) · order sent
do $$
declare
  c jsonb; s jsonb; ref bigint; v_out bigint;
  v_status text; v_attempts int; v_order_status text; v_sent_at timestamptz;
  v_log_count int; l record;
begin
  select id, order_ref into v_out, ref from ck_outbox where dedupe_key = 'auto:' || (select id from ck_orders where product_order_id = 'OA47-T20');

  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T21 claim 이 실패');

  s := ck_outbox_success(v_out, 'MSG-OA47-1', 'TPL-OA47');
  perform pg_temp.oa47_ok(coalesce((s->>'ok')::boolean, false), 'T21 success 실패: ' || s::text);
  perform pg_temp.oa47_ok(s->>'log_key' = 'auto' and (s->>'attempts')::int = 1, 'T21 log_key/attempts 불일치');
  perform pg_temp.oa47_ok(s->>'fulfillment_status' = 'sent', 'T21 반환 상태가 sent 가 아님: ' || s::text);

  select status, attempts into v_status, v_attempts from ck_outbox where id = v_out;
  perform pg_temp.oa47_ok(v_status = 'done' and v_attempts = 1, 'T21 아웃박스가 done/1 이 아님');
  select fulfillment_status, sent_at into v_order_status, v_sent_at from ck_orders where id = ref;
  perform pg_temp.oa47_ok(v_order_status = 'sent' and v_sent_at is not null, 'T21 주문이 sent 가 아님');

  select count(*)::int into v_log_count from ck_message_logs where order_ref = ref and dedupe_key = 'auto';
  perform pg_temp.oa47_ok(v_log_count = 1, 'T21 auto 발송로그가 1행이 아님');
  select * into l from ck_message_logs where order_ref = ref and dedupe_key = 'auto';
  perform pg_temp.oa47_ok(l.status = 'sent' and l.attempt_count = 1 and l.channel = 'smart_alert'
                          and l.provider_message_id = 'MSG-OA47-1' and l.template_id = 'TPL-OA47'
                          and l.error_code is null,
    'T21 발송로그 값 불일치');

  -- done 행은 다시 claim 되지 않는다
  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(not exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T21 done 아웃박스가 다시 claim 됨');

  insert into oa47_log values (21, 'T21 성공 기록 — outbox done·로그 sent·주문 sent', 'PASS',
    'auto 로그 1행(sent·attempt 1) · provider_message_id/template_id 저장 · done 재claim 없음');
end $$;

-- ---------------------------------------------------------------- T22
-- 실패·백오프·재시도 한도 · p_no_retry
do $$
declare
  r jsonb; iss jsonb; c jsonb; f jsonb; ref bigint; v_out bigint;
  v_status text; v_attempts int; v_next timestamptz; v_logs int; v_retry int;
  i int; l record;
begin
  -- 자동발송 켜짐 유지(series 목록 비어 전체)
  r := ck_order_upsert('OA47-T22', 'OA47-ORD-22', 'OA47-CH-KYOTO', null, 1, 'PAYED',
                       null, null, null, '\x010203040506'::bytea, '1111', 'OA47-EVT-22');
  ref := (r->>'order_ref')::bigint;
  iss := ck_order_issue(ref);
  perform pg_temp.oa47_ok(coalesce((iss->>'ok')::boolean, false), 'T22 발급 실패');
  select id into v_out from ck_outbox where order_ref = ref and dedupe_key = 'auto:' || ref;
  update ck_outbox set next_retry_at = now() - interval '1 second' where id = v_out;

  -- 1회 실패 → pending · attempts 1 · +60초 · 주문 send_failed · 로그 failed
  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T22 claim 1 실패');
  f := ck_outbox_fail(v_out, '2001', '테스트 실패 1', false);
  perform pg_temp.oa47_ok(coalesce((f->>'ok')::boolean, false), 'T22 fail 실패: ' || f::text);
  perform pg_temp.oa47_ok(f->>'status' = 'pending' and (f->>'attempts')::int = 1 and (f->>'retry_max')::int = 5,
    'T22 1회 실패 상태 불일치: ' || f::text);
  select status, attempts, next_retry_at into v_status, v_attempts, v_next from ck_outbox where id = v_out;
  perform pg_temp.oa47_ok(v_status = 'pending' and v_attempts = 1, 'T22 1회 실패 아웃박스 상태');
  perform pg_temp.oa47_ok(v_next between now() + interval '50 seconds' and now() + interval '70 seconds',
    'T22 1회 실패 지연이 60초 근처가 아님: ' || v_next::text);
  perform pg_temp.oa47_ok((select fulfillment_status from ck_orders where id = ref) = 'send_failed',
    'T22 1회 실패 후 주문이 send_failed 가 아님');
  select * into l from ck_message_logs where order_ref = ref and dedupe_key = 'auto';
  perform pg_temp.oa47_ok(l.status = 'failed' and l.attempt_count = 1 and l.error_code = '2001',
    'T22 1회 실패 로그 불일치');

  -- 2~4회 실패 → 지연 300 · 900 · 3600 초
  for i in 2..4 loop
    update ck_outbox set next_retry_at = now() - interval '1 second' where id = v_out;
    c := ck_outbox_claim(10, 180);
    perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
      format('T22 claim %s 실패', i));
    f := ck_outbox_fail(v_out, '2001', '테스트 실패 ' || i, false);
    perform pg_temp.oa47_ok(f->>'status' = 'pending' and (f->>'attempts')::int = i,
      format('T22 %s회 실패 상태 불일치: %s', i, f::text));
    select next_retry_at into v_next from ck_outbox where id = v_out;
    if i = 2 then
      perform pg_temp.oa47_ok(v_next between now() + interval '240 seconds' and now() + interval '360 seconds',
        'T22 2회 실패 지연이 300초 근처가 아님');
    elsif i = 3 then
      perform pg_temp.oa47_ok(v_next between now() + interval '840 seconds' and now() + interval '960 seconds',
        'T22 3회 실패 지연이 900초 근처가 아님');
    else
      perform pg_temp.oa47_ok(v_next between now() + interval '3480 seconds' and now() + interval '3720 seconds',
        'T22 4회 실패 지연이 3600초 근처가 아님');
    end if;
  end loop;

  -- 5회 실패 → failed (재시도 한도 5)
  update ck_outbox set next_retry_at = now() - interval '1 second' where id = v_out;
  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T22 claim 5 실패');
  f := ck_outbox_fail(v_out, '2001', '테스트 실패 5', false);
  perform pg_temp.oa47_ok(f->>'status' = 'failed' and (f->>'attempts')::int = 5 and f->>'next_retry_at' is null,
    'T22 5회 실패가 failed 가 아님: ' || f::text);
  select status, attempts into v_status, v_attempts from ck_outbox where id = v_out;
  perform pg_temp.oa47_ok(v_status = 'failed' and v_attempts = 5, 'T22 최종 아웃박스 상태 불일치');
  select count(*)::int, min(attempt_count) into v_logs, v_retry
    from ck_message_logs where order_ref = ref and dedupe_key = 'auto';
  perform pg_temp.oa47_ok(v_logs = 1, 'T22 같은 주문 auto 로그가 1행이 아님');
  select * into l from ck_message_logs where order_ref = ref and dedupe_key = 'auto';
  perform pg_temp.oa47_ok(l.attempt_count = 5 and l.status = 'failed', 'T22 최종 로그 attempt_count 5 기대');
  perform pg_temp.oa47_ok((select fulfillment_status from ck_orders where id = ref) = 'send_failed',
    'T22 최종 주문이 send_failed 가 아님');

  -- failed 행은 다시 claim 되지 않는다
  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(not exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T22 failed 아웃박스가 다시 claim 됨');

  -- p_no_retry (타임아웃 = 결과 불명): 한 번 만에 failed
  r := ck_order_upsert('OA47-T22B', 'OA47-ORD-22B', 'OA47-CH-CLINIC', null, 1, 'PAYED',
                       null, null, null, '\x010203040506'::bytea, '2222', 'OA47-EVT-22B');
  ref := (r->>'order_ref')::bigint;
  iss := ck_order_issue(ref);
  perform pg_temp.oa47_ok(coalesce((iss->>'ok')::boolean, false), 'T22B 발급 실패');
  select id into v_out from ck_outbox where order_ref = ref and dedupe_key = 'auto:' || ref;
  update ck_outbox set next_retry_at = now() - interval '1 second' where id = v_out;
  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T22B claim 실패');
  f := ck_outbox_fail(v_out, 'timeout', '응답 시간 초과', true);
  perform pg_temp.oa47_ok(f->>'status' = 'failed' and (f->>'attempts')::int = 1,
    'T22B p_no_retry 가 한 번에 failed 로 만들지 않음: ' || f::text);

  insert into oa47_log values (22, 'T22 실패·백오프(1→5→15→60분)·한도 5·p_no_retry', 'PASS',
    'attempts 1~5 · 지연 60/300/900/3600초 · 5회 실패 시 failed · 로그 1행 attempt_count 5 · 타임아웃 즉시 failed');
end $$;

-- ---------------------------------------------------------------- T23
-- 수동 재발송 행(resend) — 자동발송 스위치와 무관하게 워커가 보내고 로그는 resend:<n>
do $$
declare
  r jsonb; iss jsonb; snap jsonb; c jsonb; s jsonb; ref bigint; v_out bigint; v_auto_id bigint;
  v_log_key text;
begin
  update ck_settings set value = 'false' where key = 'auto_send_enabled';

  r := ck_order_upsert('OA47-T23', 'OA47-ORD-23', 'OA47-CH-BIG', null, 1, 'PAYED',
                       null, null, null, '\x010203040506'::bytea, '3333', 'OA47-EVT-23');
  ref := (r->>'order_ref')::bigint;
  iss := ck_order_issue(ref);
  perform pg_temp.oa47_ok(coalesce((iss->>'ok')::boolean, false), 'T23 발급 실패');

  select id into v_auto_id from ck_outbox where order_ref = ref and kind = 'send_code';
  snap := ck_outbox_snapshot(v_auto_id);
  perform pg_temp.oa47_ok((snap->'settings'->>'auto_send_on')::boolean = false,
    'T23 자동발송 꺼짐인데 auto_send_on 참');

  -- 자동 대기 행은 '수동 재발송으로 대체' 되고 resend 행이 생긴 것과 같은 상태
  update ck_outbox set status = 'done', last_error = 'superseded_by_resend' where id = v_auto_id;
  insert into ck_outbox (order_ref, kind, dedupe_key, status, next_retry_at)
  values (ref, 'resend', 'resend:' || ref || ':1', 'pending', now() - interval '1 second')
  returning id into v_out;

  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T23 resend 행 claim 실패: ' || c::text);
  snap := ck_outbox_snapshot(v_out);
  perform pg_temp.oa47_ok(snap->'outbox'->>'kind' = 'resend', 'T23 snapshot kind 가 resend 가 아님');

  s := ck_outbox_success(v_out, 'MSG-OA47-R1', 'TPL-OA47');
  v_log_key := s->>'log_key';
  perform pg_temp.oa47_ok(coalesce((s->>'ok')::boolean, false) and v_log_key = 'resend:1',
    'T23 resend 로그 키가 resend:1 이 아님: ' || s::text);
  perform pg_temp.oa47_ok((select fulfillment_status from ck_orders where id = ref) = 'sent',
    'T23 resend 성공 후 주문이 sent 가 아님');
  perform pg_temp.oa47_ok((select count(*) from ck_message_logs where order_ref = ref and dedupe_key = 'resend:1') = 1,
    'T23 resend:1 로그가 없음');

  insert into oa47_log values (23, 'T23 resend 행 — 자동스위치 무관·로그 키 resend:<n>', 'PASS',
    'kind=resend · success 시 log_key=resend:1 · 주문 sent');
end $$;

-- ---------------------------------------------------------------- T24
-- abort — 발송하지 않고 종료(수신번호 없음 → needs_review / 취소된 주문 → done)
do $$
declare
  r jsonb; iss jsonb; c jsonb; a jsonb; can jsonb; ref bigint; v_out bigint;
begin
  -- 수신번호 없는 주문(번호 미전달) → abort(no_phone, 주문 검토)
  r := ck_order_upsert('OA47-T24', 'OA47-ORD-24', 'OA47-CH-BIG', null, 1, 'PAYED',
                       null, null, null, null, null, 'OA47-EVT-24');
  ref := (r->>'order_ref')::bigint;
  iss := ck_order_issue(ref);
  perform pg_temp.oa47_ok(coalesce((iss->>'ok')::boolean, false), 'T24 발급 실패');
  select id into v_out from ck_outbox where order_ref = ref and dedupe_key = 'auto:' || ref;
  update ck_outbox set next_retry_at = now() - interval '1 second' where id = v_out;

  c := ck_outbox_claim(10, 180);
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(c->'rows') e where (e->>'id')::bigint = v_out),
    'T24 claim 실패');
  a := ck_outbox_abort(v_out, 'no_phone', true, 'failed');
  perform pg_temp.oa47_ok(coalesce((a->>'ok')::boolean, false) and a->>'status' = 'failed',
    'T24 abort 실패: ' || a::text);
  perform pg_temp.oa47_ok((select status from ck_outbox where id = v_out) = 'failed', 'T24 아웃박스 failed 기대');
  perform pg_temp.oa47_ok((select fulfillment_status from ck_orders where id = ref) = 'needs_review'
                          and (select needs_review_reason from ck_orders where id = ref) = 'no_phone',
    'T24 주문이 needs_review(no_phone) 가 아님');

  -- 취소된 주문의 아웃박스는 취소 함수가 done 으로 정리한다
  r := ck_order_upsert('OA47-T24C', 'OA47-ORD-24C', 'OA47-CH-BIG', null, 1, 'PAYED',
                       null, null, null, '\x010203040506'::bytea, '4444', 'OA47-EVT-24C');
  ref := (r->>'order_ref')::bigint;
  iss := ck_order_issue(ref);
  perform pg_temp.oa47_ok(coalesce((iss->>'ok')::boolean, false), 'T24C 발급 실패');
  can := ck_order_cancel(ref, 'CANCEL_DONE', 'CANCEL', null);
  perform pg_temp.oa47_ok(coalesce((can->>'ok')::boolean, false) and can->>'cancelled' = 'true',
    'T24C 취소 실패: ' || can::text);
  perform pg_temp.oa47_ok((select fulfillment_status from ck_orders where id = ref) = 'cancelled',
    'T24C 주문이 cancelled 가 아님');
  perform pg_temp.oa47_ok(not exists (select 1 from ck_outbox where order_ref = ref and status in ('pending','sending')),
    'T24C 취소 후에도 대기 아웃박스가 남음');

  insert into oa47_log values (24, 'T24 abort(no_phone→needs_review) · 취소 시 아웃박스 정리', 'PASS',
    'abort 시 outbox failed·주문 needs_review(no_phone) · cancel 시 pending 아웃박스 없음');
end $$;

-- ---------------------------------------------------------------- T25
-- 관리자 RPC 5종 (PIN 필요 — 없으면 SKIP)
do $$
declare
  pin text := coalesce(current_setting('oa.pin', true), '');
  a jsonb; st jsonb; s jsonb; pm jsonb; q jsonb; q2 jsonb; q3 jsonb;
  row21 jsonb; v_ref21 bigint; v_ref22 bigint; v_codes_before int;
  v_talk text; v_mode text; v_series text; v_sender text; v_retry text;
  v_key text; v_n int;
begin
  if pin = '' then
    insert into oa47_log values (25, 'T25 관리자 RPC 5종', 'SKIP', 'oa.pin 미설정 — 관리자 PIN 을 넣고 다시 실행');
    return;
  end if;

  -- 잘못된 PIN 은 전부 거부
  perform pg_temp.oa47_ok(ck_admin_orders('wrong-pin-0000', 'all', null, 'oa47') ->> 'reason' = 'bad_pin',
    'T25 ck_admin_orders 잘못된 PIN 이 거부되지 않음');
  perform pg_temp.oa47_ok(ck_admin_order_settings('wrong-pin-0000', 'oa47') ->> 'reason' = 'bad_pin',
    'T25 ck_admin_order_settings 잘못된 PIN 이 거부되지 않음');
  perform pg_temp.oa47_ok(ck_admin_set_auto_send('wrong-pin-0000', 'auto_send_enabled', 'true', 'oa47') ->> 'reason' = 'bad_pin',
    'T25 ck_admin_set_auto_send 잘못된 PIN 이 거부되지 않음');
  perform pg_temp.oa47_ok(ck_admin_queue_resend('wrong-pin-0000', 'OA47-T20', 'oa47') ->> 'reason' = 'bad_pin',
    'T25 ck_admin_queue_resend 잘못된 PIN 이 거부되지 않음');
  perform pg_temp.oa47_ok(ck_admin_product_map('wrong-pin-0000', 'list', null, null, null, 1, true, 'oa47') ->> 'reason' = 'bad_pin',
    'T25 ck_admin_product_map 잘못된 PIN 이 거부되지 않음');

  -- 주문 목록 — 마스킹·코드·로그·상태
  a := ck_admin_orders(pin, 'all', null, 'oa47');
  perform pg_temp.oa47_ok(coalesce((a->>'ok')::boolean, false), 'T25 orders 실패: ' || left(a::text, 200));
  select r into row21 from jsonb_array_elements(a->'rows') r where r->>'product_order_id' = 'OA47-T20';
  perform pg_temp.oa47_ok(row21 is not null, 'T25 OA47-T20 주문이 목록에 없음');
  perform pg_temp.oa47_ok(row21->>'phone_masked' = '***-****-7629',
    'T25 전화번호 마스킹이 다름: ' || coalesce(row21->>'phone_masked', 'null'));
  perform pg_temp.oa47_ok(not (row21 ? 'buyer_phone_enc'), 'T25 응답에 buyer_phone_enc 가 포함됨');
  perform pg_temp.oa47_ok((row21->>'can_resend')::boolean = true, 'T25 OA47-T20 can_resend 가 참이 아님');
  perform pg_temp.oa47_ok(jsonb_array_length(row21->'codes') = 1, 'T25 codes 길이 1 기대');
  perform pg_temp.oa47_ok(jsonb_array_length(row21->'logs') >= 1, 'T25 발송 로그가 최소 1건이 아님');
  perform pg_temp.oa47_ok((row21->>'total_draws')::int = 1, 'T25 total_draws 1 기대');
  perform pg_temp.oa47_ok(a->>'rows' is not null and a::text not like '%01012345678%',
    'T25 응답에 원문 전화번호가 있음');
  perform pg_temp.oa47_ok((a->'counts'->>'all')::int >= 5 and (a->'counts'->>'sent')::int >= 1,
    'T25 counts 불일치');

  -- 필터
  a := ck_admin_orders(pin, 'sent', null, 'oa47');
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(a->'rows') r where r->>'product_order_id' = 'OA47-T20'),
    'T25 sent 필터에 OA47-T20 이 없음');
  perform pg_temp.oa47_ok(not exists (select 1 from jsonb_array_elements(a->'rows') r where r->>'product_order_id' = 'OA47-T22'),
    'T25 sent 필터에 OA47-T22(send_failed)가 있음');
  a := ck_admin_orders(pin, 'send_failed', null, 'oa47');
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(a->'rows') r where r->>'product_order_id' = 'OA47-T22'),
    'T25 send_failed 필터에 OA47-T22 가 없음');
  a := ck_admin_orders(pin, 'needs_review', null, 'oa47');
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(a->'rows') r where r->>'product_order_id' = 'OA47-T24'),
    'T25 needs_review 필터에 OA47-T24 가 없음');

  -- 검색(주문번호·전화 뒷자리)
  a := ck_admin_orders(pin, 'all', 'OA47-T20', 'oa47');
  perform pg_temp.oa47_ok(jsonb_array_length(a->'rows') = 1 and a->'rows'->0->>'product_order_id' = 'OA47-T20',
    'T25 상품주문번호 검색 불일치');
  a := ck_admin_orders(pin, 'all', '7629', 'oa47');
  perform pg_temp.oa47_ok(exists (select 1 from jsonb_array_elements(a->'rows') r where r->>'product_order_id' = 'OA47-T20'),
    'T25 전화 뒷4자리 검색에 OA47-T20 이 없음');

  -- 설정 읽기
  st := ck_admin_order_settings(pin, 'oa47');
  perform pg_temp.oa47_ok(coalesce((st->>'ok')::boolean, false), 'T25 settings 실패');
  perform pg_temp.oa47_ok(st->'settings' ? 'auto_send_enabled' and st->'settings' ? 'webhook_mode'
                          and st->'settings' ? 'smart_alert_talk_id',
    'T25 settings 키 누락');

  -- 설정 저장 — 허용 키·값 검증
  perform pg_temp.oa47_ok(ck_admin_set_auto_send(pin, 'code_unit_mode', 'single_when_exact', 'oa47') ->> 'reason' = 'bad_key',
    'T25 code_unit_mode 가 바뀜(읽기 전용이어야 함)');
  perform pg_temp.oa47_ok(ck_admin_set_auto_send(pin, 'auto_send_enabled', 'maybe', 'oa47') ->> 'reason' = 'bad_value',
    'T25 auto_send_enabled bad_value 기대');
  s := ck_admin_set_auto_send(pin, 'webhook_mode', 'live', 'oa47');
  perform pg_temp.oa47_ok(coalesce((s->>'ok')::boolean, false) and s->>'value' = 'live', 'T25 webhook_mode live 저장 실패');
  st := ck_admin_order_settings(pin, 'oa47');
  v_mode := st->'settings'->>'webhook_mode';
  perform pg_temp.oa47_ok(v_mode = 'live', 'T25 webhook_mode 읽기 불일치: ' || coalesce(v_mode, 'null'));

  perform pg_temp.oa47_ok(ck_admin_set_auto_send(pin, 'auto_send_series', 'no_such_series', 'oa47') ->> 'reason' = 'bad_value',
    'T25 없는 시리즈가 통과됨');
  s := ck_admin_set_auto_send(pin, 'auto_send_series', 'kyoto, usagi ,kyoto', 'oa47');
  perform pg_temp.oa47_ok(coalesce((s->>'ok')::boolean, false) and s->>'value' = 'kyoto,usagi',
    'T25 auto_send_series 정리 불일치: ' || s::text);

  s := ck_admin_set_auto_send(pin, 'smart_alert_talk_id', 'NT-OA47', 'oa47');
  perform pg_temp.oa47_ok(s->>'value' = 'NT-OA47', 'T25 talk_id 저장 실패');
  s := ck_admin_set_auto_send(pin, 'smart_alert_template_id', 'TPL-OA47', 'oa47');
  perform pg_temp.oa47_ok(s->>'value' = 'TPL-OA47', 'T25 template_id 저장 실패');
  s := ck_admin_set_auto_send(pin, 'sender_number', '010-1234-5678', 'oa47');
  perform pg_temp.oa47_ok(s->>'value' = '01012345678', 'T25 sender_number 숫자 정리 실패: ' || s::text);
  perform pg_temp.oa47_ok(ck_admin_set_auto_send(pin, 'send_retry_max', '0', 'oa47') ->> 'reason' = 'bad_value',
    'T25 send_retry_max 0 이 통과됨');
  s := ck_admin_set_auto_send(pin, 'send_retry_max', '3', 'oa47');
  perform pg_temp.oa47_ok(s->>'value' = '3', 'T25 send_retry_max 3 저장 실패');
  perform pg_temp.oa47_ok(ck_admin_set_auto_send(pin, 'phone_retention_days', '9999', 'oa47') ->> 'reason' = 'bad_value',
    'T25 phone_retention_days 9999 가 통과됨');
  s := ck_admin_set_auto_send(pin, 'phone_retention_days', '30', 'oa47');
  perform pg_temp.oa47_ok(s->>'value' = '30', 'T25 phone_retention_days 저장 실패');
  -- 중복 키/없는 키
  perform pg_temp.oa47_ok(ck_admin_set_auto_send(pin, 'no_such_key', 'x', 'oa47') ->> 'reason' = 'bad_key',
    'T25 없는 키가 통과됨');

  -- 상품 매핑 — 등록·수정·옵션·삭제
  pm := ck_admin_product_map(pin, 'upsert', 'OA47-CH-X', null, 'oa47_big', 1, true, 'oa47');
  perform pg_temp.oa47_ok(coalesce((pm->>'ok')::boolean, false)
    and exists (select 1 from jsonb_array_elements(pm->'rows') r where r->>'channel_product_id' = 'OA47-CH-X' and r->>'series_id' = 'oa47_big'),
    'T25 product_map 등록 실패: ' || left(pm::text, 200));
  pm := ck_admin_product_map(pin, 'upsert', 'OA47-CH-X', null, 'oa47_cap', 1, true, 'oa47');
  select count(*)::int into v_n from jsonb_array_elements(pm->'rows') r where r->>'channel_product_id' = 'OA47-CH-X' and r->>'series_id' = 'oa47_cap';
  perform pg_temp.oa47_ok(v_n = 1, 'T25 product_map 수정 후 행 수 이상');
  pm := ck_admin_product_map(pin, 'upsert', 'OA47-CH-X', 'OPT1', 'oa47_big', 1, true, 'oa47');
  select count(*)::int into v_n from jsonb_array_elements(pm->'rows') r where r->>'channel_product_id' = 'OA47-CH-X';
  perform pg_temp.oa47_ok(v_n = 2, 'T25 옵션 포함 매핑이 별도 행으로 생기지 않음');
  pm := ck_admin_product_map(pin, 'delete', 'OA47-CH-X', 'OPT1', null, 1, true, 'oa47');
  perform pg_temp.oa47_ok((pm->>'deleted')::int = 1, 'T25 옵션 매핑 삭제 실패');
  pm := ck_admin_product_map(pin, 'delete', 'OA47-CH-X', null, null, 1, true, 'oa47');
  perform pg_temp.oa47_ok((pm->>'deleted')::int = 1, 'T25 매핑 삭제 실패');
  select count(*)::int into v_n from jsonb_array_elements(pm->'rows') r where r->>'channel_product_id' = 'OA47-CH-X';
  perform pg_temp.oa47_ok(v_n = 0, 'T25 매핑 삭제 후에도 남음');
  perform pg_temp.oa47_ok(ck_admin_product_map(pin, 'upsert', 'OA47-CH-Y', null, 'no_such', 1, true, 'oa47') ->> 'reason' = 'bad_series',
    'T25 없는 시리즈 매핑이 통과됨');

  -- 재발송 예약 — 같은 코드 유지(새 코드 없음), 중복 대기 방지
  select id into v_ref21 from ck_orders where product_order_id = 'OA47-T20';
  select count(*)::int into v_codes_before from ck_codes;
  q := ck_admin_queue_resend(pin, 'OA47-T20', 'oa47');
  perform pg_temp.oa47_ok(coalesce((q->>'ok')::boolean, false) and (q->>'queued')::boolean,
    'T25 queue_resend 실패: ' || q::text);
  perform pg_temp.oa47_ok(q->>'dedupe_key' = 'resend:' || v_ref21 || ':1', 'T25 resend dedupe_key 불일치');
  perform pg_temp.oa47_ok((select count(*) from ck_outbox where order_ref = v_ref21 and kind = 'resend' and status = 'pending') = 1,
    'T25 resend 아웃박스가 pending 으로 생기지 않음');
  perform pg_temp.oa47_ok((select count(*) from ck_codes) = v_codes_before, 'T25 재발송 예약이 새 코드를 만듦');
  q2 := ck_admin_queue_resend(pin, 'OA47-T20', 'oa47');
  perform pg_temp.oa47_ok(coalesce((q2->>'ok')::boolean, false) and (q2->>'already_queued')::boolean,
    'T25 중복 재발송이 already_queued 가 아님: ' || q2::text);
  perform pg_temp.oa47_ok((select count(*) from ck_outbox where order_ref = v_ref21 and kind = 'resend') = 1,
    'T25 중복 재발송으로 resend 행이 늘음');

  -- 코드 없는 주문 / 취소된 주문 / 없는 주문
  insert into ck_orders (product_order_id, channel_product_id, quantity, order_status)
  values ('OA47-T25-NO', 'OA47-CH-KYOTO', 1, 'PAYED');
  perform pg_temp.oa47_ok(ck_admin_queue_resend(pin, 'OA47-T25-NO', 'oa47') ->> 'reason' = 'no_codes',
    'T25 코드 없는 주문 재발송이 거부되지 않음');
  perform pg_temp.oa47_ok(ck_admin_queue_resend(pin, 'OA47-T24C', 'oa47') ->> 'reason' = 'cancelled',
    'T25 취소된 주문 재발송이 거부되지 않음');
  perform pg_temp.oa47_ok(ck_admin_queue_resend(pin, 'NO-SUCH-ORDER', 'oa47') ->> 'reason' = 'not_found',
    'T25 없는 주문 재발송이 거부되지 않음');

  -- 사용된 코드가 있는 취소(needs_review: used_code_cancel)는 재발송을 막는다
  select ck_order_upsert('OA47-T25-NR', 'OA47-ORD-25NR', 'OA47-CH-CLINIC', null, 1, 'PAYED',
                         null, null, null, '\x010203040506'::bytea, '6666', 'OA47-EVT-25NR') into q;
  perform ck_order_issue((q->>'order_ref')::bigint);
  perform ck_order_mark((q->>'order_ref')::bigint, 'needs_review', 'used_code_cancel', 'test');
  perform pg_temp.oa47_ok(ck_admin_queue_resend(pin, 'OA47-T25-NR', 'oa47') ->> 'reason' = 'needs_review',
    'T25 used_code_cancel 주문 재발송이 거부되지 않음');
  a := ck_admin_orders(pin, 'all', 'OA47-T25-NR', 'oa47');
  perform pg_temp.oa47_ok((a->'rows'->0->>'can_resend')::boolean = false,
    'T25 used_code_cancel 주문의 can_resend 가 참임');

  -- 자동발송 꺼짐(send_pending) 주문에 수동 재발송 → 자동 대기 행은 대체(done)되고 resend 행이 생긴다
  update ck_settings set value = 'false' where key = 'auto_send_enabled';
  select ck_order_upsert('OA47-T25D', 'OA47-ORD-25D', 'OA47-CH-BIG', null, 1, 'PAYED',
                         null, null, null, '\x010203040506'::bytea, '5555', 'OA47-EVT-25D') into q;
  perform ck_order_issue((q->>'order_ref')::bigint);
  select id into v_ref21 from ck_orders where product_order_id = 'OA47-T25D';
  q3 := ck_admin_queue_resend(pin, 'OA47-T25D', 'oa47');
  perform pg_temp.oa47_ok(coalesce((q3->>'ok')::boolean, false) and (q3->>'queued')::boolean,
    'T25 자동 꺼짐 주문 수동 재발송 실패: ' || q3::text);
  perform pg_temp.oa47_ok((select status from ck_outbox where order_ref = v_ref21 and kind = 'send_code') = 'done'
                          and (select last_error from ck_outbox where order_ref = v_ref21 and kind = 'send_code') = 'superseded_by_resend',
    'T25 자동 대기 행이 superseded 처리되지 않음');
  perform pg_temp.oa47_ok((select count(*) from ck_outbox where order_ref = v_ref21 and kind = 'resend' and status = 'pending') = 1,
    'T25 수동 재발송 행이 없음');

  insert into oa47_log values (25, 'T25 관리자 RPC 5종 (목록·마스킹·설정·매핑·재발송)', 'PASS',
    'bad_pin 거부 · phone_masked ***-****-7629 · enc 미노출 · 필터·검색 · 설정 화이트리스트·검증 · 매핑 upsert/delete · resend 새 코드 없음·중복 차단·자동 대기 대체');
end $$;

-- ---------------------------------------------------------------- T26
-- 권한 — 워커 함수는 service_role 전용 / 관리자 RPC 는 anon 허용(PIN 은 함수 안에서 검증)
do $$
begin
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_outbox_claim(integer,integer)', 'EXECUTE') = false,
    'anon 이 ck_outbox_claim 실행 가능');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_outbox_snapshot(bigint)', 'EXECUTE') = false,
    'anon 이 ck_outbox_snapshot 실행 가능');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_outbox_release(bigint,integer)', 'EXECUTE') = false,
    'anon 이 ck_outbox_release 실행 가능');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_outbox_success(bigint,text,text)', 'EXECUTE') = false,
    'anon 이 ck_outbox_success 실행 가능');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_outbox_fail(bigint,text,text,boolean)', 'EXECUTE') = false,
    'anon 이 ck_outbox_fail 실행 가능');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_outbox_abort(bigint,text,boolean,text)', 'EXECUTE') = false,
    'anon 이 ck_outbox_abort 실행 가능');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_outbox_kick()', 'EXECUTE') = false,
    'anon 이 ck_outbox_kick 실행 가능');

  perform pg_temp.oa47_ok(has_function_privilege('service_role', 'public.ck_outbox_claim(integer,integer)', 'EXECUTE'),
    'service_role 이 ck_outbox_claim 실행 불가');
  perform pg_temp.oa47_ok(has_function_privilege('service_role', 'public.ck_outbox_snapshot(bigint)', 'EXECUTE'),
    'service_role 이 ck_outbox_snapshot 실행 불가');
  perform pg_temp.oa47_ok(has_function_privilege('service_role', 'public.ck_outbox_success(bigint,text,text)', 'EXECUTE'),
    'service_role 이 ck_outbox_success 실행 불가');
  perform pg_temp.oa47_ok(has_function_privilege('service_role', 'public.ck_outbox_fail(bigint,text,text,boolean)', 'EXECUTE'),
    'service_role 이 ck_outbox_fail 실행 불가');

  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_admin_orders(text,text,text,text)', 'EXECUTE'),
    'anon 이 ck_admin_orders 실행 불가(관리자 화면 RPC)');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_admin_order_settings(text,text)', 'EXECUTE'),
    'anon 이 ck_admin_order_settings 실행 불가');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_admin_set_auto_send(text,text,text,text)', 'EXECUTE'),
    'anon 이 ck_admin_set_auto_send 실행 불가');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_admin_product_map(text,text,text,text,text,integer,boolean,text)', 'EXECUTE'),
    'anon 이 ck_admin_product_map 실행 불가');
  perform pg_temp.oa47_ok(has_function_privilege('anon', 'public.ck_admin_queue_resend(text,text,text)', 'EXECUTE'),
    'anon 이 ck_admin_queue_resend 실행 불가');

  insert into oa47_log values (26, 'T26 권한 — 워커 함수 service_role 전용·관리자 RPC anon 허용', 'PASS',
    'ck_outbox_* anon 차단 · service_role 허용 · ck_admin_*(신규 5종) anon 실행 허용');
end $$;

-- ---------------------------------------------------------------- T27
-- 실데이터 무변경 — 재고 스냅샷 대조
do $$
declare v_diff int;
begin
  select count(*)::int into v_diff
    from ck_prizes p
    join oa47_stock_snapshot s on s.series_id = p.series_id and s.grade = p.grade
   where p.remaining <> s.remaining;
  perform pg_temp.oa47_ok(v_diff = 0, 'T27 테스트 중 ck_prizes.remaining 이 바뀐 행이 있음');
  insert into oa47_log values (27, 'T27 재고 불변(ck_prizes.remaining)', 'PASS', '바뀐 행 0');
end $$;

-- 결과표
select no, name, result, detail from oa47_log order by no;

rollback;
