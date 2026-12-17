/**
 * ============================================================================
 * 포코코드 — 솔라피 Outgoing Webhook 수신 Edge Function (4단계)
 *   POST /functions/v1/solapi-webhook  (verify_jwt = false — config.toml)
 * ----------------------------------------------------------------------------
 * 하는 일
 *   1) 비밀값/서명 검증 → 실패하면 아무것도 처리하지 않고 401 (ck_webhook_events 에 rejected 기록만)
 *   2) ck_webhook_events 에 멱등 저장(unique(provider,event_key)) — payload 는 개인정보 제거본만
 *   3) 정규화 이벤트로 DB 함수 호출
 *        ck_order_upsert  — 주문 기록(멱등)
 *        ck_order_issue   — 결제완료(PAYED)일 때만. 매핑·재고 규칙은 SQL 함수가 담당
 *        ck_order_cancel  — 취소 완료 클레임. 사용된 코드·부분 취소는 SQL 이 needs_review 로 남김
 *        ck_order_mark    — 반품·교환은 자동 회수하지 않고 needs_review
 *   4) 빠르게 200 응답. **이 함수는 발송하지 않는다** — 발송은 send-outbox 워커가
 *      ck_outbox 를 꺼내 ck_auto_send_on() 을 확인한 뒤 한다.
 *
 * 그림자 모드 (ck_settings.webhook_mode = 'shadow', 기본값)
 *   · 수신 기록 + ck_order_upsert(주문 감지)까지만 하고 발급·취소·발송은 하지 않는다.
 *   · 그림자 모드에서 실제 채널상품번호·상태 문자열을 확인한 뒤 live 로 바꾼다(관리자 화면).
 *
 * 시크릿 (Supabase Edge Function Secrets — 값은 코드·저장소에 두지 않는다)
 *   SOLAPI_WEBHOOK_SECRET      : 웹훅 비밀값/서명 키 (필수 — 없으면 전부 거부)
 *   SOLAPI_WEBHOOK_PATH_TOKEN  : (선택) URL 경로/쿼리의 추측 불가 토큰
 *   PHONE_ENC_KEY              : 수신번호 AES-256-GCM 키 (phone.ts 참고)
 *   SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY : Supabase 자동 주입
 *
 * ※ 솔라피의 실제 헤더·서명 방식과 payload 필드명은 아직 확정되지 않았다.
 *   그 두 가지는 _shared/solapi-adapter.ts 한 곳에만 모아 두었다 —
 *   "솔라피 답변이 오면 그 파일만 고치면 됩니다".
 * ============================================================================
 */

import {
  normalizeSolapiEvent,
  toStoredPayload,
  verifyPathToken,
  verifySolapiWebhook,
} from "../_shared/solapi-adapter.ts";
import { httpJson, methodNotAllowed } from "../_shared/http.ts";
import { sha256Hex } from "../_shared/crypto.ts";
import { encryptPhone, last4Of, normalizePhone, toPgBytea } from "../_shared/phone.ts";
import {
  getRows,
  insertRows,
  patchRows,
  rpc,
  safeSetting,
  sanitizeErrorText,
  SbError,
} from "../_shared/supabase.ts";
import type { NormalizedOrderItem } from "../_shared/types.ts";

const env = (k: string) => Deno.env.get(k);

interface ClaimResult {
  duplicate: boolean;
  id?: number;
  inProgress?: boolean;
}

