-- ============================================================================
-- 포코코드 주문 자동발급·자동발송 — 01. 신규 테이블 7개 (기존 테이블 무수정)
--   2026-12-17 · 대상: public.ck_*  · 되돌리기: 2026-12-17-order-automation-rollback.sql
--
--   [이 파일이 하는 일]
--   스마트스토어 '결제완료' 주문을 받아 코드를 자동 발급·기록하기 위한 테이블만 새로 만든다.
--   기존 테이블(ck_series·ck_prizes·ck_codes·ck_draws·ck_queue·ck_allocs·ck_admin_*·ck_traffic)은
--   컬럼·제약·인덱스·함수 어느 것도 바꾸지 않는다.
--
--   신규 테이블
--     1) ck_settings        운영 스위치(자동발송 on/off, 코드 묶음 방식, 웹훅 모드 …)
--     2) ck_product_map     채널상품번호 → ck_series.id 매핑 (실제 상품번호는 사용자가 입력)
--     3) ck_orders          상품주문 1건 = 1행 (product_order_id 유니크 = 중복 발급 최종 차단)
--     4) ck_order_codes     주문 ↔ 코드 연결 (코드 1개는 주문 1건에만)
--     5) ck_message_logs    발송 기록 (자동 1회 / 수동 재발송 N회)
--     6) ck_webhook_events  웹훅 수신 기록 (반복 수신 차단·추적, 개인정보 제거본만)
--     7) ck_outbox          발송 대기·재시도 큐
--
--   [발송 채널 — 2026-12-17 정정 반영]
--   솔라피 공지(국외 IP 문자발송 차단 대상 확대, 2026-12-11)에 따라 2026-12-14 09:00 이후
--   발급한 API Key로는 국외 IP에서 문자·RCS·문자 대체발송이 차단되고, 문자 권한 키는 공인 IP
--   1개 이상 등록이 필수다(0.0.0.0/0·클라우드 대역 불가). Supabase Edge Function은 이그레스 IP가
--   고정이 아니어서 등록할 수 없다. → 1차 자동화는 **네이버 스마트알림(NSA) 단독 발송**,
--   `disableSms: true`(문자 대체발송 없음)로 간다. 문자 대체발송은 국내 고정 IP 서버를 둘 때만
--   별도 안으로 구현하며, 이번 단계에서는 두지 않는다.
--   그래서 ck_message_logs.channel 은 'smart_alert'(NSA)와 'talktalk_manual'(비상용 수동 복사 기록)
--   만 허용한다. 'sms'·'lms'는 의도적으로 제외했다(1차 미사용 — 국외 IP 차단).
--
--   [테스트 방법]
--   2026-12-17-order-automation-test.sql (begin … rollback, 실데이터 무변경)
-- ============================================================================

begin;

-- ---------------------------------------------------------------------------
-- 1) 운영 스위치
--    값은 전부 text 로 둔다(관리자 화면에서 문자열 그대로 토글·입력).
--    정본은 이 테이블이다 — 배포 없이 즉시 자동발송을 끌 수 있어야 한다(지시서 6번).
-- ---------------------------------------------------------------------------
create table if not exists public.ck_settings (
  key        text primary key,
  value      text not null default '',
  note       text,
  updated_at timestamptz not null default now()
);

comment on table public.ck_settings is
  '포코코드 주문 자동화 운영 스위치. 값은 text. 관리자 RPC로만 읽고 쓰며 anon 은 접근할 수 없다.';
comment on column public.ck_settings.key is
  'auto_send_enabled / auto_send_series / code_unit_mode / webhook_mode / phone_retention_days / smart_alert_talk_id / smart_alert_template_id / sender_number / send_retry_max';

-- ---------------------------------------------------------------------------
-- 2) 상품(옵션) → 시리즈 매핑
--    상품명 문자열 비교에 의존하지 않는다. 매핑이 없는 주문은 발급하지 않고 needs_review.
--    실제 채널상품번호 값은 비워 두고 사용자가 입력한다(그림자 모드에서 확인 후).
-- ---------------------------------------------------------------------------
create table if not exists public.ck_product_map (
  id                 bigint generated always as identity primary key,
  channel_product_id text    not null,
  option_id          text,
  series_id          text    not null references public.ck_series(id),
  draws_per_unit     int     not null default 1 check (draws_per_unit between 1 and 30),
  active             boolean not null default true,
  memo               text,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now()
);

