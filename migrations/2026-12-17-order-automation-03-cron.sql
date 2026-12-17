-- ============================================================================
-- 포코코드 주문 자동화 — 03. 발송 워커용 아웃박스 RPC + pg_cron 스케줄 (6단계)
--   2026-12-17 · 전제: 2026-12-17-order-automation-01-tables.sql / -02-issue.sql
--   되돌리기: 2026-12-17-order-automation-rollback-03-04.sql
--
--   [이 파일이 만드는 것]
--     ck_outbox_claim(p_limit, p_lock_seconds)     대기 행 잠금(claim) — FOR UPDATE SKIP LOCKED
--     ck_outbox_snapshot(p_outbox_id)              발송 1건에 필요한 주문·코드·시리즈·설정 문맥
--     ck_outbox_release(p_outbox_id, p_delay)      자동발송 꺼짐/설정 미비 → 잠금만 풀고 나중에 재확인
--     ck_outbox_success(p_outbox_id, ...)          성공: 아웃박스 done + ck_message_logs(sent) + 주문 sent
--     ck_outbox_fail(p_outbox_id, ...)             실패: attempts+1 · next_retry_at(1→5→15→60분) · 주문 send_failed
--     ck_outbox_abort(p_outbox_id, ...)            발송하지 않고 종료(취소·코드 없음·번호 없음 등)
--     ck_outbox_kick()                             pg_net 으로 send-outbox 워커를 호출(Vault 비밀값 사용)
--     cron.schedule('poko-send-outbox', '* * * * *', 'select public.ck_outbox_kick()')
--
--   [권한]
--     전부 service_role 전용(Edge Function = service_role 키). anon/authenticated 실행 금지.
--     ck_outbox_kick 은 cron(소유자 postgres)이 부르므로 따로 권한을 주지 않는다.
--
--   [기존 함수와의 관계]
--     01·02 에서 만든 테이블·함수 시그니처는 그대로 두고 호출만 한다
--     (ck_setting, ck_auto_send_on, ck_orders, ck_outbox, ck_message_logs, ck_codes).
--
--   [pg_cron / pg_net 사전 준비 — Supabase Dashboard → Database → Extensions 에서 켠다]
--     · 확장이 이미 켜져 있지 않으면 이 파일 아래 스케줄 블록은 notice 만 남기고 건너뛴다.
--     · Vault 에 두 비밀값을 넣는다(값은 저장소·문서·채팅에 적지 않는다):
--         select vault.create_secret('https://upkwqbooknasjqdjmjhb.supabase.co', 'poko_project_url',
--                                    'send-outbox cron 호출 대상 URL');
--         select vault.create_secret('<CRON_SECRET 과 같은 값>', 'poko_cron_secret',
--                                    'send-outbox 호출 비밀값 — Edge Function 시크릿 CRON_SECRET');
--     · 스케줄을 나중에 뺄 때:
--         select cron.unschedule(jobid) from cron.job where jobname = 'poko-send-outbox';
-- ============================================================================

begin;

-- ---------------------------------------------------------------------------
-- 1) 아웃박스 잠금(claim)
--    status='pending' 이고 next_retry_at 이 지난 행을 최대 p_limit 개 잠근다.
--    오래 잠긴 채 남은 행(워커가 죽은 경우, p_lock_seconds 초과)은 다시 잡는다.
--    attempts 는 "실제 발송 시도" 때만 늘린다(claim·release 는 늘리지 않는다).
-- ---------------------------------------------------------------------------
create or replace function public.ck_outbox_claim(
  p_limit        int default 10,
  p_lock_seconds int default 180
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_limit int := least(greatest(coalesce(p_limit, 10), 1), 50);
  v_lock  int := greatest(coalesce(p_lock_seconds, 180), 30);
  v_rows  jsonb;
begin
  with ready as (
    select o.id
      from ck_outbox o
     where o.status = 'pending'
       and o.next_retry_at <= now()
       and (o.locked_at is null or o.locked_at < now() - (v_lock || ' seconds')::interval)
     order by o.next_retry_at, o.id
     limit v_limit
     for update skip locked
  ),
  claimed as (
    update ck_outbox o
       set status = 'sending',
           locked_at = now()
      from ready r
     where o.id = r.id
    returning o.id, o.order_ref, o.kind, o.dedupe_key, o.attempts, o.locked_at
  )
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', c.id,
           'order_ref', c.order_ref,
           'kind', c.kind,
           'dedupe_key', c.dedupe_key,
           'attempts', c.attempts,
           'locked_at', c.locked_at
         ) order by c.id), '[]'::jsonb)
    into v_rows
  from claimed c;

  return jsonb_build_object('ok', true, 'rows', v_rows, 'count', jsonb_array_length(v_rows));