/** ck_webhook_events 에 멱등 저장. 이미 처리된 행이면 duplicate=true. */
async function claimEventRow(
  eventKey: string,
  eventType: string,
  storedPayload: unknown,
  bodyHash: string,
): Promise<ClaimResult> {
  const inserted = await insertRows<{ id: number }>(
    "ck_webhook_events",
    {
      provider: "solapi",
      event_key: eventKey,
      event_type: eventType,
      signature_ok: true,
      payload: storedPayload,
      payload_sha256: bodyHash,
      process_status: "received",
    },
    {
      onConflict: "provider,event_key",
      ignoreDuplicates: true,
      select: "id,process_status,received_at",
    },
  );
  if (inserted && inserted.length > 0) return { duplicate: false, id: Number(inserted[0].id) };

  // 이미 같은 event_key 가 있다 → 상태 확인
  const existing = await getRows<{
    id: number;
    process_status: string;
    received_at: string;
  }>(
    "ck_webhook_events",
    `provider=eq.solapi&event_key=eq.${encodeURIComponent(eventKey)}&select=id,process_status,received_at`,
  );
  if (!existing.length) throw new Error("webhook_event_row_missing_after_conflict");
  const row = existing[0];

  if (row.process_status === "done" || row.process_status === "ignored" || row.process_status === "rejected") {
    return { duplicate: true };
  }
  // error 로 끝난 행, 또는 60초 넘게 received 로 멈춘 행은 재전송으로 보고 다시 처리한다.
  const ageMs = Date.now() - new Date(row.received_at).getTime();
  if (row.process_status !== "error" && ageMs < 60_000) return { duplicate: true, inProgress: true };

  const claimed = await patchRows<{ id: number }>(
    "ck_webhook_events",
    `id=eq.${row.id}&process_status=in.(received,error)`,
    {
      process_status: "received",
      error: null,
      processed_at: null,
      received_at: new Date().toISOString(),
      event_type: eventType,
      payload: storedPayload,
      payload_sha256: bodyHash,
      signature_ok: true,
    },
  );
  if (!claimed || !claimed.length) return { duplicate: true, inProgress: true };
  return { duplicate: false, id: row.id };
}

async function recordRejected(bodyHash: string, reason: string): Promise<void> {
  try {
    await insertRows(
      "ck_webhook_events",
      {
        provider: "solapi",
        event_key: "rej:" + bodyHash,
        event_type: null,
        signature_ok: false,
        payload: {},
        payload_sha256: bodyHash,
        process_status: "rejected",
        error: sanitizeErrorText(reason, 100),
      },
      { onConflict: "provider,event_key", ignoreDuplicates: true },
    );
  } catch (e) {
    console.error("[webhook] reject_record_failed", sanitizeErrorText(e));
  }
}

/** 취소 요청 단계(REQUEST)는 아직 취소 완료가 아니므로 자동 회수하지 않는다.
 *  TODO(솔라피 답변): claimStatus 문자열 표기가 확정되면 이 판정만 고친다. */
function isClaimRequestOnly(claimStatus: string | null): boolean {
  return !!claimStatus && /REQUEST/i.test(claimStatus) && !/DONE|COMPLETE|CANCELED|CANCELLED/i.test(claimStatus);
}

/** 부분 취소 신호(0 < 남은수량 < 주문수량)만 p_remain_quantity 로 넘긴다.
 *  전체 취소에서 remainQuantity=0 이 오면 02 SQL 이 "0 < quantity → 부분취소" 로 오해하지 않게 null 로 보낸다. */
function partialRemainQuantity(item: NormalizedOrderItem): number | null {
  if (item.remain_quantity === null || item.quantity === null) return null;
  if (item.remain_quantity <= 0 || item.remain_quantity >= item.quantity) return null;
  return item.remain_quantity;
}

