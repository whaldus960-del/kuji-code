/**
 * ============================================================================
 * 솔라피 커머스 자동화 Outgoing Webhook 어댑터
 *   ★★ 솔라피 답변이 오면 이 파일만 고치면 됩니다 ★★
 * ----------------------------------------------------------------------------
 * 왜 한 곳에 모았나:
 *   솔라피 커머스 자동화의 Outgoing Webhook 은 아직 실제 payload 샘플·서명 방식이
 *   확정되지 않았다(개발 지시서 3번 / 2-3단계 구현메모 §8 #4). 필드명·헤더명을 여기저기
 *   흩어 두면 답변이 왔을 때 고칠 곳이 많아진다 → 이 파일의 세 부분만 맞추면
 *   solapi-webhook/index.ts 와 DB 호출은 그대로 쓸 수 있다.
 *
 *   [1] verifySolapiWebhook()   — 비밀값/서명 검증 (헤더 이름·서명 방식)
 *   [2] normalizeSolapiEvent()  — payload 필드 매핑 (아래 FIELD_CANDIDATES)
 *   [3] detectEventType()       — 이벤트·주문상태 문자열 → 우리 5분류
 *
 * 아직 확정되지 않은 것 (추측하지 않고 후보 목록 + TODO 로 남긴다):
 *   - 최상위 payload 스키마 (data[] / items[] / 단일 객체 …)
 *   - 제공자 이벤트 ID 유무 → 없으면 웹훅 함수가 본문 SHA-256 을 event_key 로 쓴다
 *   - 웹훅 비밀값/서명 헤더 이름·형식(HMAC 인지 단순 공유 비밀값인지)
 *   - 주문 상태·클레임 상태 문자열 표기 (네이버 커머스API 기준 PAYED / CANCEL_DONE …)
 *   - 수신번호가 주문자 번호인지 수령인 번호인지, 안심번호(050) 허용 여부
 *   - 옵션코드(productOrder.optionCode?) 필드명
 * 확인 후 아래 상수만 바꾸고, 실제 샘플 payload 1건으로 웹훅을 다시 테스트한다.
 * ============================================================================
 */

import { hmacSha256Base64, hmacSha256Hex, timingSafeEqual } from "./crypto.ts";
import { last4Of, normalizePhone } from "./phone.ts";
import type {
  NormalizedEventType,
  NormalizedOrderItem,
  NormalizedSolapiEvent,
  StoredWebhookPayload,
} from "./types.ts";

// ---------------------------------------------------------------------------
// [1] 검증 — 확정 전 임시 구현
//   SOLAPI_WEBHOOK_SECRET 이 있으면 아래 중 하나를 통과해야 한다.
//     (a) 공유 비밀값 헤더: 후보 헤더 값 == SOLAPI_WEBHOOK_SECRET
//     (b) HMAC 서명: 후보 서명 헤더 == HMAC-SHA256(SOLAPI_WEBHOOK_SECRET, rawBody)
//          → hex / base64 / "sha256=<hex>" 형식 모두 허용
//   TODO(솔라피 답변): 실제 헤더명·방식을 확인해 VERIFY_HEADERS / 서명 계산을 고친다.
//   비밀값이 설정되어 있지 않으면 "거부"한다(fail closed).
// ---------------------------------------------------------------------------
const SECRET_HEADERS = [
  "x-solapi-webhook-secret",
  "x-webhook-secret",
  "x-solapi-secret",
  "x-solapi-webhook-token",
];

const SIGNATURE_HEADERS = [
  "x-solapi-signature",
  "x-solapi-webhook-signature",
  "x-signature",
  "solapi-signature",
];

export interface VerifyResult {
  ok: boolean;
  mode: string;
  reason?: string;
}

function getHeader(req: Request, names: string[]): { name: string; value: string } | null {
  for (const name of names) {
    const v = req.headers.get(name);
    if (v !== null && v.trim() !== "") return { name, value: v.trim() };
  }
  return null;
}

export async function verifySolapiWebhook(
  req: Request,
  rawBody: string,
  getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k),
): Promise<VerifyResult> {
  const secret = (getEnv("SOLAPI_WEBHOOK_SECRET") ?? "").trim();
  if (!secret) return { ok: false, mode: "none", reason: "secret_not_configured" };

  // (a) 공유 비밀값 헤더
  const hv = getHeader(req, SECRET_HEADERS);
  if (hv) {
    if (timingSafeEqual(hv.value, secret)) return { ok: true, mode: `secret_header:${hv.name}` };
    return { ok: false, mode: `secret_header:${hv.name}`, reason: "secret_mismatch" };
  }

  // (b) HMAC 서명
  const sv = getHeader(req, SIGNATURE_HEADERS);
  if (sv) {
    let given = sv.value.trim();
    if (/^sha256=/i.test(given)) given = given.slice(7).trim();
    const hex = await hmacSha256Hex(secret, rawBody);
    const b64 = await hmacSha256Base64(secret, rawBody);
    if (timingSafeEqual(given.toLowerCase(), hex.toLowerCase())) {
      return { ok: true, mode: `hmac_hex:${sv.name}` };
    }
    if (timingSafeEqual(given, b64)) return { ok: true, mode: `hmac_b64:${sv.name}` };
    return { ok: false, mode: `hmac:${sv.name}`, reason: "signature_mismatch" };
  }

  return { ok: false, mode: "none", reason: "no_secret_header" };
}

