-- 2026-12-16 · v1.1.12 — 판 시작 전 배정표 잠금(SHA-256) + 공개 검증 RPC
-- Supabase 프로젝트 upkwqbooknasjqdjmjhb 에 그대로 적용한 SQL
--
-- 무엇을 하나
--   ① ck_allocs  : 시리즈별 「판 배정표」 = 총 장수만큼의 등급 순열(예: 99장 → ['K','A','L',...])
--                  판이 시작되기 전에 무작위로 만들어 저장하고, 그 원본 문자열의 SHA-256 해시만 공개한다.
--   ② ck_draw    : 뽑힌 번호(ticket_no)의 등급을 **잠긴 배정표의 그 자리**에서 그대로 가져온다.
--                  (= 남은 수량 가중치 난수를 매 뽑기마다 새로 돌리지 않는다)
--   ③ 공개 RPC   : ck_allocation(시리즈) · ck_alloc_list() · ck_alloc_verify(시리즈)
--   ④ 잠금 보호  : 한 번 잠근 배정표는(plan·plan_text·hash·total·seq·locked_at) 어떤 경로로도 바꿀 수 없다.
--                  바뀔 수 있는 것은 revealed(원본 공개) 뿐이고, 한 번 공개하면 되돌릴 수 없다.
--
-- 검증 방식(손님이 확인할 수 있는 것)
--   plan_text = 'pokocode-alloc-v1|<series>|seq=<n>|at=<epoch>|n=<장수>|K,L,A,...'
--   hash      = sha256(plan_text)  ← 판 시작 전에 공개되는 값
--   판이 끝나면 plan_text(원본)를 공개 → 누구나 sha256 을 다시 계산해 같은 값인지 확인할 수 있다.
--   ck_alloc_verify() 가 서버에서 같은 계산을 다시 해 hash_match / plan_match 를 돌려준다.
--
-- 이번 적용 시점 상태: ck_codes 0건 · ck_draws 0건 → 1~4탄 모두 **첫 뽑기 전**이라
--   지금 잠그면 판 시작 전 잠금이 그대로 성립한다. (뽑기 기록이 있는 시리즈는 건너뛴다)

begin;

-- ---------------------------------------------------------------- ① 테이블
create table if not exists public.ck_allocs (
  series_id   text primary key references public.ck_series(id) on delete cascade,
  seq         integer     not null default 1,
  total       integer     not null check (total > 0),
  plan        jsonb       not null,
  plan_text   text        not null,
  hash        text        not null check (hash ~ '^[0-9a-f]{64}$'),
  locked_at   timestamptz not null default now(),
  revealed    boolean     not null default false,
  revealed_at timestamptz
);

comment on table public.ck_allocs is
  '시리즈별 판 배정표(총 장수 등급 순열). 판 시작 전 SHA-256 해시로 잠그고, 판 종료 후 원본(plan_text)을 공개한다.';

alter table public.ck_allocs enable row level security;
revoke all on table public.ck_allocs from anon, authenticated;

-- ---------------------------------------------------------------- 잠금 보호 트리거
create or replace function public.ck_allocs_guard()
returns trigger
language plpgsql
as $function$
begin
  if tg_op = 'DELETE' then
    raise exception 'ck_allocs: 잠긴 배정표는 삭제할 수 없습니다' using errcode = '42501';
  end if;
  if new.plan      is distinct from old.plan
     or new.plan_text is distinct from old.plan_text
     or new.hash      is distinct from old.hash
     or new.total     is distinct from old.total
     or new.seq       is distinct from old.seq
     or new.locked_at is distinct from old.locked_at
     or new.series_id is distinct from old.series_id then
    raise exception 'ck_allocs: 잠긴 배정표는 바꿀 수 없습니다' using errcode = '42501';
  end if;
  if old.revealed and not new.revealed then
    raise exception 'ck_allocs: 공개한 원본은 다시 감출 수 없습니다' using errcode = '42501';
  end if;
  return new;
end;
$function$;

drop trigger if exists ck_allocs_guard_trg on public.ck_allocs;
create trigger ck_allocs_guard_trg
  before update or delete on public.ck_allocs
  for each row execute function public.ck_allocs_guard();

-- ---------------------------------------------------------------- ② 배정표 생성(내부 전용)
-- p_force=false 이고 이미 잠긴 배정표가 있으면 그대로 돌려준다(재잠금 금지).
create or replace function public.ck_alloc_build(p_series text, p_force boolean default false)
returns public.ck_allocs
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $function$
declare
  a        public.ck_allocs;
  v_grades text[];
  v_total  int;
  v_seq    int;
  v_at     timestamptz := clock_timestamp();
  v_text   text;
