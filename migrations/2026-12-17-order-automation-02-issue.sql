-- ============================================================================
-- 포코코드 주문 자동발급 — 02. 발급 코어 추출 + 주문용 멱등 발급 + 취소 처리
--   2026-12-17 · 대상: public.ck_*  · 전제: 2026-12-17-order-automation-01-tables.sql
--   되돌리기: 2026-12-17-order-automation-rollback.sql
--
--   [A안 — 기존 발급 규칙을 한 곳으로 모은다]
--   ck_admin_issue(v32) 의 본문을 그대로 옮긴 내부 함수 ck_issue_core 를 만들고,
--   ck_admin_issue 는 PIN 검사만 한 뒤 그 함수를 호출하는 얇은 껍데기로 유지한다.
--     · 시그니처·반환 JSON 키·값·예외 메시지(bad_tickets·bad_count·bad_series) 동일
--     · 재고 계산(ck_prizes.remaining - ck_reserved_qty)·24/72시간·코드 알파벳·난수원·
--       8회 재시도까지 v32 와 같은 코드를 그대로 쓴다(규칙이 두 곳으로 갈라지지 않게).
--
--   [새 함수]
--     ck_issue_core(p_series, p_plan int[], p_buyer, p_order, p_memo)  내부 발급 코어(service_role)
--     ck_admin_issue(...)                기존 관리자 발급(PIN 검사 후 코어 호출) — 동작 동일
--     ck_order_plan(p_quantity, p_draws_per_unit, p_mode)  수량 → 코드 조합(순수 함수)
--     ck_setting(p_key)                  설정 읽기
--     ck_auto_send_on(p_series)          자동발송 스위치(전역 + 시리즈별)
--     ck_order_upsert(...)               주문 기록(멱등, 상품주문번호 유니크)
--     ck_order_issue(p_order_ref)        주문용 멱등 발급(핵심)
--     ck_order_mark(p_order_ref, ...)    상태·검토 사유 기록
--     ck_order_cancel(p_order_ref, ...)  취소(미사용 회수 / 사용분·부분취소는 needs_review)
--
--   [권한]
--     주문 경로 함수는 service_role 전용(PIN 을 쓰지 않는다 — 관리자 PIN 을 서버 비밀로
--     복제하지 않기 위해). anon/authenticated 실행 금지. ck_admin_issue 만 기존대로 anon 허용.
--
--   [주의 — 발송]
--     1차 자동발송은 네이버 스마트알림(NSA) 단독, disableSms:true, 문자 대체발송 없음
--     (솔라피 국외 IP 문자발송 차단, 2026-12-11 공지). 이 파일은 발송을 하지 않는다 —
--     발급 직후 항상 send_pending 으로 두고, 실제 발송은 아웃박스 워커(4단계)가
--     ck_auto_send_on() 을 다시 확인해 결정한다.
-- ============================================================================

begin;