-- 옵션이 없는 상품도 (상품번호) 하나로 유일하게 만들기 위한 표현식 유니크 인덱스
create unique index if not exists ck_product_map_key_uniq
  on public.ck_product_map (channel_product_id, coalesce(option_id, ''));

create index if not exists ck_product_map_series_idx
  on public.ck_product_map (series_id);

comment on table public.ck_product_map is
  '스마트스토어 채널상품번호(productOrder.productId) → ck_series.id 매핑. 매핑 없는 주문은 발급하지 않고 needs_review 로 남긴다.';
comment on column public.ck_product_map.channel_product_id is
  '네이버 채널상품번호. 실제 값은 사용자가 입력한다(코드의 상품 URL 숫자와 같은 값인지는 그림자 모드에서 확인 필요).';
comment on column public.ck_product_map.option_id is
  '옵션코드를 함께 쓸 때만 채운다. 비어 있으면 해당 상품번호 전체에 적용.';
comment on column public.ck_product_map.draws_per_unit is
  '구매 1개당 필요한 총 뽑기 횟수(기본 1).';

-- ---------------------------------------------------------------------------
-- 3) 주문 (상품주문 단위)
--    product_order_id 유니크가 중복 발급을 DB 수준에서 최종 차단한다.
--    수신번호는 원문을 저장하지 않는다 — Edge Function 이 AES-GCM 으로 암호화한 bytea +
--    마스킹 표시용 뒷4자리만 둔다(지시서 4·10번).
-- ---------------------------------------------------------------------------
create table if not exists public.ck_orders (
  id                  bigint generated always as identity primary key,
  product_order_id    text not null unique,
  order_id            text,
  channel_product_id  text,
  option_id           text,
  series_id           text references public.ck_series(id),
  quantity            int  check (quantity is null or quantity > 0),
  order_status        text,
  claim_status        text,
  claim_type          text,
  last_event_key      text,
  fulfillment_status  text not null default 'pending_issue'
                      check (fulfillment_status in
                        ('pending_issue','issued','send_pending','sent','send_failed','cancelled','needs_review')),
  buyer_name          text,
  buyer_phone_enc     bytea,
  buyer_phone_last4   text check (buyer_phone_last4 is null or buyer_phone_last4 ~ '^[0-9]{4}$'),
  phone_purged_at     timestamptz,
  needs_review_reason text,
  last_error          text,
  ordered_at          timestamptz,
  issued_at           timestamptz,
  sent_at             timestamptz,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now()
);

create index if not exists ck_orders_status_idx on public.ck_orders (fulfillment_status, created_at desc);
create index if not exists ck_orders_order_idx  on public.ck_orders (order_id);
create index if not exists ck_orders_series_idx on public.ck_orders (series_id, created_at desc);
create index if not exists ck_orders_created_idx on public.ck_orders (created_at desc);

comment on table public.ck_orders is
  '스마트스토어 상품주문 1건 = 1행. product_order_id 유니크가 중복 발급을 최종 차단한다.';
comment on column public.ck_orders.order_id is
  '네이버 주문번호(ck_orders.product_order_id 는 상품주문번호 — 서로 다른 값이다).';
comment on column public.ck_orders.fulfillment_status is
  'pending_issue(수신) → send_pending(발급·발송 대기) → sent / send_failed · cancelled · needs_review. issued 는 발급 완료·큐 미등록 예비 상태.';
comment on column public.ck_orders.buyer_phone_enc is
  '수신번호 암호문(AES-GCM, 키는 Edge Function 시크릿에만). 원문은 DB·로그에 남기지 않는다.';
comment on column public.ck_orders.buyer_phone_last4 is
  '화면·로그 표시용 뒷4자리. 원문은 저장하지 않는다.';
comment on column public.ck_orders.phone_purged_at is
  'phone_retention_days 경과 후 암호문을 파기한 시각.';
comment on column public.ck_orders.ordered_at is
  '주문 시각. 웹훅이 시각을 주지 않으면 수신 시각으로 기록한다.';
comment on column public.ck_orders.last_event_key is
  '이 주문을 마지막으로 갱신한 웹훅 이벤트 키(ck_webhook_events.event_key). 추적용.';