end;
$function$;

comment on function public.ck_outbox_claim(int, int) is
  '아웃박스 대기 행 잠금(claim) — FOR UPDATE SKIP LOCKED. status=sending·locked_at=now(), attempts 는 성공/실패 기록 때 증가. service_role 전용.';

-- ---------------------------------------------------------------------------
-- 2) 발송 1건 문맥(snapshot)
--    워커가 주문·코드·시리즈·설정을 한 번에 읽는다.
--    buyer_phone_enc 는 bytea → jsonb 에서 "\x..." 문자열로 실린다(phone.ts fromPgBytea).
-- ---------------------------------------------------------------------------
create or replace function public.ck_outbox_snapshot(p_outbox_id bigint)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  x          ck_outbox;
  o          ck_orders;
  v_codes    jsonb;
  v_series   jsonb;
  v_auto     boolean;
  v_talk     text := ck_setting('smart_alert_talk_id');
  v_tmpl     text := ck_setting('smart_alert_template_id');
  v_sender   text := ck_setting('sender_number');
  v_mode     text := ck_setting('webhook_mode');
  v_retry_raw text := ck_setting('send_retry_max');
  v_retry    int := 5;
begin
  select * into x from ck_outbox where id = p_outbox_id;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_outbox');
  end if;

  select * into o from ck_orders where id = x.order_ref;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_order', 'outbox_id', x.id);
  end if;

  select coalesce(jsonb_agg(jsonb_build_object(
           'code', oc.code,
           'draw_count', oc.draw_count,
           'seq', oc.seq,
           'expires_at', c.expires_at,
           'revoked', c.revoked,
           'used', c.used,
           'tickets', c.tickets,
           'revoked_at', oc.revoked_at
         ) order by oc.seq), '[]'::jsonb)
    into v_codes
    from ck_order_codes oc
    join ck_codes c on c.code = oc.code
   where oc.order_ref = o.id;

  select jsonb_build_object('id', s.id, 'vol', s.vol, 'name', s.name, 'short', s.short)
    into v_series
    from ck_series s
   where s.id = o.series_id;

  v_auto := ck_auto_send_on(o.series_id);

  begin
    if v_retry_raw is not null then
      v_retry := greatest(1, least(10, v_retry_raw::int));
    end if;
  exception when others then
    v_retry := 5;
  end;

  return jsonb_build_object(
    'ok', true,
    'outbox', jsonb_build_object(
      'id', x.id, 'order_ref', x.order_ref, 'kind', x.kind, 'dedupe_key', x.dedupe_key,
      'status', x.status, 'attempts', x.attempts,
      'next_retry_at', x.next_retry_at, 'locked_at', x.locked_at),
    'order', jsonb_build_object(
      'id', o.id, 'product_order_id', o.product_order_id, 'order_id', o.order_id,
      'series_id', o.series_id, 'quantity', o.quantity,
      'order_status', o.order_status, 'claim_status', o.claim_status, 'claim_type', o.claim_type,
      'fulfillment_status', o.fulfillment_status, 'needs_review_reason', o.needs_review_reason,
      'buyer_phone_enc', o.buyer_phone_enc, 'buyer_phone_last4', o.buyer_phone_last4,
      'phone_purged_at', o.phone_purged_at, 'issued_at', o.issued_at, 'sent_at', o.sent_at),
    'codes', v_codes,
    'series', v_series,
    'settings', jsonb_build_object(
      'talk_id', v_talk, 'template_id', v_tmpl, 'sender_number', v_sender,
      'send_retry_max', v_retry, 'auto_send_on', v_auto, 'webhook_mode', v_mode)
  );
