-- ============================================================================
-- 포코코드 주문 자동발급 — 되돌리기(rollback)
--   2026-12-17 · 2026-12-17-order-automation-01-tables.sql / -02-issue.sql 을 되돌린다.
--
--   [이 파일이 되돌리는 것]
--     1) ck_admin_issue 를 v32 정의(2026-12-14-v32-fixes.sql 686행~)로 복원
--     2) 신규 테이블 7개 삭제
--     3) 신규 함수·트리거 함수 삭제
--
--   [되돌리지 않는 것 — 중요]
--     · ck_codes / ck_draws / ck_prizes / ck_queue / ck_allocs / ck_series / ck_admin_* :
--       한 행도 건드리지 않는다. **자동 경로로 이미 발급된 코드는 그대로 남긴다**
--       (고객이 들고 있는 코드이므로 지우면 안 된다).
--     · Edge Function·시크릿은 스키마와 별개다. Supabase 대시보드에서 따로 내린다.
--
--   [실행 전 확인 — 선택]
--     -- ① 자동발송 즉시 끄기
--     --   update public.ck_settings set value = 'false' where key = 'auto_send_enabled';
--     -- ② 자동 발급분 목록 인수인계 (되돌린 뒤에는 조회할 수 없다)
--     --   select c.code, c.series_id, c.tickets, c.used, c.expires_at, c.created_at
--     --     from public.ck_codes c where c.memo like 'auto:%' order by c.created_at;
--     -- ③ 주문·발송 기록 백업(필요할 때만)
--     --   create table public.ck_orders_backup_20261217     as select * from public.ck_orders;
--     --   create table public.ck_order_codes_backup_20261217 as select * from public.ck_order_codes;
--     --   create table public.ck_message_logs_backup_20261217 as select * from public.ck_message_logs;
--     -- ④ 기존 공개 RPC 6종 응답이 이전과 같은지 확인
--     --   select ck_series_list(), ck_public_lineup('kyoto'), ck_ticket_map('kyoto');
-- ============================================================================

begin;

-- ---------------------------------------------------------------------------
-- 1) ck_admin_issue 를 v32 정의로 복원 (시그니처·동작 동일, 기존 grant 유지)
--    ※ 아래 본문은 migrations/2026-12-14-v32-fixes.sql 의 정의를 그대로 옮긴 것이다.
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
  alphabet constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  v_count int := coalesce(p_count, 1);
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
  if not ck_check_pin(p_pin, p_client) then
    return jsonb_build_object('ok', false, 'reason', 'bad_pin');
  end if;
  if p_tickets is null or p_tickets not in (1,3,5,10) then raise exception 'bad_tickets'; end if;
  if v_count < 1 or v_count > 50 then raise exception 'bad_count'; end if;
  if not exists (select 1 from ck_series where id = p_series) then raise exception 'bad_series'; end if;

  -- 같은 판의 발급은 한 줄로 직렬화 (동시에 발급해도 수량을 넘지 않는다)
  perform 1 from ck_series where id = p_series for update;

  -- 남은 일반 티켓(박스 재고)
  select coalesce(sum(p.remaining), 0)::int into v_remaining
  from ck_prizes p
  where p.series_id = p_series and p.grade <> 'last';

  -- 아직 쓸 수 있는 코드에 남아 있는 횟수 합 (만료됐어도 보호 시간이 남은 코드 포함) — ck_admin_stats 와 같은 함수
  v_reserved := ck_reserved_qty(p_series);

  v_available := greatest(v_remaining - v_reserved, 0);

  if v_count * p_tickets > v_available then
    return jsonb_build_object(
      'ok', false,
      'reason', 'over_capacity',
      'available', v_available,
      'need', v_count * p_tickets,
      'remaining', v_remaining,
      'reserved', v_reserved
    );
  end if;

  -- 만료시간: 이번 발급까지 끝난 뒤의 '판매 가능 수량'이 10장 이하면 24시간, 아니면 72시간
  --   판매 가능 수량 = 남은 상품 수량 - 미사용 코드 예약분 - 이번 발급 수량
  v_hours := case when (v_available - v_count * p_tickets) <= 10 then 24 else 72 end;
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
        values (v_code, p_series, p_tickets, nullif(p_buyer,''), nullif(p_order,''), nullif(p_memo,''), v_expires);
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
    'tickets', p_tickets,
    'expires_at', v_expires,
    'expires_hours', v_hours,
    'remaining', v_remaining,
    'reserved', v_reserved,
    'available', greatest(v_available - v_count * p_tickets, 0),
    'available_after', greatest(v_available - v_count * p_tickets, 0)
  );
end;
$function$;

comment on function public.ck_admin_issue(text, text, integer, text, text, text, integer, text) is
  '관리자 코드 발급(PIN 검증). v32 정의 — 주문 자동화 롤백으로 복원됨.';

-- ---------------------------------------------------------------------------
-- 2) 신규 테이블 삭제 (자식 → 부모 순서, 트리거는 테이블과 함께 사라진다)
-- ---------------------------------------------------------------------------
drop table if exists public.ck_outbox;
drop table if exists public.ck_message_logs;
drop table if exists public.ck_webhook_events;
drop table if exists public.ck_order_codes;
drop table if exists public.ck_orders;
drop table if exists public.ck_product_map;
drop table if exists public.ck_settings;

-- ---------------------------------------------------------------------------
-- 3) 신규 함수 삭제 (테이블을 지운 뒤에 해야 트리거 의존성이 걸리지 않는다)
-- ---------------------------------------------------------------------------
drop function if exists public.ck_order_cancel(bigint, text, text, integer);
drop function if exists public.ck_order_mark(bigint, text, text, text);
drop function if exists public.ck_order_issue(bigint);
drop function if exists public.ck_order_upsert(text,text,text,text,integer,text,text,text,text,bytea,text,text);
drop function if exists public.ck_order_plan(integer, integer, text);
drop function if exists public.ck_auto_send_on(text);
drop function if exists public.ck_setting(text);
drop function if exists public.ck_issue_core(text, integer[], text, text, text);
drop function if exists public.ck_order_codes_guard();
drop function if exists public.ck_order_touch_updated_at();

commit;

-- ============================================================================
-- 되돌린 뒤 확인
--   select count(*) from pg_tables where schemaname = 'public' and tablename like 'ck_order%';  -- 0
--   select ck_admin_issue('<틀린 PIN>', 'kyoto', 1);   -- {ok:false, reason:bad_pin} 이면 정상
--   select count(*) from ck_codes where memo like 'auto:%';   -- 자동 발급분은 그대로 남아 있어야 한다
-- ============================================================================