-- ---------------------------------------------------------------------------
-- 1) 내부 발급 코어 — v32 ck_admin_issue 본문을 그대로 옮긴 것
--    p_plan: 코드별 뽑기 횟수 배열(각 값 1·3·5·10). 관리자 발급은 같은 값 N개를 넘긴다.
-- ---------------------------------------------------------------------------
create or replace function public.ck_issue_core(
  p_series text,
  p_plan   integer[],
  p_buyer  text default null,
  p_order  text default null,
  p_memo   text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  alphabet constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  v_plan int[] := coalesce(p_plan, array[]::int[]);
  v_count int := coalesce(array_length(coalesce(p_plan, array[]::int[]), 1), 0);
  v_need int := 0;
  v_remaining int;
  v_reserved int;
  v_available int;
  v_expires timestamptz;
  v_hours int;
  v_codes text[] := '{}';
  v_code text;
  i int;
  attempt int;
  k int;
begin
  -- ck_admin_issue 와 같은 검사·같은 예외 이름
  if v_count > 0 and exists (select 1 from unnest(v_plan) x where x is null or x not in (1,3,5,10)) then
    raise exception 'bad_tickets';
  end if;
  if v_count < 1 or v_count > 50 then raise exception 'bad_count'; end if;
  if not exists (select 1 from ck_series where id = p_series) then raise exception 'bad_series'; end if;

  select coalesce(sum(x), 0)::int into v_need from unnest(v_plan) x;

  -- 같은 판의 발급은 한 줄로 직렬화 (동시에 발급해도 수량을 넘지 않는다)
  perform 1 from ck_series where id = p_series for update;

  -- 남은 일반 티켓(박스 재고)
  select coalesce(sum(p.remaining), 0)::int into v_remaining
  from ck_prizes p
  where p.series_id = p_series and p.grade <> 'last';

  -- 아직 쓸 수 있는 코드에 남아 있는 횟수 합 (만료됐어도 보호 시간이 남은 코드 포함)
  v_reserved := ck_reserved_qty(p_series);

  v_available := greatest(v_remaining - v_reserved, 0);

  if v_need > v_available then
    return jsonb_build_object(
      'ok', false,
      'reason', 'over_capacity',
      'available', v_available,
      'need', v_need,
      'remaining', v_remaining,
      'reserved', v_reserved
    );
  end if;

  -- 만료시간: 이번 발급까지 끝난 뒤의 '판매 가능 수량'이 10장 이하면 24시간, 아니면 72시간
  v_hours := case when (v_available - v_need) <= 10 then 24 else 72 end;
  v_expires := now() + (v_hours || ' hours')::interval;

  for k in 1..v_count loop
    v_code := null;
    for attempt in 1..8 loop
      v_code := 'POKO-';
      for i in 1..4 loop
        v_code := v_code || substr(alphabet,
          1 + (get_byte(extensions.gen_random_bytes(1), 0) % length(alphabet)), 1);
      end loop;
      v_code := v_code || '-';
      for i in 1..4 loop
        v_code := v_code || substr(alphabet,
          1 + (get_byte(extensions.gen_random_bytes(1), 0) % length(alphabet)), 1);
      end loop;
      begin
        insert into ck_codes (code, series_id, tickets, buyer_name, shop_order_no, memo, expires_at)
        values (v_code, p_series, v_plan[k], nullif(p_buyer,''), nullif(p_order,''), nullif(p_memo,''), v_expires);
        exit;
      exception when unique_violation then
        v_code := null;   -- 다시 생성
      end;
    end loop;
    if v_code is null then raise exception 'code_generation_failed'; end if;
    v_codes := v_codes || v_code;
  end loop;

  return jsonb_build_object(
    'ok', true,
    'code', v_codes[1],
    'codes', to_jsonb(v_codes),
    'count', v_count,
    'series_id', p_series,
    'tickets', v_plan[1],
    'expires_at', v_expires,
    'expires_hours', v_hours,
    'remaining', v_remaining,
    'reserved', v_reserved,
    'available', greatest(v_available - v_need, 0),
    'available_after', greatest(v_available - v_need, 0)
  );
end;
$function$;

comment on function public.ck_issue_core(text, integer[], text, text, text) is
  '내부 발급 코어 — v32 ck_admin_issue 본문 그대로(재고·예약·24/72·코드 생성). service_role 전용, PIN 없음.';

-- ---------------------------------------------------------------------------
-- 2) ck_admin_issue — PIN 검사 후 코어 호출 (시그니처·동작·반환값 동일)
--    v32 정의를 create or replace 로 덮어써 기존 실행 권한(grant)을 유지한다.
-- ---------------------------------------------------------------------------
create or replace function public.ck_admin_issue(
  p_pin text,
  p_series text,
  p_tickets integer,
  p_buyer text default null,
  p_order text default null,
  p_memo text default null,
  p_count integer default 1,
  p_client text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_count int := coalesce(p_count, 1);
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  -- 검사 순서·예외 이름을 v32 와 같게 유지한다(bad_tickets → bad_count → bad_series)
  if p_tickets is null or p_tickets not in (1,3,5,10) then raise exception 'bad_tickets'; end if;
  if v_count < 1 or v_count > 50 then raise exception 'bad_count'; end if;

  return ck_issue_core(p_series, array_fill(p_tickets, array[v_count]), p_buyer, p_order, p_memo);
end;
$function$;

comment on function public.ck_admin_issue(text, text, integer, text, text, text, integer, text) is
  '관리자 발급 — PIN 검사 후 ck_issue_core 호출. v32 와 시그니처·동작·반환 JSON 동일.';

-- ---------------------------------------------------------------------------
-- 3) 수량 → 코드 조합 (순수 함수)
--    one_per_unit     : 구매 1개당 1회권 코드 1개 — 2026-12-17 확정(주문 발급은 이 방식 고정)
--    single_when_exact: 10 → 5 → 3 → 1 순서로 묶어 코드 수를 줄인다 — 승인되지 않아 주문 경로에서는 쓰지 않는다
--    예) single_when_exact: 3→[3] · 4→[3,1] · 5→[5] · 7→[5,1,1] · 8→[5,3] · 9→[5,3,1] · 11→[10,1] · 20→[10,10]
-- ---------------------------------------------------------------------------
create or replace function public.ck_order_plan(
  p_quantity int,
  p_draws_per_unit int default 1,
  p_mode text default 'one_per_unit'
) returns integer[]
language plpgsql
immutable
as $function$
declare
  v_total int := coalesce(p_quantity, 0) * greatest(coalesce(p_draws_per_unit, 1), 1);
  v_out int[] := '{}';
  v_left int;
  i int;