async function processItem(
  item: NormalizedOrderItem,
  eventKey: string,
  live: boolean,
): Promise<{ processed: boolean; shadow: boolean; ignored: boolean }> {
  // 상품주문번호가 없으면 주문을 만들 수 없다 → 오류로 남긴다
  if (!item.product_order_id) throw new Error("missing_product_order_id");

  // 수신번호 암호화 (메모리에서만 평문 사용)
  const phone = normalizePhone(item.phone);
  let phoneEnc: string | null = null;
  if (phone) {
    try {
      phoneEnc = toPgBytea(await encryptPhone(phone));
    } catch (e) {
      // 키 미설정 등 — 주문 기록은 계속 남기되 오류로 표시(전화번호 원문은 남기지 않는다)
      console.error("[webhook] phone_encrypt_failed", sanitizeErrorText(e, 80));
      throw new Error("phone_encrypt_failed");
    }
  }
  const phoneLast4 = item.phone_last4 ?? last4Of(phone);

  const up = await rpc<{
    ok: boolean;
    reason?: string;
    order_ref?: number;
    is_new?: boolean;
    fulfillment_status?: string;
  }>("ck_order_upsert", {
    p_product_order_id: item.product_order_id,
    p_order_id: item.order_id,
    p_channel_product_id: item.channel_product_id,
    p_option_id: item.option_id,
    p_quantity: item.quantity,
    p_order_status: item.order_status,
    p_claim_status: item.claim_status,
    p_claim_type: item.claim_type,
    // 구매자 이름·주소 등은 저장하지 않는다(지시서 10번·계획서 4-4)
    p_buyer_name: null,
    p_phone_enc: phoneEnc,
    p_phone_last4: phoneLast4,
    p_event_key: eventKey,
  });

  if (!up || up.ok !== true) throw new Error(`order_upsert_failed:${up?.reason ?? "unknown"}`);
  const orderRef = Number(up.order_ref);

  // 그림자 모드 — 주문 감지 기록까지만. 발급·취소·발송 없음.
  if (!live) return { processed: false, shadow: true, ignored: false };

  if (item.event_type === "payment_completed") {
    // 결제완료 주문만 발급. 매핑·조합·재고 실패는 SQL 이 needs_review 로 남긴다.
    // 발급 직후 항상 send_pending + 아웃박스 1행 → 발송은 워커가 auto_send_on 을 보고 결정.
    const iss = await rpc<{ ok: boolean; reason?: string; idempotent?: boolean }>(
      "ck_order_issue",
      { p_order_ref: orderRef },
    );
    if (!iss || (iss.ok !== true && iss.reason === "no_order")) {
      throw new Error("order_issue_no_order");
    }
    return { processed: true, shadow: false, ignored: false };
  }

  if (item.event_type === "claim_cancel") {
    if (isClaimRequestOnly(item.claim_status)) {
      // 취소 '요청' 단계 — 아직 회수하지 않는다(주문 행의 claim_status 는 위에서 갱신됨)
      return { processed: true, shadow: false, ignored: false };
    }
    const c = await rpc<{ ok: boolean; reason?: string }>("ck_order_cancel", {
      p_order_ref: orderRef,
      p_claim_status: item.claim_status,
      p_claim_type: item.claim_type,
      p_remain_quantity: partialRemainQuantity(item),
    });
    if (!c || (c.ok !== true && c.reason === "no_order")) {
      throw new Error("order_cancel_no_order");
    }
    return { processed: true, shadow: false, ignored: false };
  }

  if (item.event_type === "claim_return" || item.event_type === "claim_exchange") {
    // 반품·교환은 자동 회수하지 않고 검토 대상으로 남긴다(지시서 8번).
    if (up.fulfillment_status !== "cancelled") {
      const codes = await getRows<{ id: number }>(
        "ck_order_codes",
        `order_ref=eq.${orderRef}&select=id&limit=1`,
      );
      if (codes.length > 0) {
        await rpc("ck_order_mark", {
          p_order_ref: orderRef,
          p_status: "needs_review",
          p_reason: item.event_type,
          p_error: `claim: ${item.event_type}`,
        });
      }
    }
    return { processed: true, shadow: false, ignored: false };
  }

  return { processed: false, shadow: false, ignored: true };
}