-- ---------------------------------------------------------------------------
-- 4) 주문 ↔ 코드 연결
--    한 주문에 여러 코드가 붙을 수 있고, 코드 1개는 주문 1건에만 연결된다(unique(code)).
--    ck_codes 는 건드리지 않고 여기서만 연결을 관리한다(기존 shop_order_no 는 참고 기록).
-- ---------------------------------------------------------------------------
create table if not exists public.ck_order_codes (
  id            bigint generated always as identity primary key,
  order_ref     bigint not null references public.ck_orders(id) on delete restrict,
  code          text   not null references public.ck_codes(code) on delete restrict,
  draw_count    int    not null check (draw_count in (1,3,5,10)),
  seq           int    not null check (seq >= 1),
  revoked_at    timestamptz,
  revoke_reason text,
  created_at    timestamptz not null default now(),
  unique (order_ref, seq),
  unique (code)
);

create index if not exists ck_order_codes_order_idx on public.ck_order_codes (order_ref);

comment on table public.ck_order_codes is
  '주문 1건에 여러 코드가 붙을 수 있고, 코드 1개는 주문 1건에만 연결된다(unique(code)). 취소 시 미사용 코드는 revoked_at 으로 표시한다.';

-- ---------------------------------------------------------------------------
-- 5) 발송 기록
--    자동 발송은 주문당 1행(dedupe_key='auto'), 수동 재발송은 'resend:<n>'.
--    채널: 매출 스마트알림(NSA) 단독. 문자 대체발송 없음(disableSms:true 고정).
-- ---------------------------------------------------------------------------
create table if not exists public.ck_message_logs (
  id                  bigint generated always as identity primary key,
  order_ref           bigint not null references public.ck_orders(id) on delete cascade,
  channel             text   not null check (channel in ('smart_alert','talktalk_manual')),
  provider            text   not null default 'solapi',
  provider_message_id text,
  template_id         text,
  status              text   not null default 'pending'
                      check (status in ('pending','sent','failed','unknown')),
  attempt_count       int    not null default 0,
  dedupe_key          text   not null,
  error_code          text,
  error_message       text,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  unique (order_ref, dedupe_key)
);

create index if not exists ck_message_logs_order_idx on public.ck_message_logs (order_ref, created_at desc);
create index if not exists ck_message_logs_status_idx on public.ck_message_logs (status, created_at desc);

comment on table public.ck_message_logs is
  '발송 기록. 자동 발송은 주문당 1행(dedupe_key=auto), 수동 재발송은 resend:<n> — 같은 주문에 중복 발송을 DB가 막는다.';
comment on column public.ck_message_logs.channel is
  'smart_alert = 네이버 스마트알림(NSA, 솔라피 type NSA) · talktalk_manual = 비상용 수동 복사 기록. sms/lms 는 1차 미사용(솔라피 국외 IP 문자발송 차단, 2026-12-11 공지).';
comment on column public.ck_message_logs.error_message is
  '마스킹된 요약만 저장한다(전화번호 원문·솔라피 응답 원문 금지).';

-- ---------------------------------------------------------------------------
-- 6) 웹훅 수신 기록
--    (provider, event_key) 유니크로 같은 웹훅 반복 도착을 막는다.
--    payload 는 개인정보를 제거한 화이트리스트 재구성본만 저장하고 원문은 해시만 남긴다.
-- ---------------------------------------------------------------------------
create table if not exists public.ck_webhook_events (
  id             bigint generated always as identity primary key,
  provider       text not null default 'solapi',
  event_key      text not null,
  event_type     text,
  signature_ok   boolean not null default false,
  payload        jsonb not null default '{}'::jsonb,
  payload_sha256 text not null,
  received_at    timestamptz not null default now(),
  processed_at   timestamptz,
  process_status text not null default 'received'
                 check (process_status in ('received','done','ignored','error','rejected')),
  error          text,
  unique (provider, event_key)
);

create index if not exists ck_webhook_events_received_idx on public.ck_webhook_events (received_at desc);
create index if not exists ck_webhook_events_status_idx on public.ck_webhook_events (process_status, received_at desc);

comment on table public.ck_webhook_events is
  '솔라피 커머스 자동화 웹훅 수신 기록. (provider,event_key) 유니크로 반복 수신을 차단하고, payload 는 개인정보 제거본만 저장한다.';

