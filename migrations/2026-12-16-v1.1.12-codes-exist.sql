-- 2026-12-16 · v1.1.12 — 이 기기에 남은 기록 정리용 코드 존재 확인 RPC
-- 손님 폰(localStorage)에 남은 「내 뽑기」·사용코드 기록 중 서버 ck_codes 에 없는 것을
-- 화면이 지울 수 있도록, 코드 목록을 한 번에 확인해 **실재하는 코드만** 돌려준다.
--   · 돌려주는 값은 requester 가 보낸 코드 중 DB 에 있는 것뿐 — 새 정보가 나가지 않는다.
--   · 한 번에 200개까지만 본다(그 밖의 코드는 '확인 안 됨'으로 남겨 지우지 않는다).

begin;

create or replace function public.ck_codes_exist(p_codes text[])
returns jsonb
language sql
stable
security definer
set search_path to 'public', 'extensions'
as $function$
  with c as (
    select distinct upper(regexp_replace(coalesce(x, ''), '[^A-Za-z0-9]', '', 'g')) as raw
    from unnest(coalesce(p_codes, '{}'::text[])) as x
    limit 200
  ), n as (
    select left(raw, 4) || '-' || substr(raw, 5, 4) || '-' || substr(raw, 9, 4) as code
    from c
    where length(raw) = 12 and left(raw, 4) in ('CHII', 'POKO')
  )
  select jsonb_build_object(
    'ok', true,
    'checked', (select count(*)::int from n),
    'found', coalesce((
      select jsonb_agg(k.code order by k.code)
      from public.ck_codes k
      join n on n.code = k.code
    ), '[]'::jsonb)
  );
$function$;

grant execute on function public.ck_codes_exist(text[]) to anon, authenticated;

commit;
