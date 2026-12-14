-- ============================================================================
-- 포코코드 v1.0.1 — 관리자 PIN 실패 제한을 '접속 IP' 기준으로 · 만료 2분 보호 중 새로고침 복원
--   2026-12-14 · 대상 DB: upkwqbooknasjqdjmjhb (public.ck_*)
--
--   [이 파일이 고치는 것]
--   1) ck_check_pin — 실패 버킷 키를 '접속 IP'로 고정한다.
--      · 이전(v32): 화면이 보낸 p_client(브라우저 세션 id)가 먼저 → 값을 바꿔 보내면
--        실패 횟수를 매번 새 버킷에 쌓아 8회 제한을 피할 수 있었다.
--      · 지금: PostgREST 요청 헤더의 클라이언트 IP를 먼저 쓴다.
--          ① cf-connecting-ip      — Cloudflare 엣지가 넣는 값(클라이언트가 보내면 403으로 거부됨)
--          ② x-forwarded-for 의 마지막 값 — 엣지·프록시가 덧붙인 실제 접속 IP
--             (앞쪽 값은 클라이언트가 임의로 넣을 수 있어 쓰지 않는다)
--          ③ 헤더가 전혀 없는 내부/테스트 환경에서만 p_client
--          ④ 그것도 없으면 'shared'
--      · 성공 시에는 그 IP 버킷의 실패 기록만 지운다. 실패 8회/10분 판정은 그대로다.
--   2) ck_redeem — 만료 2분 보호(grace) 중 새로고침 복원.
--      · 코드가 만료(expires_at <= now())됐더라도 그 코드·그 세션이 지금 ck_queue 1순위이고
--        보호 시각(grace_until)이 남아 있으면, 'expired' 대신 정상 진행 응답을 돌려준다.
--          ok: true · status: 'ok' · protected: true · grace_until · 남은 횟수 · 시리즈 · 대기열 상태
--      · 보호 시각이 지난 뒤에는 이전과 같이 expired 를 돌려준다.
--      · 보호 시간은 여기서 연장하지 않는다(ck_draw 와 같은 규칙: 만료 후 뽑기로 grace 를 늘리지 않음).
--
--   [적용 후 롤백]
--      함수 두 개를 재정의할 뿐이라 데이터 변경이 없다. 되돌리려면 v32 파일을 다시 적용한다
--      (ck_check_pin · ck_redeem 이 v32 판으로 돌아간다).
-- ============================================================================

-- ------------------------------------- 1) 관리자 PIN — 접속 IP 기준 실패 제한
create or replace function public.ck_check_pin(p_pin text, p_client text default null)
returns boolean
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  h        text;
  fails    int;
  headers  json;
  v_ip     text;
  v_xff    text;
  v_client text;
begin
  -- 실패 버킷 키: 접속 IP → (헤더가 없을 때만) 화면이 보낸 세션 id → 'shared'
  begin
    headers := nullif(current_setting('request.headers', true), '')::json;
  exception when others then
    headers := null;
  end;

  -- ① Cloudflare 엣지가 넣는 실제 접속 IP (클라이언트가 이 헤더를 보내면 엣지가 403으로 막는다)
  v_ip := nullif(btrim(coalesce(headers ->> 'cf-connecting-ip', '')), '');

  -- ② x-forwarded-for 의 마지막 값 = 엣지·프록시가 덧붙인 실제 접속 IP.
  --    앞쪽 값은 클라이언트가 임의로 넣을 수 있으므로 버킷 키로 쓰지 않는다.
  if v_ip is null then
    v_xff := coalesce(headers ->> 'x-forwarded-for', '');
    if btrim(v_xff) <> '' then
      v_ip := nullif(btrim(split_part(v_xff, ',', array_length(string_to_array(v_xff, ','), 1))), '');
    end if;
  end if;

  -- IPv4:port · [IPv6]:port 형태를 주소만 남긴다
  if v_ip is not null then
    if v_ip ~ '^\[.*\](:[0-9]+)?$' then
      v_ip := regexp_replace(v_ip, '^\[(.*)\](:[0-9]+)?$', '\1');
    elsif v_ip ~ '^[0-9]{1,3}(\.[0-9]{1,3}){3}:[0-9]+$' then
      v_ip := split_part(v_ip, ':', 1);
    end if;
  end if;

  -- ③ 헤더가 전혀 없는 내부/테스트 환경에서만 화면이 보낸 값을 쓴다
  v_client := coalesce(nullif(v_ip, ''),
                       nullif(btrim(coalesce(p_client, '')), ''),
                       'shared');
  v_client := left(v_client, 120);

  delete from ck_admin_fails where at < now() - interval '1 day';

  -- 실패 횟수는 이 IP 버킷에서만 센다 (같은 IP에서 p_client 를 바꿔도 같은 버킷)
  select count(*) into fails
    from ck_admin_fails
   where at > now() - interval '10 minutes'
     and coalesce(client, 'shared') = v_client;
  if fails >= 8 then
    raise exception 'too_many_attempts';
  end if;

  select pin_hash into h from ck_admin_pin where id = 1;
  if h is null then
    raise exception 'pin_not_set';
  end if;
  if coalesce(p_pin, '') <> '' and extensions.crypt(p_pin, h) = h then
    -- 성공하면 이 IP 버킷의 실패 기록만 지운다
    delete from ck_admin_fails where coalesce(client, 'shared') = v_client;
    return true;
  end if;
  insert into ck_admin_fails (client) values (v_client);
  return false;