-- ---------------------------------------------------------------------------
-- 7) 발송 아웃박스 (재시도·수동 재발송)
-- ---------------------------------------------------------------------------
create table if not exists public.ck_outbox (
  id            bigint generated always as identity primary key,
  order_ref     bigint not null references public.ck_orders(id) on delete cascade,
  kind          text   not null default 'send_code' check (kind in ('send_code','resend')),
  dedupe_key    text   not null,
  status        text   not null default 'pending' check (status in ('pending','sending','done','failed')),
  attempts      int    not null default 0,
  next_retry_at timestamptz not null default now(),
  locked_at     timestamptz,
  last_error    text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (dedupe_key)
);

create index if not exists ck_outbox_ready_idx on public.ck_outbox (status, next_retry_at);
create index if not exists ck_outbox_order_idx on public.ck_outbox (order_ref);

comment on table public.ck_outbox is
  '발송 대기·재시도 큐. 자동 발송은 주문당 1행(dedupe_key=auto:<order_ref>), 수동 재발송은 resend:<order_ref>:<n>.';

-- ---------------------------------------------------------------------------
-- 8) 연결 검증 트리거 — 코드의 시리즈·횟수가 주문과 어긋나면 DB가 거부
--    신규 테이블(ck_order_codes)에만 붙는다. 기존 테이블 무영향.
-- ---------------------------------------------------------------------------
create or replace function public.ck_order_codes_guard()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $f$
declare
  v_series    text;
  v_c_series  text;
  v_c_tickets int;
begin
  select o.series_id into v_series from public.ck_orders o where o.id = new.order_ref;
  if not found then
    raise exception 'ck_order_codes: 주문 % 없음', new.order_ref using errcode = '23503';
  end if;

  select c.series_id, c.tickets into v_c_series, v_c_tickets
    from public.ck_codes c where c.code = new.code;
  if not found then
    raise exception 'ck_order_codes: 코드 % 없음', new.code using errcode = '23503';
  end if;

  if v_c_tickets is distinct from new.draw_count then
    raise exception 'ck_order_codes: 횟수 불일치 (주문 %, 코드 %, draw_count % / tickets %)',
      new.order_ref, new.code, new.draw_count, v_c_tickets using errcode = '23514';
  end if;

  -- 주문에 시리즈가 아직 확정되지 않은 경우(발급 트랜잭션 중간)는 통과시킨다
  if v_series is not null and v_c_series is distinct from v_series then
    raise exception 'ck_order_codes: 시리즈 불일치 (주문 %, 코드 %, 주문시리즈 % / 코드시리즈 %)',
      new.order_ref, new.code, v_series, v_c_series using errcode = '23514';
  end if;

  return new;
end
$f$;

drop trigger if exists ck_order_codes_guard_trg on public.ck_order_codes;
create trigger ck_order_codes_guard_trg
  before insert or update on public.ck_order_codes
  for each row execute function public.ck_order_codes_guard();

comment on function public.ck_order_codes_guard() is
  'ck_order_codes 기록 시 코드의 시리즈·횟수가 주문과 일치하는지 검증한다(다른 시리즈 코드 혼입 방지).';

-- ---------------------------------------------------------------------------
-- 9) updated_at 자동 갱신 트리거
-- ---------------------------------------------------------------------------
create or replace function public.ck_order_touch_updated_at()
returns trigger
language plpgsql
set search_path = public, extensions
as $f$
begin
  new.updated_at := now();
  return new;
end
$f$;

drop trigger if exists ck_settings_touch_trg on public.ck_settings;
create trigger ck_settings_touch_trg before update on public.ck_settings
  for each row execute function public.ck_order_touch_updated_at();

drop trigger if exists ck_product_map_touch_trg on public.ck_product_map;
create trigger ck_product_map_touch_trg before update on public.ck_product_map
  for each row execute function public.ck_order_touch_updated_at();

drop trigger if exists ck_orders_touch_trg on public.ck_orders;
create trigger ck_orders_touch_trg before update on public.ck_orders
  for each row execute function public.ck_order_touch_updated_at();

drop trigger if exists ck_message_logs_touch_trg on public.ck_message_logs;
create trigger ck_message_logs_touch_trg before update on public.ck_message_logs
  for each row execute function public.ck_order_touch_updated_at();

drop trigger if exists ck_outbox_touch_trg on public.ck_outbox;
create trigger ck_outbox_touch_trg before update on public.ck_outbox
  for each row execute function public.ck_order_touch_updated_at();