Deno.serve(async (req: Request): Promise<Response> => {
  const t0 = Date.now();
  if (req.method !== "POST") return methodNotAllowed();

  // 선택적 경로 토큰(설정했을 때만) — 추측 불가 URL 을 웹훅 주소로 둔 경우
  if (!verifyPathToken(req, env)) {
    return httpJson({ ok: false, error: "not_found" }, 404);
  }

  const rawBody = await req.text();
  const bodyHash = await sha256Hex(rawBody);

  // 1) 비밀값/서명 검증 — 실패하면 처리하지 않는다(401). payload 는 저장하지 않고 해시만 남긴다.
  const verdict = await verifySolapiWebhook(req, rawBody, env);
  if (!verdict.ok) {
    await recordRejected(bodyHash, `verify_failed:${verdict.reason ?? verdict.mode}`);
    console.warn(`[webhook] rejected reason=${verdict.reason ?? verdict.mode} hash=${bodyHash.slice(0, 12)}`);
    return httpJson({ ok: false, error: "unauthorized" }, 401);
  }

  // 2) JSON 파싱
  let body: unknown;
  try {
    body = JSON.parse(rawBody);
  } catch {
    try {
      await insertRows(
        "ck_webhook_events",
        {
          provider: "solapi",
          event_key: "sha:" + bodyHash,
          signature_ok: true,
          payload: {},
          payload_sha256: bodyHash,
          process_status: "error",
          error: "bad_json",
          processed_at: new Date().toISOString(),
        },
        { onConflict: "provider,event_key", ignoreDuplicates: true },
      );
    } catch (e) {
      console.error("[webhook] bad_json_record_failed", sanitizeErrorText(e));
    }
    return httpJson({ ok: false, error: "bad_json" }, 400);
  }

  // 3) 정규화 (필드 매핑은 _shared/solapi-adapter.ts 한 곳에만 있다)
  const evt = normalizeSolapiEvent(body, rawBody, new Date().toISOString());
  const eventKey = evt.event_key
    ? `id:${String(evt.event_key).slice(0, 180)}`
    : `sha:${bodyHash}`;
  const stored = toStoredPayload(evt);

  // 4) 멱등 저장
  let claim: ClaimResult;
  try {
    claim = await claimEventRow(eventKey, evt.event_type, stored, bodyHash);
  } catch (e) {
    console.error("[webhook] claim_failed", sanitizeErrorText(e));
    return httpJson({ ok: false, error: "storage_error" }, 500);
  }
  if (claim.duplicate) {
    console.log(`[webhook] duplicate key=${eventKey.slice(0, 24)} in_progress=${!!claim.inProgress}`);
    return httpJson({ ok: true, duplicated: true }, 200);
  }

  // 5) 웹훅 모드 — 기본은 shadow(발급·발송 없음). 설정을 못 읽어도 shadow 로 안전하게.
  const mode = ((await safeSetting("webhook_mode")) ?? "shadow").toLowerCase();
  const live = mode === "live";

  let processed = 0;
  let shadow = 0;
  let ignored = 0;
  let retryableError = false;
  const errors: string[] = [];

  for (const item of evt.items) {
    try {
      const r = await processItem(item, eventKey, live);
      if (r.processed) processed++;
      if (r.shadow) shadow++;
      if (r.ignored) ignored++;
    } catch (e) {
      const msg = sanitizeErrorText(e, 180);
      errors.push(msg);
      if (e instanceof SbError && e.retryable) retryableError = true;
      // 전화번호·payload 원문은 로그에 남기지 않는다
      console.error(`[webhook] item_error type=${item.event_type} msg=${msg}`);
    }
  }

  const status = errors.length > 0 ? "error" : processed + shadow > 0 ? "done" : "ignored";
  try {
    await patchRows("ck_webhook_events", `id=eq.${claim.id}`, {
      processed_at: new Date().toISOString(),
      process_status: status,
      error: errors.length ? sanitizeErrorText(errors.slice(0, 5).join("; "), 500) : null,
    });
  } catch (e) {
    console.error("[webhook] event_status_update_failed", sanitizeErrorText(e));
  }

  console.log(
    `[webhook] done mode=${mode} items=${evt.items.length} processed=${processed} shadow=${shadow} ignored=${ignored} errors=${errors.length} ms=${Date.now() - t0}`,
  );

  if (retryableError) {
    // 일시 오류(DB 5xx·네트워크)만 500 → 솔라피 재전송을 유도. error 행은 재처리 가능.
    return httpJson({ ok: false, error: "temporary_failure", retryable: true }, 500);
  }
  return httpJson({ ok: true, mode, processed, shadow, ignored, errors: errors.length }, 200);
});
