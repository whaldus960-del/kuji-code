-- ============================================================================
-- 포코코드 주문 자동화 — 04. 관리자 RPC 5종 (7단계)
--   2026-12-17 · 전제: 01-tables / 02-issue / 03-cron 적용 후
--   되돌리기: 2026-12-17-order-automation-rollback-03-04.sql
--
--   [이 파일이 만드는 것 — 전부 PIN 검증(ck_check_pin)을 함수 안에서 한다]
--     ck_admin_orders(p_pin, p_filter, p_q, p_client)
--         주문 목록 + 상태 필터 + 검색 + 코드·발송로그·아웃박스 요약 (전화번호는 마스킹만)
--     ck_admin_order_settings(p_pin, p_client)
--         ck_settings 전체 읽기(talkId·templateId·sender·webhook_mode·재시도 한도 등)
--     ck_admin_set_auto_send(p_pin, p_key, p_value, p_client)
--         허용된 설정 키만 저장(자동발송 on/off·시리즈·웹훅 모드·톡톡/템플릿 ID·발신번호·재시도·보관일)
--     ck_admin_product_map(p_pin, p_action, p_channel_product_id, p_option_id, p_series, p_draws, p_active, p_client)
--         상품-시리즈 매핑 조회/등록·수정/삭제
--     ck_admin_queue_resend(p_pin, p_product_order_id, p_client)
--         같은 코드로 재발송 예약(ck_outbox kind='resend') — 새 코드 발급 없음
--
--   [기존 패턴 그대로]
--     · security definer + set search_path = public, extensions
--     · anon/authenticated 실행 허용, 함수 안에서 ck_check_pin(p_pin, p_client) 실패 시 {ok:false, reason:'bad_pin'}
--     · 신규 테이블은 anon 권한 없음 → 관리자 화면도 RPC 로만 읽는다
--     · 기존 테이블·함수는 수정하지 않는다(읽기 + ck_outbox INSERT 만)
--     · 전화번호는 원문을 저장·반환하지 않는다 — 화면에는 ***-****-뒷4자리만
-- ============================================================================

begin;