end;
$function$;

comment on function public.ck_outbox_snapshot(bigint) is
  '발송 1건에 필요한 문맥(아웃박스·주문·코드·시리즈·설정). buyer_phone_enc 는 "\x..." 문자열로 실린다. service_role 전용.';

-- ---------------------------------------------------------------------------
-- 3) 잠금 해제(재확인 대기) — 자동발송 꺼짐 · 템플릿 미설정
--    시도 횟수를 늘리지 않고 pending 으로 되돌린다. next_retry_at 뒤에 다시 잡힌다.
-- ---------------------------------------------------------------------------
create or replace function public.ck_outbox_release(
  p_outbox_id     bigint,
  p_delay_seconds int default 600
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_delay int := greatest(coalesce(p_delay_seconds, 600), 0);
  x       ck_outbox;
begin
  update ck_outbox
     set status = 'pending',
         locked_at = null,
         next_retry_at = now() + (v_delay || ' seconds')::interval
   where id = p_outbox_id
     and status = 'sending'
  returning * into x;

  if x.id is null then
    return jsonb_build_object('ok', false, 'reason', 'not_sending', 'outbox_id', p_outbox_id);
  end if;

  return jsonb_build_object('ok', true, 'outbox_id', x.id, 'status', x.status,
                            'next_retry_at', x.next_retry_at, 'attempts', x.attempts);
end;
$function$;

comment on function public.ck_outbox_release(bigint, int) is
  '아웃박스 잠금 해제 — 자동발송 꺼짐·템플릿 미설정 시 시도 횟수 없이 pending 으로 되돌린다. service_role 전용.';

-- ---------------------------------------------------------------------------
-- 4) 성공 기록 — 아웃박스 done + ck_message_logs(sent) + 주문 sent
--    ck_message_logs.dedupe_key:
--      send_code → 'auto' (자동 1회) · resend → 'resend:<n>' (수동 재발송 N회)
--    (order_ref, dedupe_key) 유니크라 같은 행을 재시도 성공으로 다시 써도 1행만 남는다.
-- ---------------------------------------------------------------------------
create or replace function public.ck_outbox_success(
  p_outbox_id          bigint,
  p_provider_message_id text default null,
  p_template_id        text default null
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  x          ck_outbox;
  o          ck_orders;
  v_log_key  text;
  v_attempts int;
  v_final    text;
begin
  select * into x from ck_outbox where id = p_outbox_id for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_outbox');
  end if;

  select * into o from ck_orders where id = x.order_ref for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_order');
  end if;

  v_log_key := case
    when x.kind = 'send_code' then 'auto'
    else regexp_replace(x.dedupe_key, '^resend:' || x.order_ref::text || ':', 'resend:')
  end;
  v_attempts := x.attempts + 1;

  insert into ck_message_logs (order_ref, channel, provider, provider_message_id, template_id,
                               status, attempt_count, dedupe_key, error_code, error_message)
  values (o.id, 'smart_alert', 'solapi',
          nullif(btrim(coalesce(p_provider_message_id, '')), ''),
          nullif(btrim(coalesce(p_template_id, '')), ''),
          'sent', v_attempts, v_log_key, null, null)
  on conflict (order_ref, dedupe_key) do update
     set channel = excluded.channel,
         provider = excluded.provider,
         provider_message_id = coalesce(excluded.provider_message_id, ck_message_logs.provider_message_id),
         template_id = coalesce(excluded.template_id, ck_message_logs.template_id),
         status = 'sent',
         attempt_count = excluded.attempt_count,
         error_code = null,
         error_message = null;

  update ck_outbox
     set status = 'done', locked_at = null, attempts = v_attempts, last_error = null
   where id = x.id;

  update ck_orders
     set fulfillment_status = 'sent', sent_at = now(), last_error = null
   where id = o.id
     and fulfillment_status in ('send_pending', 'send_failed', 'issued', 'sent');

  select fulfillment_status into v_final from ck_orders where id = o.id;

  return jsonb_build_object('ok', true, 'outbox_id', x.id, 'order_ref', o.id,
                            'log_key', v_log_key, 'attempts', v_attempts,
                            'fulfillment_status', v_final);
end;
$function$;

comment on function public.ck_outbox_success(bigint, text, text) is
  '발송 성공 기록 — 아웃박스 done, ck_message_logs(sent) upsert, 주문 sent. 취소 등 다른 상태는 덮어쓰지 않는다. service_role 전용.';

-- ---------------------------------------------------------------------------
-- 5) 실패 기록
--    · attempts = 기존 + 1, ck_message_logs(failed) upsert
--    · 재시도 간격(다음 시도까지): 1회 실패 +1분 · 2회 +5분 · 3회 +15분 · 4회 이상 +60분
--    · attempts >= send_retry_max(기본 5) 또는 p_no_retry → 아웃박스 failed
--    · 주문 상태는 send_pending/issued/send_failed/sent 일 때만 send_failed 로 바꾼다
--      (cancelled·needs_review 를 덮어쓰지 않는다)
--    · p_error_code / p_error_message 는 마스킹된 요약만(전화번호 원문 금지)
-- ---------------------------------------------------------------------------
create or replace function public.ck_outbox_fail(
  p_outbox_id    bigint,
  p_error_code   text default null,
  p_error_message text default null,
  p_no_retry     boolean default false
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  x          ck_outbox;
  o          ck_orders;
  v_retry_raw text := ck_setting('send_retry_max');
  v_retry_max int := 5;
  v_attempts int;
  v_status   text;
  v_delay    int := 0;
  v_log_key  text;
  v_code     text;
  v_err      text;
  v_next     timestamptz;
begin
  select * into x from ck_outbox where id = p_outbox_id for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_outbox');
  end if;

  select * into o from ck_orders where id = x.order_ref for update;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_order');
  end if;

  begin
    if v_retry_raw is not null then
      v_retry_max := greatest(1, least(10, v_retry_raw::int));
    end if;
  exception when others then
    v_retry_max := 5;
  end;

  v_attempts := x.attempts + 1;
  v_code := left(coalesce(nullif(btrim(coalesce(p_error_code, '')), ''), 'send_failed'), 100);
  v_err  := left(coalesce(nullif(btrim(coalesce(p_error_message, '')), ''), '발송 실패'), 500);

  if coalesce(p_no_retry, false) or v_attempts >= v_retry_max then
    v_status := 'failed';
  else
    v_status := 'pending';
    v_delay := case when v_attempts <= 1 then 60
                    when v_attempts = 2 then 300
                    when v_attempts = 3 then 900
                    else 3600 end;
  end if;

  v_log_key := case
    when x.kind = 'send_code' then 'auto'
    else regexp_replace(x.dedupe_key, '^resend:' || x.order_ref::text || ':', 'resend:')
  end;

  insert into ck_message_logs (order_ref, channel, provider, template_id,
                               status, attempt_count, dedupe_key, error_code, error_message)
  values (o.id, 'smart_alert', 'solapi', nullif(ck_setting('smart_alert_template_id'), ''),
          'failed', v_attempts, v_log_key, v_code, v_err)
  on conflict (order_ref, dedupe_key) do update
     set channel = excluded.channel,
         provider = excluded.provider,
         status = 'failed',
         attempt_count = excluded.attempt_count,
         error_code = excluded.error_code,
         error_message = excluded.error_message;

  v_next := case when v_status = 'pending'
                 then now() + (v_delay || ' seconds')::interval
                 else x.next_retry_at end;

  update ck_outbox
     set status = v_status,
         locked_at = null,
         attempts = v_attempts,
         next_retry_at = v_next,
         last_error = left(v_code || ': ' || v_err, 500)
   where id = x.id;

  update ck_orders
     set fulfillment_status = 'send_failed',
         last_error = left(v_code || ': ' || v_err, 1000)
   where id = o.id
     and fulfillment_status in ('send_pending', 'send_failed', 'issued', 'sent');

  return jsonb_build_object(
    'ok', true, 'outbox_id', x.id, 'order_ref', o.id, 'log_key', v_log_key,
    'status', v_status, 'attempts', v_attempts, 'retry_max', v_retry_max,
    'next_retry_at', case when v_status = 'pending' then v_next else null end,
    'error_code', v_code);
end;
$function$;

comment on function public.ck_outbox_fail(bigint, text, text, boolean) is
  '발송 실패 기록 — attempts+1, 백오프(1→5→15→60분), 한도 초과·p_no_retry 면 failed. 주문은 send_failed 로(취소·검토 상태는 유지). service_role 전용.';

-- ---------------------------------------------------------------------------
-- 6) 발송하지 않고 종료(abort)
--    취소된 주문·무효화된 코드(아웃박스 done) / 수신번호 없음·복호화 실패(needs_review)
-- ---------------------------------------------------------------------------
create or replace function public.ck_outbox_abort(
  p_outbox_id      bigint,
  p_reason         text,
  p_order_review   boolean default false,
  p_outbox_status  text default 'failed'
) returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  x       ck_outbox;
  v_reason text := left(coalesce(nullif(btrim(coalesce(p_reason, '')), ''), 'aborted'), 100);
  v_status text := case when p_outbox_status = 'done' then 'done' else 'failed' end;
