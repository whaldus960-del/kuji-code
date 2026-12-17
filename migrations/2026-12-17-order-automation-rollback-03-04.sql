-- ============================================================================
-- 포코코드 주문 자동화 — 되돌리기 (03-cron · 04-admin)
--   2026-12-17 · 2026-12-17-order-automation-03-cron.sql / -04-admin.sql 을 되돌린다.
--
--   실행 순서: 이 파일 → (필요하면) 2026-12-17-order-automation-rollback.sql (01·02 되돌리기)
--
--   되돌리는 것
--     1) pg_cron 스케줄 'poko-send-outbox' 해제(pg_cron 확장이 있을 때만)
--     2) 03-cron 함수 7개 삭제
--     3) 04-admin 함수 5개 삭제
--   되돌리지 않는 것
--     · 01·02 의 테이블·함수는 그대로 둔다(그건 별도 rollback.sql 담당)
--     · ck_outbox·ck_message_logs·ck_orders 행은 지우지 않는다 — 감사 추적용
--       (01·02 롤백으로 테이블을 지우기 전에 필요하면 백업한다)
--     · Edge Function·시크릿은 Supabase 대시보드에서 따로 내린다.
-- ============================================================================

begin;

-- 1) pg_cron 스케줄 해제 (확장이 없으면 건너뛴다)
do $cron$
declare
  v_job record;
begin
  if not exists (select 1 from pg_extension where extname = 'pg_cron') then
    raise notice 'pg_cron 확장이 없어 해제할 스케줄이 없습니다.';
    return;
  end if;
  for v_job in select jobid from cron.job where jobname = 'poko-send-outbox' loop
    perform cron.unschedule(v_job.jobid);
  end loop;
  raise notice 'poko-send-outbox 스케줄 해제 완료';
end
$cron$;

-- 2) 03-cron 함수
drop function if exists public.ck_outbox_kick();
drop function if exists public.ck_outbox_abort(bigint, text, boolean, text);
drop function if exists public.ck_outbox_fail(bigint, text, text, boolean);
drop function if exists public.ck_outbox_success(bigint, text, text);
drop function if exists public.ck_outbox_release(bigint, int);
drop function if exists public.ck_outbox_snapshot(bigint);
drop function if exists public.ck_outbox_claim(int, int);

-- 3) 04-admin 함수
drop function if exists public.ck_admin_queue_resend(text, text, text);
drop function if exists public.ck_admin_product_map(text, text, text, text, text, integer, boolean, text);
drop function if exists public.ck_admin_set_auto_send(text, text, text, text);
drop function if exists public.ck_admin_order_settings(text, text);
drop function if exists public.ck_admin_orders(text, text, text, text);

commit;

-- 확인:
--   select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace
--    where n.nspname = 'public' and p.proname in
--      ('ck_outbox_kick','ck_outbox_abort','ck_outbox_fail','ck_outbox_success',
--       'ck_outbox_release','ck_outbox_snapshot','ck_outbox_claim',
--       'ck_admin_queue_resend','ck_admin_product_map','ck_admin_set_auto_send',
--       'ck_admin_order_settings','ck_admin_orders');   -- 0