begin
  if p_quantity is null or p_quantity < 1 or v_total < 1 then
    return '{}';
  end if;

  if lower(btrim(coalesce(p_mode, ''))) = 'single_when_exact' then
    v_left := v_total;
    while v_left >= 10 loop v_out := v_out || 10; v_left := v_left - 10; end loop;
    if v_left >= 5 then v_out := v_out || 5; v_left := v_left - 5; end if;
    if v_left >= 3 then v_out := v_out || 3; v_left := v_left - 3; end if;
    for i in 1..v_left loop v_out := v_out || 1; end loop;
    return v_out;
  end if;

  return array_fill(1, array[v_total]);
end;
$function$;

comment on function public.ck_order_plan(integer, integer, text) is
  '수량 → 코드별 뽑기 횟수 배열. 기본 one_per_unit(1개당 1회권 1장), single_when_exact 는 10·5·3·1 로 묶음.';

-- ---------------------------------------------------------------------------
-- 4) 설정 읽기 / 자동발송 스위치
-- ---------------------------------------------------------------------------
create or replace function public.ck_setting(p_key text)
returns text
language sql
stable
security definer
set search_path = public, extensions
as $function$
  select nullif(btrim(value), '') from public.ck_settings where key = p_key;
$function$;

comment on function public.ck_setting(text) is 'ck_settings 단일 키 읽기(빈 문자열은 null). 없으면 null.';

create or replace function public.ck_auto_send_on(p_series text)
returns boolean
language plpgsql
stable
security definer
set search_path = public, extensions
as $function$
declare
  v_on   text;
  v_list text;
begin
  select value into v_on from ck_settings where key = 'auto_send_enabled';
  if lower(btrim(coalesce(v_on, ''))) <> 'true' then
    return false;
  end if;

  select value into v_list from ck_settings where key = 'auto_send_series';
  if btrim(coalesce(v_list, '')) = '' then
    return true;                       -- 목록이 비면 전 시리즈
  end if;

  return exists (
    select 1
    from unnest(string_to_array(v_list, ',')) x
    where btrim(x) = p_series
  );
end;
$function$;

comment on function public.ck_auto_send_on(text) is
  '자동발송 여부(전역 auto_send_enabled + 시리즈 목록 auto_send_series). 발송 직전에 다시 확인한다.';

