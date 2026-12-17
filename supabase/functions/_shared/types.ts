/**
 * 포코코드 주문 자동화 — Edge Function 공용 타입 (2026-12-17)
 *
 * 여기에는 "솔라피 답변 오면 바뀔 수 있는 것"(payload 필드·템플릿 변수명 등)을 넣지 않는다.
 * 그런 값은 solapi-adapter.ts(웹훅) 와 message.ts(템플릿 변수) 한 곳에만 모아 둔다.
 */

/** ck_orders.fulfillment_status 7종 (01-tables.sql check 제약과 같은 값) */
export type FulfillmentStatus =
  | "pending_issue"
  | "issued"
  | "send_pending"
  | "sent"
  | "send_failed"
  | "cancelled"
  | "needs_review";

/** 우리가 정규화한 이벤트 종류 (제공자 이벤트 이름과 무관하게 이 5개로만 다룬다) */
export type NormalizedEventType =
  | "payment_completed"
  | "claim_cancel"
  | "claim_return"
  | "claim_exchange"
  | "other";

/**
 * 정규화된 주문 항목 1건.
 * phone 은 처리 중에만 메모리에 존재한다 — 저장(JSONB payload)·로그에 절대 넣지 않는다.
 * 저장에는 phone_last4 + 암호문(bytea)만 쓴다.
 */
export interface NormalizedOrderItem {
  event_type: NormalizedEventType;
  product_order_id: string;
  order_id: string | null;
  channel_product_id: string | null;
  option_id: string | null;
  quantity: number | null;
  remain_quantity: number | null;
  order_status: string | null;
  claim_status: string | null;
  claim_type: string | null;
  /** 수신번호 원문(숫자만). 메모리에서만 쓰고 로그·저장 금지. */
  phone: string | null;
  /** 마스킹 표시용 뒷4자리 */
  phone_last4: string | null;
  ordered_at: string | null;
  product_name: string | null;
}

/** 웹훅 1건을 정규화한 결과 */
export interface NormalizedSolapiEvent {
  /** 제공자 이벤트 ID(있으면). 없으면 웹훅 함수가 본문 SHA-256 을 event_key 로 쓴다. */
  event_key: string | null;
  event_type: NormalizedEventType;
  items: NormalizedOrderItem[];
}

/** ck_webhook_events.payload 에 저장하는 화이트리스트 재구성본 (개인정보 제거) */
export interface StoredWebhookPayload {
  received_from: "solapi";
  event_type: NormalizedEventType;
  items: Array<{
    event_type: NormalizedEventType;
    product_order_id: string | null;
    order_id: string | null;
    channel_product_id: string | null;
    option_id: string | null;
    quantity: number | null;
    remain_quantity: number | null;
    order_status: string | null;
    claim_status: string | null;
    claim_type: string | null;
    ordered_at: string | null;
    phone_last4: string | null;
  }>;
}

/** ck_outbox_claim 이 돌려주는 아웃박스 행 */
export interface OutboxRow {
  id: number;
  order_ref: number;
  kind: "send_code" | "resend";
  dedupe_key: string;
  attempts: number;
  locked_at: string | null;
}

/** ck_outbox_snapshot 이 돌려주는 발송 1건 분량의 문맥 */
export interface OutboxSnapshot {
  ok: boolean;
  reason?: string;
  outbox: OutboxRow & { status: string; next_retry_at: string | null };
  order: {
    id: number;
    product_order_id: string;
    order_id: string | null;
    series_id: string | null;
    quantity: number | null;
    order_status: string | null;
    claim_status: string | null;
    claim_type: string | null;
    fulfillment_status: FulfillmentStatus;
    needs_review_reason: string | null;
    /** PostgREST/JSONB 에서는 "\x..." 16진 문자열로 온다 (phone.ts fromPgBytea 참고) */
    buyer_phone_enc: string | null;
    buyer_phone_last4: string | null;
    phone_purged_at: string | null;
    issued_at: string | null;
    sent_at: string | null;
  };
  codes: Array<{
    code: string;
    draw_count: number;
    seq: number;
    expires_at: string | null;
    revoked: boolean;
    used: number;
    tickets: number;
    revoked_at: string | null;
  }>;
  series: { id: string; vol: number; name: string; short: string } | null;
  settings: {
    talk_id: string | null;
    template_id: string | null;
    sender_number: string | null;
    send_retry_max: number;
    auto_send_on: boolean;
    webhook_mode: string | null;
  };
}
