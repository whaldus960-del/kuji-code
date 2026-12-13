-- 2026-12-13 대기열 참여 보안 강화
-- 문제(ChatGPT 교차검수): ck_queue_join 이 코드 없이 anon 호출만으로 대기열 칸을 차지할 수 있어,
--   마지막 10장 구간을 여러 세션으로 점유·방해할 수 있었다.
-- 수정: 그 시리즈의 '유효한 미사용 교환코드'(미취소·남은 횟수 > 0)를 함께 넘겨야만 줄을 설 수 있다.
--   ck_redeem 내부 자동 호출·프론트 '대기열 참여'/'만료 후 재참여' 모두 코드를 넘기므로 흐름은 그대로.
--   실패 시 reason = 'no_code'

create or replace function ck_queue_join(p_series text, p_session text, p_code text default null)
returns jsonb
language plpgsql security definer set search_path = public
as $$
declare
  v_sid text := nullif(btrim(coalesce(p_session, '')), '');
  v_raw text := upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'));
  v_code text;
begin
  if v_sid is null or length(v_sid) > 64 then
    return jsonb_build_object('ok', false, 'reason', 'no_session');
  end if;
  if not exists (select 1 from ck_series where id = p_series and is_open) then
    return jsonb_build_object('ok', false, 'reason', 'closed');
  end if;

  -- 코드 형식(CHII-XXXX-XXXX)으로 정규화
  if length(v_raw) = 12 and left(v_raw, 4) = 'CHII' then
    v_code := left(v_raw, 4) || '-' || substr(v_raw, 5, 4) || '-' || substr(v_raw, 9, 4);
  end if;

  -- 유효한 미사용 코드가 없으면 대기열에 넣지 않는다 (코드 없는 anon 호출로 자리 점유 방지)
  if v_code is null or not exists (
    select 1 from ck_codes c
     where c.code = v_code
       and c.series_id = p_series
       and not c.revoked
       and (c.tickets - c.used) > 0
  ) then
    return jsonb_build_object('ok', false, 'reason', 'no_code');
  end if;

  -- 같은 세션이 이미 줄을 서 있으면 그대로 (중복 등록 없음)
  insert into ck_queue (series_id, session_id, code)
  values (p_series, v_sid, v_code)
  on conflict (series_id, session_id) where status in ('waiting','head') do nothing;

  return jsonb_build_object('ok', true, 'queue', ck_queue_state(p_series, v_sid));
end;
$$;

revoke all on function ck_queue_join(text,text,text) from public;
grant execute on function ck_queue_join(text,text,text) to anon, authenticated;