-- ---------------------------------------------------------------------------
-- 5) 주문 기록 (멱등) — 상품주문번호 유니크
--    Edge Function 이 웹훅마다 호출한다. 실패해도 주문 행은 남겨 실패 사실을 기록한다(2단계 커밋).
-- ---------------------------------------------------------------------------
create or replace function public.ck_order_upsert(
  p_product_order_id   text,
  p_order_id           text default null,
  p_channel_product_id text default null,
  p_option_id          text default null,
  p_quantity           int  default null,
  p_order_status       text default null,
  p_claim_status       text default null,
  p_claim_type         text default null,
  p_buyer_name         text default null,
  p_phone_enc          bytea default null,
  p_phone_last4        text default null,
  p_event_key          text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_pid    text := btrim(coalesce(p_product_order_id, ''));
  v_id     bigint;
  v_is_new boolean := false;
  v_status text;
begin
  if v_pid = '' then
    return jsonb_build_object('ok', false, 'reason', 'no_product_order_id');
  end if;

  insert into ck_orders (product_order_id, order_id, channel_product_id, option_id, quantity,
                         order_status, claim_status, claim_type, last_event_key, buyer_name,
                         buyer_phone_enc, buyer_phone_last4, ordered_at)
  values (v_pid,
          nullif(btrim(coalesce(p_order_id, '')), ''),
          nullif(btrim(coalesce(p_channel_product_id, '')), ''),
          nullif(btrim(coalesce(p_option_id, '')), ''),
          p_quantity,
          nullif(btrim(coalesce(p_order_status, '')), ''),
          nullif(btrim(coalesce(p_claim_status, '')), ''),
          nullif(btrim(coalesce(p_claim_type, '')), ''),
          nullif(btrim(coalesce(p_event_key, '')), ''),
          nullif(btrim(coalesce(p_buyer_name, '')), ''),
          p_phone_enc,
          nullif(btrim(coalesce(p_phone_last4, '')), ''),
          now())
  on conflict (product_order_id) do nothing
  returning id into v_id;

  v_is_new := v_id is not null;

  if not v_is_new then
    -- 같은 주문이 다시 왔다: 행을 잠그고 바뀐 값만 갱신한다(수량은 코드가 붙은 뒤 바꾸지 않는다)
    select id into v_id from ck_orders where product_order_id = v_pid for update;
  end if;

  update ck_orders o
     set order_id           = coalesce(nullif(btrim(coalesce(p_order_id, '')), ''), o.order_id),
         channel_product_id = coalesce(nullif(btrim(coalesce(p_channel_product_id, '')), ''), o.channel_product_id),
         option_id          = coalesce(nullif(btrim(coalesce(p_option_id, '')), ''), o.option_id),
         order_status       = coalesce(nullif(btrim(coalesce(p_order_status, '')), ''), o.order_status),
         claim_status       = coalesce(nullif(btrim(coalesce(p_claim_status, '')), ''), o.claim_status),
         claim_type         = coalesce(nullif(btrim(coalesce(p_claim_type, '')), ''), o.claim_type),
         last_event_key     = coalesce(nullif(btrim(coalesce(p_event_key, '')), ''), o.last_event_key),
         buyer_name         = coalesce(nullif(btrim(coalesce(p_buyer_name, '')), ''), o.buyer_name),
         buyer_phone_enc    = coalesce(p_phone_enc, o.buyer_phone_enc),
         buyer_phone_last4  = coalesce(nullif(btrim(coalesce(p_phone_last4, '')), ''), o.buyer_phone_last4),
         quantity           = case
                                when p_quantity is null then o.quantity
                                when exists (select 1 from ck_order_codes oc where oc.order_ref = o.id) then o.quantity
                                else p_quantity
                              end
   where o.id = v_id
  returning o.fulfillment_status into v_status;

  return jsonb_build_object('ok', true, 'order_ref', v_id, 'is_new', v_is_new,
                            'fulfillment_status', v_status);
end;
$function$;

comment on function public.ck_order_upsert(text,text,text,text,integer,text,text,text,text,bytea,text,text) is
  '상품주문 기록(멱등). 같은 상품주문번호는 새 행을 만들지 않고 상태·수신번호만 갱신한다.';

-- ---------------------------------------------------------------------------
-- 6) 주문용 멱등 발급 (핵심)
--    - product_order_id 기준 멱등: 이미 코드가 있으면 새 코드 없이 기존 코드를 반환
--    - 결제완료(PAYED)만 발급, 매핑·조합·재고 검사 실패 시 부분 발급 없이 needs_review
--    - 재고·예약·24/72 규칙은 ck_issue_core(관리자 발급과 같은 함수)가 담당
--    - 발급 후 항상 send_pending + 아웃박스 1행(자동발송 여부는 워커가 결정)
-- ---------------------------------------------------------------------------
create or replace function public.ck_order_issue(p_order_ref bigint)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  o            ck_orders;
  v_series     text;
  v_per        int;
  v_mode       text;
  v_plan       int[];
  v_count      int;
  v_need       int := 0;
  v_res        jsonb;
  v_codes      jsonb;
  v_codes_arr  text[];
  v_reason     text;
  v_detail     text;
  v_total      int := 0;
  i            int;