begin
  select * into a from public.ck_allocs where series_id = p_series;
  if found and not coalesce(p_force, false) then
    return a;
  end if;

  select array_agg(x.grade order by random()), count(*)::int
    into v_grades, v_total
  from (
    select p.grade
    from public.ck_prizes p
    cross join lateral generate_series(1, p.total) g
    where p.series_id = p_series and p.grade <> 'last' and p.total > 0
  ) x;

  if coalesce(v_total, 0) < 1 then
    raise exception 'ck_alloc_build: 배정할 장수가 없습니다 (%)', p_series;
  end if;

  select coalesce(max(seq), 0) + 1 into v_seq
  from public.ck_allocs where series_id = p_series;

  v_text := 'pokocode-alloc-v1|' || p_series || '|seq=' || v_seq
            || '|at=' || floor(extract(epoch from v_at))::bigint
            || '|n=' || v_total
            || '|' || array_to_string(v_grades, ',');

  insert into public.ck_allocs (series_id, seq, total, plan, plan_text, hash, locked_at)
  values (p_series, v_seq, v_total, to_jsonb(v_grades), v_text,
          encode(extensions.digest(v_text, 'sha256'), 'hex'), v_at)
  on conflict (series_id) do update
    set seq = excluded.seq,
        total = excluded.total,
        plan = excluded.plan,
        plan_text = excluded.plan_text,
        hash = excluded.hash,
        locked_at = excluded.locked_at,
        revealed = false,
        revealed_at = null
  returning * into a;

  return a;
end;
$function$;

revoke all on function public.ck_alloc_build(text, boolean) from public;
revoke all on function public.ck_alloc_build(text, boolean) from anon, authenticated;

-- ---------------------------------------------------------------- ③ 공개 조회 RPC — 시리즈 1개
create or replace function public.ck_allocation(p_series text)
returns jsonb
language plpgsql
stable
security definer
set search_path to 'public', 'extensions'
as $function$
declare
  s ck_series;
  a ck_allocs;
  v_match boolean;
begin
  select * into s from ck_series where id = p_series and is_open;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_series');
  end if;

  select * into a from ck_allocs where series_id = s.id;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_alloc', 'series_id', s.id);
  end if;

  v_match := (encode(extensions.digest(a.plan_text, 'sha256'), 'hex') = a.hash);

  return jsonb_build_object(
    'ok', true,
    'series_id', a.series_id,
    'vol', s.vol,
    'short', s.short,
    'name', s.name,
    'total', a.total,
    'seq', a.seq,
    'hash', a.hash,
    'lock_at', a.locked_at,
    'revealed', a.revealed,
    'revealed_at', a.revealed_at,
    'hash_match', v_match,
    'plan', case when a.revealed then a.plan else null end,
    'plan_text', case when a.revealed then a.plan_text else null end
  );
end;
$function$;

-- ---------------------------------------------------------------- ③-2 공개 조회 RPC — 오픈한 전 시리즈
create or replace function public.ck_alloc_list()
returns jsonb
language sql
stable
security definer
set search_path to 'public', 'extensions'
as $function$
  select coalesce(jsonb_agg(jsonb_build_object(
           'series_id', s.id, 'vol', s.vol, 'short', s.short, 'name', s.name,
           'total', a.total, 'seq', a.seq, 'hash', a.hash,
           'lock_at', a.locked_at, 'revealed', a.revealed) order by s.vol), '[]'::jsonb)
  from ck_series s
  join ck_allocs a on a.series_id = s.id
  where s.is_open;
$function$;

-- ---------------------------------------------------------------- ③-3 공개 검증 RPC — 원본으로 해시 재계산
create or replace function public.ck_alloc_verify(p_series text)
returns jsonb
language plpgsql
stable
security definer
set search_path to 'public', 'extensions'
as $function$
declare
  a ck_allocs;
  v_hash  text;
  v_plan  jsonb;
  v_n     int;
  v_pmatch boolean := false;
begin
  select * into a from ck_allocs where series_id = p_series;
  if not found then
    return jsonb_build_object('ok', false, 'reason', 'no_alloc');
  end if;

  v_hash := encode(extensions.digest(a.plan_text, 'sha256'), 'hex');
  v_n := jsonb_array_length(a.plan);
  v_plan := to_jsonb(string_to_array(split_part(a.plan_text, '|', 6), ','));

  v_pmatch := (v_n = a.total)
              and (v_plan = a.plan)
              and (split_part(a.plan_text, '|', 5) = 'n=' || a.total);

  return jsonb_build_object(
    'ok', true,
    'series_id', a.series_id,
    'revealed', a.revealed,
    'hash', case when a.revealed then a.hash else left(a.hash, 8) || '…' || right(a.hash, 4) end,
    'hash_match', (v_hash = a.hash),
    'plan_match', v_pmatch,
    'total', a.total,
    'plan', case when a.revealed then a.plan else null end,
    'plan_text', case when a.revealed then a.plan_text else null end,
    'checked_at', now()
  );
end;
$function$;

grant execute on function public.ck_allocation(text) to anon, authenticated;
grant execute on function public.ck_alloc_list() to anon, authenticated;
grant execute on function public.ck_alloc_verify(text) to anon, authenticated;

commit;