begin
  update ck_outbox
     set status = v_status, locked_at = null, last_error = v_reason
   where id = p_outbox_id
  returning * into x;

  if x.id is null then
    return jsonb_build_object('ok', false, 'reason', 'no_outbox');
  end if;

  if coalesce(p_order_review, false) then
    update ck_orders
       set fulfillment_status = 'needs_review',
           needs_review_reason = v_reason,
           last_error = v_reason
     where id = x.order_ref
       and fulfillment_status not in ('cancelled');
  end if;

  return jsonb_build_object('ok', true, 'outbox_id', x.id, 'order_ref', x.order_ref,
                            'status', v_status, 'reason', v_reason);
end;
$function$;

comment on function public.ck_outbox_abort(bigint, text, boolean, text) is
  '발송하지 않고 아웃박스 종료 — 취소된 주문·무효화 코드(done) · 수신번호 없음/복호화 실패(needs_review). service_role 전용.';

-- ---------------------------------------------------------------------------
-- 7) pg_cron → pg_net 으로 send-outbox 워커 호출
--    Vault 비밀값 2개를 읽는다(값은 SQL Editor 에서만 입력):
--      poko_project_url : 프로젝트 URL (예: https://upkwqbooknasjqdjmjhb.supabase.co)
--      poko_cron_secret : Edge Function 시크릿 CRON_SECRET 과 같은 값
--    확장(pg_cron·pg_net·vault)이나 비밀값이 없으면 예외 대신 ok:false 로 돌아온다.
-- ---------------------------------------------------------------------------
create or replace function public.ck_outbox_kick()
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_url    text;
  v_secret text;
begin
  select decrypted_secret into v_url
    from vault.decrypted_secrets
   where name = 'poko_project_url'
   limit 1;
  select decrypted_secret into v_secret
    from vault.decrypted_secrets
   where name = 'poko_cron_secret'
   limit 1;

  if nullif(btrim(coalesce(v_url, '')), '') is null
     or nullif(btrim(coalesce(v_secret, '')), '') is null then
    return jsonb_build_object('ok', false, 'reason', 'vault_not_configured');
  end if;

  perform net.http_post(
    url := rtrim(v_url, '/') || '/functions/v1/send-outbox',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-cron-secret', v_secret
    ),
    body := '{}'::jsonb,
    timeout_milliseconds := 5000
  );

  return jsonb_build_object('ok', true);