begin
  -- 같은 주문의 동시 호출을 직렬화한다
  select * into o from ck_orders where id = p_order_ref for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_order', 'order_ref', p_order_ref);
  end if;

  -- (1) 멱등 — 이미 연결된 코드가 있으면 새 코드를 만들지 않는다
  if exists (select 1 from ck_order_codes where order_ref = o.id) then
    select coalesce(jsonb_agg(jsonb_build_object(
             'code', oc.code, 'draw_count', oc.draw_count, 'expires_at', c.expires_at,
             'revoked', c.revoked, 'used', c.used) order by oc.seq), '[]'::jsonb),
           coalesce(sum(oc.draw_count), 0)::int
      into v_codes, v_total
      from ck_order_codes oc
      join ck_codes c on c.code = oc.code
     where oc.order_ref = o.id;

    return jsonb_build_object(
      'ok', true, 'idempotent', true, 'order_ref', o.id,
      'series_id', o.series_id, 'quantity', o.quantity,
      'codes', v_codes, 'total_draws', v_total,
      'fulfillment_status', o.fulfillment_status, 'issued_at', o.issued_at);
  end if;

  -- (2) 취소된 주문은 발급하지 않는다
  if o.fulfillment_status = 'cancelled' then
    return jsonb_build_object('ok', false, 'reason', 'cancelled', 'order_ref', o.id);
  end if;

  -- (3) 결제완료만 발급한다 (원문 상태값 비교 — 표기 값은 확인 필요)
  if o.order_status is distinct from 'PAYED' then
    return jsonb_build_object('ok', false, 'reason', 'not_paid', 'order_ref', o.id,
                              'order_status', o.order_status);
  end if;

  if o.quantity is null or o.quantity < 1 then
    update ck_orders
       set fulfillment_status = 'needs_review', needs_review_reason = 'bad_quantity',
           last_error = 'bad_quantity: 주문 수량 없음'
     where id = o.id;
    return jsonb_build_object('ok', false, 'reason', 'bad_quantity', 'order_ref', o.id);
  end if;

  -- (4) 상품 → 시리즈 매핑 (없으면 발급하지 않고 검토 대상)
  select m.series_id, m.draws_per_unit into v_series, v_per
    from ck_product_map m
   where m.channel_product_id = o.channel_product_id
     and coalesce(m.option_id, '') = coalesce(o.option_id, '')
     and m.active
   order by m.id
   limit 1;

  if v_series is null then
    update ck_orders
       set fulfillment_status = 'needs_review', needs_review_reason = 'no_mapping',
           last_error = format('no_mapping: channel_product_id=%s option_id=%s',
                               coalesce(o.channel_product_id, '-'), coalesce(o.option_id, '-'))
     where id = o.id;
    return jsonb_build_object('ok', false, 'reason', 'no_mapping', 'order_ref', o.id);
  end if;

  -- 시리즈를 먼저 확정 (ck_order_codes 검증 트리거가 시리즈를 검사할 수 있게)
  if o.series_id is distinct from v_series then
    update ck_orders set series_id = v_series where id = o.id;
  end if;

  -- (5) 수량 → 코드 조합, 합계가 정확히 일치해야 한다
  --     코드 묶음 방식은 2026-12-17 조미연 님 승인으로 "구매 1개당 1회권 코드 1장"(one_per_unit) 고정이다.
  --     single_when_exact 는 승인되지 않았으므로 설정값이 무엇이든 발급은 이 방식으로만 한다.
  --     (ck_order_plan 은 두 방식을 모두 계산할 수 있게 두었지만, 주문 경로는 one_per_unit 만 쓴다.)
  v_mode  := 'one_per_unit';
  v_plan  := ck_order_plan(o.quantity, v_per, v_mode);
  v_count := coalesce(array_length(v_plan, 1), 0);
  select coalesce(sum(x), 0)::int into v_need from unnest(v_plan) x;

  if v_count < 1 or v_need is distinct from o.quantity then
    update ck_orders
       set fulfillment_status = 'needs_review', needs_review_reason = 'bad_combo',
           last_error = format('bad_combo: quantity=%s draws_per_unit=%s plan=%s need=%s mode=%s',
                               o.quantity, v_per, v_plan::text, v_need, v_mode)
     where id = o.id;
    return jsonb_build_object('ok', false, 'reason', 'bad_combo', 'order_ref', o.id,
                              'need', v_need, 'quantity', o.quantity);
  end if;

  if v_count > 50 then
    update ck_orders
       set fulfillment_status = 'needs_review', needs_review_reason = 'too_many_codes',
           last_error = format('too_many_codes: 코드 %s장 필요(상한 50) — 수동 분할 발급 필요', v_count)
     where id = o.id;
    return jsonb_build_object('ok', false, 'reason', 'too_many_codes', 'order_ref', o.id,
                              'codes', v_count);
  end if;

  -- (6) 발급 — 재고·예약·24/72 규칙은 관리자 발급과 같은 코어를 쓴다.
  --     예외가 나면 이 함수 전체가 롤백되어 부분 발급이 남지 않는다.
  v_res := ck_issue_core(v_series, v_plan, o.buyer_name, o.order_id, 'auto:' || o.product_order_id);

  if not coalesce((v_res->>'ok')::boolean, false) then
    v_reason := coalesce(v_res->>'reason', 'issue_failed');
    if v_reason = 'over_capacity' then
      v_detail := format('over_capacity: need=%s available=%s remaining=%s reserved=%s',
                         v_res->>'need', v_res->>'available', v_res->>'remaining', v_res->>'reserved');
    else
      v_detail := v_reason;
    end if;
    update ck_orders
       set fulfillment_status = 'needs_review',
           needs_review_reason = case when v_reason = 'over_capacity' then 'over_capacity' else 'issue_failed' end,
           last_error = v_detail
     where id = o.id;
    return v_res || jsonb_build_object('order_ref', o.id);
  end if;

  -- (7) 주문-코드 연결 (시리즈·횟수는 트리거가 한 번 더 검증)
  v_codes := v_res->'codes';
  select coalesce(array_agg(t order by ord), '{}'::text[])
    into v_codes_arr
    from jsonb_array_elements_text(v_codes) with ordinality as t(t, ord);

  for i in 1..v_count loop
    insert into ck_order_codes (order_ref, code, draw_count, seq)
    values (o.id, v_codes_arr[i], v_plan[i], i);
  end loop;

  -- (8) 상태 전이 + 아웃박스(주문당 자동 발송 1행)
  update ck_orders
     set issued_at = now(), fulfillment_status = 'send_pending',
         needs_review_reason = null, last_error = null
   where id = o.id;

  insert into ck_outbox (order_ref, kind, dedupe_key)
  values (o.id, 'send_code', 'auto:' || o.id)
  on conflict (dedupe_key) do nothing;

  return jsonb_build_object(
    'ok', true, 'idempotent', false, 'order_ref', o.id,
    'series_id', v_series, 'quantity', o.quantity,
    'codes', v_codes, 'total_draws', v_need,
    'expires_at', v_res->'expires_at', 'expires_hours', v_res->'expires_hours',
    'available_after', v_res->'available_after');