/**
 * 선택적 2차 방어: URL 경로 마지막 조각 또는 ?token= 이 SOLAPI_WEBHOOK_PATH_TOKEN 과 같은지.
 * env 가 비어 있으면 검사를 하지 않는다(통과).
 */
export function verifyPathToken(
  req: Request,
  getEnv: (k: string) => string | undefined = (k) => Deno.env.get(k),
): boolean {
  const expected = (getEnv("SOLAPI_WEBHOOK_PATH_TOKEN") ?? "").trim();
  if (!expected) return true;
  let url: URL;
  try {
    url = new URL(req.url);
  } catch {
    return false;
  }
  const q = (url.searchParams.get("token") ?? "").trim();
  const segs = url.pathname.split("/").filter(Boolean);
  const last = segs.length ? decodeURIComponent(segs[segs.length - 1]) : "";
  const given = q || last;
  return given !== "" && timingSafeEqual(given, expected);
}

// ---------------------------------------------------------------------------
// [2] payload 필드 매핑 — 후보 이름을 방어적으로 읽는다
//   네이버 커머스API "상품 주문 정보 구조체"(2.89.0) 필드 이름을 기준으로 한 후보다:
//     productOrder.productOrderId / productId / quantity / productOrderStatus / productName
//     order.orderId / orderDate / ordererTel
//     shippingAddress.tel1
//     currentClaim.claimStatus / claimType   (2026-10-28 변경: data[n].currentClaim)
//     remainQuantity
//   실제 웹훅 payload 가 이 구조와 다르면 FIELD_CANDIDATES 만 고치면 된다.
// ---------------------------------------------------------------------------
type Rec = Record<string, unknown>;

function asRec(v: unknown): Rec | null {
  return v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Rec) : null;
}

function pickStr(...vals: unknown[]): string | null {
  for (const v of vals) {
    if (v === null || v === undefined) continue;
    if (typeof v === "string") {
      const s = v.trim();
      if (s !== "") return s;
    }
    if (typeof v === "number" && Number.isFinite(v)) return String(v);
  }
  return null;
}

function pickInt(...vals: unknown[]): number | null {
  for (const v of vals) {
    if (v === null || v === undefined || v === "") continue;
    const n = Number(v);
    if (Number.isFinite(n)) return Math.trunc(n);
  }
  return null;
}

function pickIso(...vals: unknown[]): string | null {
  const s = pickStr(...vals);
  if (!s) return null;
  return s.slice(0, 64);
}

/** 최상위 이벤트 이름 후보 (지금은 거의 쓰지 않고 detectEventType 에서 참고) */
function topEventName(body: Rec): string | null {
  return pickStr(body.event, body.eventType, body.event_type, body.type, body.hookType);
}

function topEventId(body: Rec): string | null {
  // TODO(솔라피 답변): 제공자 이벤트 ID 필드가 확인되면 여기에 추가한다.
  return pickStr(
    body.eventId,
    body.event_id,
    body.webhookId,
    body.webhook_id,
    body.messageId,
    body.id,
  );
}

/** items 배열 후보 — 없으면 본문 자체를 1건으로 본다 */
function rawItems(body: Rec): Rec[] {
  const keys = ["data", "items", "orders", "orderItems", "payload"];
  for (const k of keys) {
    const v = body[k];
    if (Array.isArray(v)) {
      const arr = v.map(asRec).filter((x): x is Rec => x !== null);
      if (arr.length) return arr;
    }
    const r = asRec(v);
    if (r) return [r];
  }
  return [body];
}

// ---------------------------------------------------------------------------
// [3] 이벤트 종류 판정
//   네이버 커머스API 표기(가정 — 확인 필요):
//     productOrderStatus: PAYED(결제완료) · CANCELED 등
//     claimType: CANCEL · RETURN · EXCHANGE
//     claimStatus: CANCEL_REQUEST · CANCEL_DONE · RETURN_REQUEST · RETURN_DONE …
//   returns/교환은 자동 회수하지 않고 needs_review 로 남긴다(지시서 8번).
// ---------------------------------------------------------------------------
export function detectEventType(
  topEvent: string | null,
  item: Rec,
  orderStatus: string | null,
  claimStatus: string | null,
  claimType: string | null,
): NormalizedEventType {
  const t = `${topEvent ?? ""} ${pickStr(item.eventType, item.event, item.type) ?? ""}`
    .toLowerCase();
  const cs = (claimStatus ?? "").toUpperCase();
  const ct = (claimType ?? "").toUpperCase();

  if (ct === "CANCEL" || /CANCEL/.test(cs) || /cancel/.test(t)) return "claim_cancel";
  if (ct === "RETURN" || /RETURN/.test(cs) || /return/.test(t)) return "claim_return";
  if (ct === "EXCHANGE" || /EXCHANGE/.test(cs) || /exchange/.test(t)) return "claim_exchange";

  const os = (orderStatus ?? "").toUpperCase();
  if (os === "PAYED" || /pay|purchase|paid/.test(t)) return "payment_completed";
  return "other";
}

