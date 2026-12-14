-- v30: 클로드 검수 핵심 6종 중 DB 2건
--  1) ck_code_results(p_code) — 이미 사용한 코드의 당첨 결과 다시 보기 (본인 코드 기준, 개인정보 미노출)
--  2) ck_admin_issue — 난수 코드 생성 random() → extensions.gen_random_bytes
--  · 그 외 함수·시그니처·재고·기존 코드는 그대로 둔다.

-- ---------------------------------------------------------------------------
-- 1) ck_code_results — 사용 완료/부분 사용 코드의 뽑기 내역 조회 (읽기 전용)
--    · 코드가 틀리면 ok:false (format / not_found / revoked)
--    · 구매자 이름·주문번호·배송정보 등 개인정보는 절대 반환하지 않는다.
--    · 시리즈가 닫혔어도(운영 종료) 이미 뽑은 결과는 볼 수 있다.
-- ---------------------------------------------------------------------------
create or replace function public.ck_code_results(p_code text)
returns jsonb
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  v_code text := upper(regexp_replace(coalesce(p_code,''), '[^A-Za-z0-9]', '', 'g'));
  c ck_codes;
  s ck_series;
  v_rows jsonb;
  v_count int;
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

  select * into s from ck_series where id = c.series_id;

  select count(*)::int into v_count from ck_draws d where d.code = c.code;

  select coalesce(jsonb_agg(r order by r.drawn_at, r.ticket_no nulls last), '[]'::jsonb)
    into v_rows
  from (
    select d.ticket_no,
           d.grade,
           d.prize_name,
           coalesce(nullif(d.prize_img, ''), nullif(p.img, '')) as img_url,
           (d.grade = 'last') as is_last,
           d.drawn_at
    from ck_draws d
    left join ck_prizes p
      on p.series_id = d.series_id and p.grade = d.grade
    where d.code = c.code
    order by d.drawn_at asc, d.ticket_no asc nulls last
  ) r;

  return jsonb_build_object(
    'ok', true,
    'code', c.code,
    'series_id', c.series_id,
    'series_vol', coalesce(s.vol, 0),
    'series_short', coalesce(s.short, ''),
    'tickets', c.tickets,
    'used', c.used,
    'left', greatest(c.tickets - c.used, 0),
    'drawn_count', v_count,
    'drawn', v_rows
  );
end;
$$;

revoke all on function public.ck_code_results(text) from public;
grant execute on function public.ck_code_results(text) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- 2) ck_admin_issue — 코드 난수원 교체
--    random() → extensions.gen_random_bytes (알파벳 32자 = 256 % 32 == 0, 모듈로 편향 없음)
--    POKO-XXXX-XXXX 형식과 혼동 문자(O·0·I·1) 제외 규칙은 그대로.
-- ---------------------------------------------------------------------------
create or replace function public.ck_admin_issue(
  p_pin text,
  p_series text,
  p_tickets integer,
  p_buyer text default null,
  p_order text default null,
  p_memo text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  alphabet constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  v_code text;
  i int;
  attempt int;
begin
  if not ck_check_pin(p_pin) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  if p_tickets not in (1,3,5,10) then raise exception 'bad_tickets'; end if;
  if not exists (select 1 from ck_series where id = p_series) then raise exception 'bad_series'; end if;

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
      insert into ck_codes (code, series_id, tickets, buyer_name, shop_order_no, memo)
      values (v_code, p_series, p_tickets, nullif(p_buyer,''), nullif(p_order,''), nullif(p_memo,''));
      return jsonb_build_object('ok', true, 'code', v_code, 'series_id', p_series, 'tickets', p_tickets);
    exception when unique_violation then
      -- 다시 생성
    end;
  end loop;
  raise exception 'code_generation_failed';
end;
$$;

revoke all on function public.ck_admin_issue(text, text, integer, text, text, text) from public;
grant execute on function public.ck_admin_issue(text, text, integer, text, text, text) to anon, authenticated;