end;
$function$;

comment on function public.ck_order_issue(bigint) is
  '주문용 멱등 발급 — 같은 주문은 기존 코드를 반환하고, 매핑·조합·재고 실패는 부분 발급 없이 needs_review 로 남긴다. service_role 전용.';

-- ---------------------------------------------------------------------------
-- 7) 상태·검토 사유 기록
-- ---------------------------------------------------------------------------
create or replace function public.ck_order_mark(
  p_order_ref bigint,
  p_status    text,
  p_reason    text default null,
  p_error     text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_status text := nullif(btrim(coalesce(p_status, '')), '');
  v_row    ck_orders;
begin
  if v_status is null or v_status not in
     ('pending_issue','issued','send_pending','sent','send_failed','cancelled','needs_review') then
    return jsonb_build_object('ok', false, 'reason', 'bad_status');
  end if;

  update ck_orders
     set fulfillment_status  = v_status,
         needs_review_reason = case when v_status = 'needs_review'
                                    then nullif(btrim(coalesce(p_reason, '')), '')
                                    else needs_review_reason end,
         last_error          = case when p_error is not null then left(p_error, 1000) else last_error end
   where id = p_order_ref
  returning * into v_row;

  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_order', 'order_ref', p_order_ref);
  end if;

  return jsonb_build_object('ok', true, 'order_ref', v_row.id,
                            'fulfillment_status', v_row.fulfillment_status,
                            'needs_review_reason', v_row.needs_review_reason);
end;
$function$;

comment on function public.ck_order_mark(bigint, text, text, text) is
  '주문 상태·검토 사유·오류 기록. 반품·교환 등 자동 회수하지 않는 클레임을 needs_review 로 남길 때 쓴다.';

-- ---------------------------------------------------------------------------
-- 8) 취소 처리
--    - 코드 전부 미사용  → 코드 무효화(ck_codes.revoked=true) + 예약분 자동 해제
--      (발급은 ck_prizes.remaining 을 줄이지 않았으므로, 되돌릴 재고는 없고 예약만 풀린다)
--    - 사용된 코드가 하나라도 있으면 자동 처리 금지 → needs_review('used_code_cancel')
--    - 부분 취소(remainQuantity 감소) → needs_review('partial_claim')
-- ---------------------------------------------------------------------------
create or replace function public.ck_order_cancel(
  p_order_ref      bigint,
  p_claim_status   text default null,
  p_claim_type     text default null,
  p_remain_quantity int default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  o          ck_orders;
  v_codes    int := 0;
  v_used     int := 0;
  v_revoked  int := 0;
  v_released int := 0;
  v_claim_status text := nullif(btrim(coalesce(p_claim_status, '')), '');
  v_claim_type   text := nullif(btrim(coalesce(p_claim_type, '')), '');
begin
  select * into o from ck_orders where id = p_order_ref for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_order', 'order_ref', p_order_ref);
  end if;

  if o.fulfillment_status = 'cancelled' then
    return jsonb_build_object('ok', true, 'idempotent', true, 'order_ref', o.id,
                              'fulfillment_status', 'cancelled');
  end if;

  select count(*)::int into v_codes from ck_order_codes where order_ref = o.id;
  select count(*)::int into v_used
    from ck_order_codes oc
    join ck_codes c on c.code = oc.code
   where oc.order_ref = o.id and c.used > 0;

  -- (a) 사용된 코드가 있는 취소 — 자동 처리 금지
  if v_used > 0 then
    update ck_orders
       set fulfillment_status = 'needs_review', needs_review_reason = 'used_code_cancel',
           claim_status = coalesce(v_claim_status, claim_status),
           claim_type   = coalesce(v_claim_type, claim_type),
           last_error   = format('used_code_cancel: 사용된 코드 %s장 — 수동 정산 필요', v_used)
     where id = o.id;
    update ck_outbox set status = 'done'
     where order_ref = o.id and status in ('pending','sending');
    return jsonb_build_object('ok', false, 'reason', 'used_code_cancel', 'order_ref', o.id,
                              'used_codes', v_used);
  end if;

  -- (b) 부분 취소 — 자동 처리 금지
  if p_remain_quantity is not null and o.quantity is not null and p_remain_quantity < o.quantity then
    update ck_orders
       set fulfillment_status = 'needs_review', needs_review_reason = 'partial_claim',
           claim_status = coalesce(v_claim_status, claim_status),
           claim_type   = coalesce(v_claim_type, claim_type),
           last_error   = format('partial_claim: 주문 %s개 중 잔여 %s개 — 수동 정산 필요',
                                 o.quantity, p_remain_quantity)
     where id = o.id;
    update ck_outbox set status = 'done'
     where order_ref = o.id and status in ('pending','sending');
    return jsonb_build_object('ok', false, 'reason', 'partial_claim', 'order_ref', o.id,
                              'quantity', o.quantity, 'remain_quantity', p_remain_quantity);
  end if;

  -- (c) 미사용 코드 회수 → 예약분 해제(ck_reserved_qty 가 revoked=false 만 센다)
  select coalesce(sum(greatest(c2.tickets - c2.used, 0)), 0)::int into v_released
    from ck_order_codes oc
    join ck_codes c2 on c2.code = oc.code
   where oc.order_ref = o.id and oc.revoked_at is null;

  update ck_codes c
     set revoked = true
    from ck_order_codes oc
   where oc.order_ref = o.id and c.code = oc.code
     and c.revoked = false and c.used = 0;
  get diagnostics v_revoked = row_count;

  update ck_order_codes
     set revoked_at = now(), revoke_reason = coalesce(v_claim_type, 'claim_cancel')
   where order_ref = o.id and revoked_at is null;

  update ck_outbox set status = 'done'
   where order_ref = o.id and status in ('pending','sending');

  update ck_orders
     set fulfillment_status = 'cancelled',
         needs_review_reason = null,
         last_error = null,
         claim_status = coalesce(v_claim_status, claim_status),
         claim_type   = coalesce(v_claim_type, claim_type)
   where id = o.id;

  return jsonb_build_object('ok', true, 'cancelled', true, 'order_ref', o.id,
                            'codes', v_codes, 'revoked', v_revoked, 'released_draws', v_released);
end;
$function$;

comment on function public.ck_order_cancel(bigint, text, text, integer) is
  '취소 — 미사용 코드만 무효화하고 예약분을 해제한다. 사용된 코드가 있거나 부분 취소면 처리하지 않고 needs_review 로 남긴다.';

-- ---------------------------------------------------------------------------
-- 9) 권한 — 주문 경로는 service_role 전용 (PIN 미사용)
--    ck_admin_issue 의 기존 grant(anon, authenticated)는 create or replace 로 유지된다.
-- ---------------------------------------------------------------------------
revoke all on function public.ck_issue_core(text, integer[], text, text, text)
  from public, anon, authenticated;