export function normalizeSolapiEvent(
  body: unknown,
  _rawBody: string,
  _nowIso: string,
): NormalizedSolapiEvent {
  const root = asRec(body) ?? {};
  const evName = topEventName(root);
  const eventId = topEventId(root);
  const items: NormalizedOrderItem[] = [];
  let topType: NormalizedEventType = "other";

  for (const it of rawItems(root)) {
    const productOrder = asRec(it.productOrder) ?? asRec(it.product) ?? asRec(it.productOrderInfo) ?? it;
    const order = asRec(it.order) ?? asRec(it.orderInfo) ?? it;
    const shipping =
      asRec(it.shippingAddress) ?? asRec(order.shippingAddress) ?? asRec(it.delivery) ?? {};
    const claim =
      asRec(it.currentClaim) ?? asRec(productOrder.currentClaim) ?? asRec(it.claim) ?? {};

    const product_order_id = pickStr(
      productOrder.productOrderId,
      productOrder.product_order_id,
      it.productOrderId,
      it.product_order_id,
      it.productOrderNo,
    ) ?? "";

    const order_id = pickStr(order.orderId, order.order_id, it.orderId, it.order_id);
    const channel_product_id = pickStr(
      productOrder.productId,
      productOrder.product_id,
      it.productId,
      it.channelProductId,
      it.channel_product_id,
    );
    // TODO(솔라피 답변): 옵션 코드 필드명 확인 (productOrder.optionCode? productOption?.optionId?)
    const option_id = pickStr(
      productOrder.optionCode,
      productOrder.optionId,
      productOrder.option_id,
      it.optionCode,
      it.optionId,
      it.option_id,
    );
    const quantity = pickInt(productOrder.quantity, it.quantity);
    const remain_quantity = pickInt(
      productOrder.remainQuantity,
      it.remainQuantity,
      it.remain_quantity,
    );
    const order_status = pickStr(
      productOrder.productOrderStatus,
      it.productOrderStatus,
      it.orderStatus,
      it.order_status,
      order.orderStatus,
    );
    const claim_status = pickStr(claim.claimStatus, it.claimStatus, it.claim_status);
    const claim_type = pickStr(claim.claimType, it.claimType, it.claim_type);

    // 수신번호: 수령인(shippingAddress.tel1) 우선, 없으면 주문자(ordererTel).
    // TODO(솔라피 답변): 어느 번호로 보내야 하는지(주문자/수령인)·안심번호 여부 확인.
    const rawPhone = pickStr(
      shipping.tel1,
      shipping.tel2,
      order.shippingTel,
      order.ordererTel,
      order.ordererPhoneNumber,
      it.tel,
      it.phone,
      it.buyerPhone,
    );
    const phone = normalizePhone(rawPhone);

    const ordered_at = pickIso(
      order.orderDate,
      order.orderDateTime,
      it.orderDate,
      it.orderedAt,
      it.ordered_at,
      it.orderDateTime,
    );
    const product_name = pickStr(productOrder.productName, it.productName);

    const event_type = detectEventType(evName, it, order_status, claim_status, claim_type);
    if (topType === "other" && event_type !== "other") topType = event_type;

    items.push({
      event_type,
      product_order_id,
      order_id,
      channel_product_id,
      option_id,
      quantity,
      remain_quantity,
      order_status,
      claim_status,
      claim_type,
      phone,
      phone_last4: last4Of(phone),
      ordered_at,
      product_name,
    });
  }

  const event_type: NormalizedEventType =
    topType !== "other" ? topType : detectEventType(evName, root, null, null, null);

  return { event_key: eventId, event_type, items };
}

/**
 * DB(ck_webhook_events.payload)에 저장할 화이트리스트 재구성본.
 * 버리는 것: 전화번호 원문·주문자명·수령인명·주소·배송메모·이메일·결제수단.
 */
export function toStoredPayload(evt: NormalizedSolapiEvent): StoredWebhookPayload {
  return {
    received_from: "solapi",
    event_type: evt.event_type,
    items: evt.items.map((it) => ({
      event_type: it.event_type,
      product_order_id: it.product_order_id || null,
      order_id: it.order_id,
      channel_product_id: it.channel_product_id,
      option_id: it.option_id,
      quantity: it.quantity,
      remain_quantity: it.remain_quantity,
      order_status: it.order_status,
      claim_status: it.claim_status,
      claim_type: it.claim_type,
      ordered_at: it.ordered_at,
      phone_last4: it.phone_last4,
    })),
  };
}