-- ---------------------------------------------------------------------------
-- 1) 주문 목록
--    p_filter: all | pending_issue | needs_review | send_pending | send_failed | sent | cancelled
--    p_q: 상품주문번호 · 주문번호 · 전화 뒷4자리 검색
--    codes[].code 는 관리자에게 원문(기존 코드 내역과 같은 정책), 전화번호는 마스킹만.
-- ---------------------------------------------------------------------------
create or replace function public.ck_admin_orders(
  p_pin    text,
  p_filter text default 'all',
  p_q      text default null,
  p_client text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_filter text := lower(btrim(coalesce(p_filter, 'all')));
  v_q      text := left(nullif(btrim(coalesce(p_q, '')), ''), 64);
  v_rows   jsonb;
  v_counts jsonb;
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;

  if v_filter not in ('all', 'pending_issue', 'needs_review', 'send_pending',
                      'send_failed', 'sent', 'cancelled') then
    v_filter := 'all';
  end if;

  select coalesce(jsonb_agg(r order by r.created_at desc), '[]'::jsonb) into v_rows
  from (
    select
      o.id as order_ref,
      o.product_order_id,
      o.order_id,
      o.channel_product_id,
      o.option_id,
      o.series_id,
      s.vol as series_vol,
      s.short as series_short,
      s.name as series_name,
      o.quantity,
      o.order_status,
      o.claim_status,
      o.claim_type,
      o.fulfillment_status,
      o.needs_review_reason,
      o.last_error,
      case when o.buyer_phone_last4 is not null
           then '***-****-' || o.buyer_phone_last4
           else null end as phone_masked,
      (o.buyer_phone_enc is not null and o.phone_purged_at is null) as has_phone,
      (o.phone_purged_at is not null) as phone_purged,
      o.ordered_at,
      o.issued_at,
      o.sent_at,
      o.created_at,
      coalesce((
        select jsonb_agg(jsonb_build_object(
                 'code', oc.code,
                 'draw_count', oc.draw_count,
                 'seq', oc.seq,
                 'expires_at', c.expires_at,
                 'used', c.used,
                 'tickets', c.tickets,
                 'revoked', c.revoked,
                 'revoked_at', oc.revoked_at,
                 'left_count', greatest(c.tickets - c.used, 0)
               ) order by oc.seq)
          from ck_order_codes oc
          join ck_codes c on c.code = oc.code
         where oc.order_ref = o.id
      ), '[]'::jsonb) as codes,
      coalesce((
        select sum(oc.draw_count) from ck_order_codes oc where oc.order_ref = o.id
      ), 0)::int as total_draws,
      coalesce((
        select jsonb_agg(jsonb_build_object(
                 'id', l.id,
                 'channel', l.channel,
                 'status', l.status,
                 'attempt_count', l.attempt_count,
                 'dedupe_key', l.dedupe_key,
                 'template_id', l.template_id,
                 'provider_message_id', l.provider_message_id,
                 'error_code', l.error_code,
                 'error_message', l.error_message,
                 'created_at', l.created_at,
                 'updated_at', l.updated_at
               ) order by l.created_at desc)
        from (
          select ml.* from ck_message_logs ml
           where ml.order_ref = o.id
           order by ml.created_at desc
           limit 10
        ) l
      ), '[]'::jsonb) as logs,
      ob.kind as outbox_kind,
      ob.status as outbox_status,
      ob.attempts as outbox_attempts,
      ob.next_retry_at as outbox_next_retry_at,
      ob.last_error as outbox_last_error,
      ob.dedupe_key as outbox_dedupe_key,
      (ob.kind = 'resend' and ob.status in ('pending', 'sending')) as resend_pending,
      (o.fulfillment_status <> 'cancelled'
        and coalesce(o.needs_review_reason, '') not in ('used_code_cancel', 'partial_claim')
        and exists (select 1 from ck_order_codes oc2
                     where oc2.order_ref = o.id and oc2.revoked_at is null)
        and o.buyer_phone_enc is not null
        and o.phone_purged_at is null) as can_resend
    from ck_orders o
    left join ck_series s on s.id = o.series_id
    left join lateral (
      select x.kind, x.status, x.attempts, x.next_retry_at, x.last_error, x.dedupe_key
        from ck_outbox x
       where x.order_ref = o.id
       order by (x.status in ('pending', 'sending')) desc, x.id desc
       limit 1
    ) ob on true
    where (v_filter = 'all' or o.fulfillment_status = v_filter)
      and (
        v_q is null
        or o.product_order_id ilike '%' || v_q || '%'
        or coalesce(o.order_id, '') ilike '%' || v_q || '%'
        or coalesce(o.buyer_phone_last4, '') = v_q
        or coalesce(o.buyer_phone_last4, '') like '%' || v_q
      )
    order by o.created_at desc
    limit 200
  ) r;

  select jsonb_build_object(
    'all', count(*),
    'pending_issue', count(*) filter (where fulfillment_status = 'pending_issue'),
    'needs_review', count(*) filter (where fulfillment_status = 'needs_review'),
    'send_pending', count(*) filter (where fulfillment_status = 'send_pending'),
    'send_failed', count(*) filter (where fulfillment_status = 'send_failed'),
    'sent', count(*) filter (where fulfillment_status = 'sent'),
    'cancelled', count(*) filter (where fulfillment_status = 'cancelled')
  ) into v_counts
  from ck_orders;

  return jsonb_build_object(
    'ok', true, 'filter', v_filter, 'rows', v_rows, 'counts', v_counts,
    'limit', 200, 'server_now', now()
  );
end;
$function$;

comment on function public.ck_admin_orders(text, text, text, text) is
  '관리자 주문 목록 — 필터·검색·코드·발송로그·아웃박스 요약. 전화번호는 ***-****-뒷4자리만 반환. PIN 검증.';

-- ---------------------------------------------------------------------------
-- 2) 설정 읽기
-- ---------------------------------------------------------------------------
create or replace function public.ck_admin_order_settings(
  p_pin    text,
  p_client text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_settings jsonb;
  v_notes    jsonb;
  v_updated  jsonb;
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;

  select coalesce(jsonb_object_agg(key, value), '{}'::jsonb) into v_settings from ck_settings;
  select coalesce(jsonb_object_agg(key, coalesce(note, '')), '{}'::jsonb) into v_notes from ck_settings;
  select coalesce(jsonb_object_agg(key, updated_at), '{}'::jsonb) into v_updated from ck_settings;

  return jsonb_build_object('ok', true, 'settings', v_settings, 'notes', v_notes,
                            'updated_at', v_updated);
end;
$function$;

comment on function public.ck_admin_order_settings(text, text) is
  '관리자 자동발송 설정 읽기(ck_settings 전체: key→value/note/updated_at). PIN 검증.';

-- ---------------------------------------------------------------------------
-- 3) 설정 저장 — 허용 키만
--    auto_send_enabled      true | false
--    auto_send_series       시리즈 id 콤마 목록(빈 값 = 전 시리즈). 존재하는 시리즈만
--    webhook_mode           shadow | live
--    smart_alert_talk_id    솔라피 톡톡 ID (문자열, 100자 이내)
--    smart_alert_template_id 승인된 NSA 템플릿 ID (문자열, 100자 이내)
--    sender_number          발신번호(숫자만으로 정리, 비우거나 8~15자리)
--    send_retry_max         1~10
--    phone_retention_days   1~365
--    code_unit_mode 는 확정값(one_per_unit)이라 여기서 바꿀 수 없다(읽기 전용).
-- ---------------------------------------------------------------------------
create or replace function public.ck_admin_set_auto_send(
  p_pin    text,
  p_key    text,
  p_value  text,
  p_client text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  k        text := lower(btrim(coalesce(p_key, '')));
  v        text := btrim(coalesce(p_value, ''));
  v_norm   text;
  v_item   text;
  v_num    int;
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;

  if k = '' then
    return jsonb_build_object('ok', false, 'reason', 'bad_key');
  end if;
  if k not in ('auto_send_enabled', 'auto_send_series', 'webhook_mode',
               'smart_alert_talk_id', 'smart_alert_template_id', 'sender_number',
               'send_retry_max', 'phone_retention_days') then
    return jsonb_build_object('ok', false, 'reason', 'bad_key', 'key', k);
  end if;

  if k = 'auto_send_enabled' then
    v_norm := case
      when lower(v) in ('true', '1', 'on', 'yes') then 'true'
      when lower(v) in ('false', '0', 'off', 'no', '') then 'false'
      else null end;
    if v_norm is null then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;

  elsif k = 'webhook_mode' then
    v_norm := lower(v);
    if v_norm not in ('shadow', 'live') then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;

  elsif k = 'auto_send_series' then
    v_norm := '';
    if v <> '' then
      for v_item in
        select distinct btrim(x)
          from unnest(string_to_array(v, ',')) x
         where btrim(x) <> ''
         order by 1
      loop
        if not exists (select 1 from ck_series where id = v_item) then
          return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k,
                                    'detail', 'unknown_series:' || left(v_item, 40));
        end if;
        v_norm := case when v_norm = '' then v_item else v_norm || ',' || v_item end;
      end loop;
    end if;

  elsif k in ('smart_alert_talk_id', 'smart_alert_template_id') then
    if length(v) > 100 or v ~ '[[:space:]]' then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;
    v_norm := v;

  elsif k = 'sender_number' then
    v_norm := regexp_replace(v, '[^0-9]', '', 'g');
    if v_norm <> '' and (length(v_norm) < 8 or length(v_norm) > 15) then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;

  elsif k = 'send_retry_max' then
    if v !~ '^[0-9]+$' then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;
    v_num := v::int;
    if v_num < 1 or v_num > 10 then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;
    v_norm := v_num::text;

  elsif k = 'phone_retention_days' then
    if v !~ '^[0-9]+$' then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;
    v_num := v::int;
    if v_num < 1 or v_num > 365 then
      return jsonb_build_object('ok', false, 'reason', 'bad_value', 'key', k);
    end if;
    v_norm := v_num::text;
  end if;

  insert into ck_settings (key, value) values (k, v_norm)
  on conflict (key) do update set value = excluded.value;

  return jsonb_build_object('ok', true, 'key', k, 'value', v_norm);