revoke all on function public.ck_order_plan(integer, integer, text)
  from public, anon, authenticated;
revoke all on function public.ck_setting(text)
  from public, anon, authenticated;
revoke all on function public.ck_auto_send_on(text)
  from public, anon, authenticated;
revoke all on function public.ck_order_upsert(text,text,text,text,integer,text,text,text,text,bytea,text,text)
  from public, anon, authenticated;
revoke all on function public.ck_order_issue(bigint)
  from public, anon, authenticated;
revoke all on function public.ck_order_mark(bigint, text, text, text)
  from public, anon, authenticated;
revoke all on function public.ck_order_cancel(bigint, text, text, integer)
  from public, anon, authenticated;
revoke all on function public.ck_order_codes_guard()
  from public, anon, authenticated;
revoke all on function public.ck_order_touch_updated_at()
  from public, anon, authenticated;

grant execute on function public.ck_issue_core(text, integer[], text, text, text) to service_role;
grant execute on function public.ck_order_plan(integer, integer, text) to service_role;
grant execute on function public.ck_setting(text) to service_role;
grant execute on function public.ck_auto_send_on(text) to service_role;
grant execute on function public.ck_order_upsert(text,text,text,text,integer,text,text,text,text,bytea,text,text) to service_role;
grant execute on function public.ck_order_issue(bigint) to service_role;
grant execute on function public.ck_order_mark(bigint, text, text, text) to service_role;
grant execute on function public.ck_order_cancel(bigint, text, text, integer) to service_role;

-- 관리자 발급은 기존처럼 anon(관리자 화면)에서 호출하되 함수 안에서 PIN 을 검증한다
grant execute on function public.ck_admin_issue(text, text, integer, text, text, text, integer, text)
  to anon, authenticated;

commit;