-- ---------------------------------------------------------------------------
-- 10) 초기 설정값
--     자동발송은 **꺼진 상태로 시작**한다(웹훅도 shadow = 수신 기록만).
--     코드 묶음 방식은 one_per_unit 고정 — 2026-12-17 조미연 님 승인으로 확정됐고,
--     single_when_exact(3·5·10을 코드 1개로)는 쓰지 않는다.
--     ※ 문자 대체발송 관련 설정값은 두지 않는다(1차 제외 — 솔라피 국외 IP 문자발송 차단).
-- ---------------------------------------------------------------------------
insert into public.ck_settings (key, value, note) values
  ('auto_send_enabled', 'false',
   '자동 발송 스위치. false 면 코드 발급까지만 하고 send_pending(승인 대기)으로 남긴다.'),
  ('auto_send_series', '',
   '자동 발송을 켠 시리즈 id 목록(콤마). 비어 있으면 전 시리즈(단 auto_send_enabled=true 일 때만).'),
  ('code_unit_mode', 'one_per_unit',
   '확정: 구매 수량 1개당 1회권 코드 1장(2026-12-17 조미연 님 승인). 발급 함수는 이 값으로 고정 동작하며 single_when_exact 는 쓰지 않는다(기록용 키).'),
  ('webhook_mode', 'shadow',
   'shadow=발급 없이 수신 기록만 · live=정상 처리(결제완료만 발급)'),
  ('phone_retention_days', '30',
   '수신번호 암호문 보관 일수(발송·클레임 종료 기준). 지나면 파기하고 phone_purged_at 을 남긴다.'),
  ('smart_alert_talk_id', '',
   '솔라피에 등록된 네이버 톡톡 ID(naverOptions.talkId). 값은 관리자 화면에서 입력 — 확인 필요.'),
  ('smart_alert_template_id', '',
   '승인된 네이버 스마트알림 템플릿 ID(naverOptions.templateId). 값은 관리자 화면에서 입력 — 확인 필요.'),
  ('sender_number', '',
   'NSA 발신번호(사전 등록). 솔라피 요구 여부 확인 필요 — 문자 대체발송은 쓰지 않는다.'),
  ('send_retry_max', '5',
   '발송 실패 시 아웃박스 재시도 최대 횟수(1→5→15→60분 간격).')
on conflict (key) do nothing;

-- ---------------------------------------------------------------------------
-- 11) 잠금 — 신규 테이블은 anon/authenticated 전면 차단(RPC·Edge Function 만 접근)
--     정책을 만들지 않는 것이 "전면 차단"이다(기존 ck_* 와 같은 방식).
--     Edge Function 은 service_role 키로 접근한다.
-- ---------------------------------------------------------------------------
alter table public.ck_settings       enable row level security;
alter table public.ck_product_map    enable row level security;
alter table public.ck_orders         enable row level security;
alter table public.ck_order_codes    enable row level security;
alter table public.ck_message_logs   enable row level security;
alter table public.ck_webhook_events enable row level security;
alter table public.ck_outbox         enable row level security;

revoke all on table public.ck_settings, public.ck_product_map, public.ck_orders,
                     public.ck_order_codes, public.ck_message_logs,
                     public.ck_webhook_events, public.ck_outbox
  from public, anon, authenticated;

revoke all on sequence public.ck_product_map_id_seq, public.ck_orders_id_seq,
                       public.ck_order_codes_id_seq, public.ck_message_logs_id_seq,
                       public.ck_webhook_events_id_seq, public.ck_outbox_id_seq
  from public, anon, authenticated;

-- service_role(Edge Function)은 전체 접근. RLS 는 service_role 에 적용되지 않는다.
grant select, insert, update, delete on table public.ck_settings, public.ck_product_map,
      public.ck_orders, public.ck_order_codes, public.ck_message_logs,
      public.ck_webhook_events, public.ck_outbox to service_role;

grant usage, select on sequence public.ck_product_map_id_seq, public.ck_orders_id_seq,
      public.ck_order_codes_id_seq, public.ck_message_logs_id_seq,
      public.ck_webhook_events_id_seq, public.ck_outbox_id_seq to service_role;

-- ---------------------------------------------------------------------------
-- 12) 적용 직후 대조용 (주석 — 실행하지 않음)
--     기존 재고·코드가 하나도 변하지 않았는지 확인할 때 쓴다.
--       select series_id, sum(remaining) from ck_prizes where grade <> 'last' group by 1 order by 1;
--       select count(*) from ck_codes;
--       select count(*) from ck_orders;   -- 0
-- ---------------------------------------------------------------------------

commit;