end;
$function$;

comment on function public.ck_check_pin(text, text) is
  '관리자 PIN 확인. 실패 8회/10분 제한 버킷은 접속 IP(cf-connecting-ip → x-forwarded-for 마지막 값) 기준이고, 헤더가 없는 내부/테스트에서만 p_client 를 쓴다.';

revoke execute on function public.ck_check_pin(text, text) from anon, authenticated;

-- ------------------------------- 2) 사용기한 만료 + 2분 보호 중 새로고침 복원 (redeem)
create or replace function public.ck_redeem(p_code text, p_session text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, extensions
as $function$
declare
  v_code text := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  c ck_codes;
  s ck_series;
  v_left int;
  v_stock int;
  v_sid text := nullif(btrim(coalesce(p_session,'')), '');
  v_q jsonb;
  v_qres jsonb;
  v_qreason text;
  v_grace timestamptz;
begin
  if length(v_code) <> 12 or left(v_code,4) not in ('CHII','POKO') then
    return jsonb_build_object('ok', false, 'reason', 'format');
  end if;
  v_code := left(v_code,4) || '-' || substr(v_code,5,4) || '-' || substr(v_code,9,4);

  select * into c from ck_codes where code = v_code;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'not_found');
  end if;
  if c.revoked then
    return jsonb_build_object('ok', false, 'reason', 'revoked');
  end if;

  -- 사용기한 만료
  --   예외: 만료 전에 1순위가 되어 고정된 보호 시간(grace_until)이 아직 남은 '그 코드 · 그 세션'은
  --         만료 화면 대신 정상 진행 응답으로 복원한다 (새로고침·탭 다시 열기에서 남은 뽑기를 이어 간다)
  if c.expires_at is not null and c.expires_at <= now() then
    if v_sid is not null then
      select q.grace_until into v_grace
      from ck_queue q
      where q.series_id = c.series_id
        and q.session_id = v_sid
        and q.code = c.code
        and q.status = 'head'
        and q.joined_at < c.expires_at
        and coalesce(q.grace_until, q.head_at + interval '2 minutes') > clock_timestamp()
      order by q.grace_until desc
      limit 1;
    end if;

    if v_grace is not null then
      v_left := greatest(c.tickets - c.used, 0);
      select coalesce(sum(p.remaining), 0)::int into v_stock
      from ck_prizes p where p.series_id = c.series_id and p.grade <> 'last';
      v_q := ck_queue_state(c.series_id, case when length(v_sid) <= 64 then v_sid end);
      return jsonb_build_object(
        'ok', true,
        'status', 'ok',
        'protected', true,
        'grace_until', v_grace,
        'code', c.code,
        'series_id', c.series_id,
        'series_vol', coalesce((select vol from ck_series where id = c.series_id), 0),
        'series_short', coalesce((select short from ck_series where id = c.series_id), ''),
        'tickets', c.tickets,
        'used', c.used,
        'left', v_left,
        'expires_at', c.expires_at,
        'series_remaining', v_stock,
        'queue', v_q,
        'queue_reason', null,
        'queue_active', coalesce((v_q ->> 'active')::boolean, false),
        'expired_code', true
      );
    end if;

    return jsonb_build_object(
      'ok', false,
      'reason', 'expired',
      'code', c.code,
      'series_id', c.series_id,
      'series_vol', coalesce((select vol from ck_series where id = c.series_id), 0),
      'series_short', coalesce((select short from ck_series where id = c.series_id), ''),
      'tickets', c.tickets,
      'used', c.used,
      'left', greatest(c.tickets - c.used, 0),
      'expires_at', c.expires_at,
      'protected', false
    );
  end if;

  select * into s from ck_series where id = c.series_id and is_open;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;

  v_left := greatest(c.tickets - c.used, 0);
  select coalesce(sum(p.remaining), 0)::int into v_stock
  from ck_prizes p where p.series_id = s.id and p.grade <> 'last';

  if v_stock between 1 and 10 and v_left > 0 and v_sid is not null then
    v_qres := ck_queue_join(s.id, v_sid, c.code);
    if coalesce((v_qres ->> 'ok')::boolean, false) then
      v_q := v_qres -> 'queue';
    else
      v_qreason := v_qres ->> 'reason';
    end if;
  end if;

  return jsonb_build_object(
    'ok', true,
    'status', 'ok',
    'protected', false,
    'code', c.code,
    'series_id', c.series_id,
    'series_vol', s.vol,
    'series_short', s.short,
    'tickets', c.tickets,
    'used', c.used,
    'left', v_left,
    'expires_at', c.expires_at,
    'series_remaining', v_stock,
    'queue', v_q,
    'queue_reason', v_qreason,
    'queue_active', coalesce((v_q ->> 'active')::boolean, false)
  );
end;
$function$;

comment on function public.ck_redeem(text, text) is
  '코드 확인. 사용기한이 지났어도 그 코드·그 세션이 대기열 1순위이고 보호 시간(grace_until)이 남아 있으면 protected=true 로 정상 진행 응답을 돌려준다(보호 시간은 연장하지 않는다).';

analyze public.ck_queue;