exception when others then
  -- net 스키마/확장이 없거나 Vault 조회가 실패한 경우 — 크론이 같은 오류를 반복하지 않게 메시지로 남긴다
  return jsonb_build_object('ok', false, 'reason', 'kick_failed', 'detail', left(sqlerrm, 200));
end;
$function$;

comment on function public.ck_outbox_kick() is
  'pg_cron 이 1분마다 부르는 함수 — Vault(poko_project_url·poko_cron_secret)로 send-outbox 워커를 net.http_post 로 호출한다.';

-- ---------------------------------------------------------------------------
-- 8) 권한 — 전부 service_role 전용 (anon/authenticated 실행 금지)
-- ---------------------------------------------------------------------------
revoke all on function public.ck_outbox_claim(int, int)
  from public, anon, authenticated;
revoke all on function public.ck_outbox_snapshot(bigint)
  from public, anon, authenticated;
revoke all on function public.ck_outbox_release(bigint, int)
  from public, anon, authenticated;
revoke all on function public.ck_outbox_success(bigint, text, text)
  from public, anon, authenticated;
revoke all on function public.ck_outbox_fail(bigint, text, text, boolean)
  from public, anon, authenticated;
revoke all on function public.ck_outbox_abort(bigint, text, boolean, text)
  from public, anon, authenticated;