end;
$function$;

comment on function public.ck_admin_set_auto_send(text, text, text, text) is
  '관리자 자동발송 설정 저장 — 허용 키(자동발송·시리즈·웹훅모드·톡톡/템플릿 ID·발신번호·재시도·보관일)만 값 검증 후 ck_settings 에 저장. PIN 검증.';

-- ---------------------------------------------------------------------------
-- 4) 상품 → 시리즈 매핑 (조회 / 등록·수정 / 삭제)
--    p_action: list | upsert | delete
--    실제 채널상품번호 4개는 사장님이 관리자 화면에서 입력한다(비워 둠).
-- ---------------------------------------------------------------------------
create or replace function public.ck_admin_product_map(
  p_pin                text,
  p_action             text default 'list',
  p_channel_product_id text default null,
  p_option_id          text default null,
  p_series             text default null,
  p_draws              integer default 1,
  p_active             boolean default true,
  p_client             text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_action text := lower(btrim(coalesce(p_action, 'list')));
  v_ch     text := nullif(btrim(coalesce(p_channel_product_id, '')), '');
  v_opt    text := nullif(btrim(coalesce(p_option_id, '')), '');
  v_draws  int := coalesce(p_draws, 1);
  v_rows   jsonb;
  v_del    int := 0;
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;

  if v_action not in ('list', 'upsert', 'delete') then
    return jsonb_build_object('ok', false, 'reason', 'bad_action');
  end if;

  if v_action = 'upsert' then
    if v_ch is null then
      return jsonb_build_object('ok', false, 'reason', 'bad_channel_product_id');
    end if;
    if length(v_ch) > 64 then
      return jsonb_build_object('ok', false, 'reason', 'bad_channel_product_id');
    end if;
    if p_series is null or not exists (select 1 from ck_series where id = p_series) then
      return jsonb_build_object('ok', false, 'reason', 'bad_series');
    end if;
    if v_draws < 1 or v_draws > 30 then
      return jsonb_build_object('ok', false, 'reason', 'bad_draws');
    end if;

    insert into ck_product_map (channel_product_id, option_id, series_id, draws_per_unit, active)
    values (v_ch, v_opt, p_series, v_draws, coalesce(p_active, true))
    on conflict (channel_product_id, coalesce(option_id, '')) do update
       set series_id = excluded.series_id,
           draws_per_unit = excluded.draws_per_unit,
           active = excluded.active;

  elsif v_action = 'delete' then
    if v_ch is null then
      return jsonb_build_object('ok', false, 'reason', 'bad_channel_product_id');
    end if;
    delete from ck_product_map
     where channel_product_id = v_ch
       and coalesce(option_id, '') = coalesce(v_opt, '');
    get diagnostics v_del = row_count;
  end if;

  select coalesce(jsonb_agg(jsonb_build_object(
           'id', m.id,
           'channel_product_id', m.channel_product_id,
           'option_id', m.option_id,
           'series_id', m.series_id,
           'series_vol', s.vol,
           'series_short', s.short,
           'draws_per_unit', m.draws_per_unit,
           'active', m.active,
           'created_at', m.created_at,
           'updated_at', m.updated_at
         ) order by s.vol, m.id), '[]'::jsonb)
    into v_rows
    from ck_product_map m
    join ck_series s on s.id = m.series_id;

  return jsonb_build_object('ok', true, 'action', v_action, 'deleted', v_del, 'rows', v_rows);
end;
$function$;

comment on function public.ck_admin_product_map(text, text, text, text, text, integer, boolean, text) is
  '관리자 상품-시리즈 매핑 조회/등록·수정/삭제 — 채널상품번호(+옵션) → ck_series.id. PIN 검증.';

-- ---------------------------------------------------------------------------
-- 5) 같은 코드로 재발송 예약 (새 코드 발급 없음)
--    · 대기/진행 중인 수동 재발송(resend) 행이 있으면 그대로 already_queued
--    · 남아 있는 자동 발송 대기 행(send_code)은 '수동 재발송으로 대체' 처리(중복 발송 방지)
--    · 아웃박스 dedupe_key = 'resend:<order_ref>:<n>' → 워커가 자동발송 스위치와 무관하게 발송
--    · 워커 성공 시 ck_message_logs dedupe_key 'resend:<n>' 로 기록된다
-- ---------------------------------------------------------------------------
create or replace function public.ck_admin_queue_resend(
  p_pin              text,
  p_product_order_id text,
  p_client           text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_pid     text := btrim(coalesce(p_product_order_id, ''));
  o         ck_orders;
  v_codes   int := 0;
  v_revoked int := 0;
  v_exist   bigint;
  v_next    int;
  v_key     text;
  v_out     bigint;
begin
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  if v_pid = '' then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;

  select * into o from ck_orders where product_order_id = v_pid for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;

  if o.fulfillment_status = 'cancelled' then
    return jsonb_build_object('ok', false, 'reason', 'cancelled');
  end if;

  -- 사용된 코드가 있는 취소·부분 취소처럼 사람이 정산해야 하는 검토 대상은 재발송을 막는다
  if o.fulfillment_status = 'needs_review'
     and o.needs_review_reason in ('used_code_cancel', 'partial_claim') then
    return jsonb_build_object('ok', false, 'reason', 'needs_review',
                              'needs_review_reason', o.needs_review_reason);
  end if;

  select count(*)::int into v_codes from ck_order_codes where order_ref = o.id;
  if v_codes = 0 then
    return jsonb_build_object('ok', false, 'reason', 'no_codes');
  end if;

  select count(*)::int into v_revoked
    from ck_order_codes oc
    join ck_codes c on c.code = oc.code
   where oc.order_ref = o.id
     and (c.revoked or oc.revoked_at is not null);
  if v_revoked >= v_codes then
    return jsonb_build_object('ok', false, 'reason', 'revoked');
  end if;

  if o.buyer_phone_enc is null or o.phone_purged_at is not null then
    return jsonb_build_object('ok', false, 'reason', 'no_phone');
  end if;

  -- 이미 대기/진행 중인 수동 재발송이 있으면 새로 만들지 않는다
  select id into v_exist
    from ck_outbox
   where order_ref = o.id and kind = 'resend' and status in ('pending', 'sending')
   order by id desc
   limit 1;
  if v_exist is not null then
    return jsonb_build_object('ok', true, 'queued', false, 'already_queued', true,
                              'outbox_id', v_exist, 'reason', 'already_queued',
                              'order_ref', o.id, 'product_order_id', o.product_order_id);
  end if;

  -- 남아 있는 자동 발송 대기 행은 수동 재발송으로 대체(중복 발송 방지)
  update ck_outbox
     set status = 'done', locked_at = null, last_error = 'superseded_by_resend'
   where order_ref = o.id and kind = 'send_code' and status in ('pending', 'sending');

  select coalesce(max(case
           when dedupe_key ~ ('^resend:' || o.id || ':[0-9]+$')
           then split_part(dedupe_key, ':', 3)::int
         end), 0) + 1
    into v_next
    from ck_outbox
   where order_ref = o.id;

  v_key := 'resend:' || o.id || ':' || v_next;

  insert into ck_outbox (order_ref, kind, dedupe_key, status, next_retry_at)
  values (o.id, 'resend', v_key, 'pending', now())
  on conflict (dedupe_key) do nothing
  returning id into v_out;

  if v_out is null then
    select id into v_out from ck_outbox where dedupe_key = v_key;
  end if;

  return jsonb_build_object(
    'ok', true, 'queued', true, 'already_queued', false,
    'outbox_id', v_out, 'dedupe_key', v_key, 'resend_no', v_next,
    'order_ref', o.id, 'product_order_id', o.product_order_id
  );
end;
$function$;

comment on function public.ck_admin_queue_resend(text, text, text) is
  '관리자 재발송 예약 — 같은 코드로 아웃박스 resend 행 생성(새 코드 발급 없음). 자동발송 스위치와 무관하게 워커가 발송. PIN 검증.';

-- ---------------------------------------------------------------------------
-- 6) 실행 권한 — 기존 ck_admin_* 와 같이 anon/authenticated 허용(함수 안 PIN 검증)
-- ---------------------------------------------------------------------------
revoke all on function public.ck_admin_orders(text, text, text, text) from public;
revoke all on function public.ck_admin_order_settings(text, text) from public;
revoke all on function public.ck_admin_set_auto_send(text, text, text, text) from public;
revoke all on function public.ck_admin_product_map(text, text, text, text, text, integer, boolean, text) from public;
revoke all on function public.ck_admin_queue_resend(text, text, text) from public;

grant execute on function public.ck_admin_orders(text, text, text, text) to anon, authenticated;
grant execute on function public.ck_admin_order_settings(text, text) to anon, authenticated;
grant execute on function public.ck_admin_set_auto_send(text, text, text, text) to anon, authenticated;
grant execute on function public.ck_admin_product_map(text, text, text, text, text, integer, boolean, text) to anon, authenticated;
grant execute on function public.ck_admin_queue_resend(text, text, text) to anon, authenticated;

commit;

-- ============================================================================
-- 적용 후 확인(선택)
--   select p.proname, pg_get_function_identity_arguments(p.oid)
--     from pg_proc p join pg_namespace n on n.oid = p.pronamespace
--    where n.nspname = 'public' and p.proname like 'ck_admin_%' order by 1;
-- ============================================================================