revoke all on function public.ck_outbox_kick()
  from public, anon, authenticated;

grant execute on function public.ck_outbox_claim(int, int) to service_role;
grant execute on function public.ck_outbox_snapshot(bigint) to service_role;
grant execute on function public.ck_outbox_release(bigint, int) to service_role;
grant execute on function public.ck_outbox_success(bigint, text, text) to service_role;
grant execute on function public.ck_outbox_fail(bigint, text, text, boolean) to service_role;
grant execute on function public.ck_outbox_abort(bigint, text, boolean, text) to service_role;
grant execute on function public.ck_outbox_kick() to service_role;

commit;

-- ============================================================================
-- 9) pg_cron 스케줄 — 1분마다 ck_outbox_kick()
--    pg_cron / pg_net 확장이 없으면 notice 만 남기고 건너뛴다(트랜잭션 오류 아님).
--    나중에 확장을 켠 뒤에는 아래 블록만 다시 실행하면 된다.
--    Supabase Dashboard → Database → Extensions 에서 pg_cron, pg_net 을 켠다.
--    (또는 SQL Editor: create extension if not exists pg_cron; create extension if not exists pg_net;)
-- ============================================================================
do $cron$
declare
  v_job record;
begin
  if not exists (select 1 from pg_extension where extname = 'pg_cron')
     or not exists (select 1 from pg_extension where extname = 'pg_net') then
    raise notice 'pg_cron / pg_net 확장이 없어 poko-send-outbox 스케줄은 등록하지 않았습니다. 확장을 켠 뒤 이 블록(또는 select cron.schedule(...))만 다시 실행하세요.';
    return;
  end if;

  for v_job in select jobid from cron.job where jobname = 'poko-send-outbox' loop
    perform cron.unschedule(v_job.jobid);
  end loop;

  perform cron.schedule('poko-send-outbox', '* * * * *', 'select public.ck_outbox_kick()');
  raise notice 'poko-send-outbox 스케줄 등록 완료 — 1분마다 send-outbox 워커 호출';
end
$cron$;
