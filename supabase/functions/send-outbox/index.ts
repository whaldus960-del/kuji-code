/**
 * ============================================================================
 * 포코코드 — 발송 워커 Edge Function (6단계)
 *   POST /functions/v1/send-outbox  (verify_jwt = false — config.toml)
 * ----------------------------------------------------------------------------
 * 호출 경로
 *   · pg_cron + pg_net 이 1분마다 호출 (migrations/2026-12-17-order-automation-03-cron.sql)
 *   · 수동 호출: curl -X POST .../functions/v1/send-outbox -H "x-cron-secret: <CRON_SECRET>"
 *     (Authorization: Bearer <CRON_SECRET> 도 허용. CRON_SECRET 은 Edge Function 시크릿에만)
 *
 * 하는 일 (아웃박스 1행 = 주문 1건 발송 시도)
 *   1) ck_outbox_claim 으로 대기 행을 잠금(claim) — FOR UPDATE SKIP LOCKED
 *   2) ck_outbox_snapshot 으로 주문·코드·시리즈·설정을 읽는다
 *   3) 자동 발송 행(send_code)은 ck_auto_send_on(시리즈) 이 false 면 보내지 않고
 *      잠금 해제(10분 뒤 재확인). 수동 재발송 행(resend)은 스위치와 무관하게 보낸다.
 *   4) 발송 직전 상태 재확인 — 취소된 주문·무효화된 코드·번호 없음이면 발송하지 않음
 *   5) 수신번호 복호화(AES-GCM) → NSA 메시지 조립 → sendSmartAlert (disableSms:true 고정)
 *   6) 성공: ck_outbox_success → ck_message_logs(sent) · ck_outbox done · 주문 sent
 *      실패: ck_outbox_fail    → ck_message_logs(failed) · next_retry_at(1→5→15→60분)
 *            · 재시도 한도(send_retry_max) 초과 시 failed · 주문 send_failed
 *
 * 시크릿 (Supabase Edge Function Secrets)
 *   CRON_SECRET            : 이 함수 호출 인증(필수 — 없으면 503)
 *   SOLAPI_API_KEY / SOLAPI_API_SECRET : 솔라피 API 키
 *   SOLAPI_DRY_RUN         : "1" 이면 실제 발송 없이 성공 기록만(테스트 주문 검증용)
 *   PHONE_ENC_KEY          : 수신번호 복호화 키
 *   SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY : Supabase 자동 주입
 *
 * ※ 평문 전화번호·코드 전문은 로그에 남기지 않는다(뒷4자리·코드 앞뒤만).
 * ============================================================================
 */

import { httpJson, methodNotAllowed } from "../_shared/http.ts";
import { timingSafeEqual } from "../_shared/crypto.ts";
import { decryptPhone, fromPgBytea } from "../_shared/phone.ts";
import { buildNsaButtons, buildNsaVariables } from "../_shared/message.ts";
import { sendSmartAlert } from "../_shared/solapi.ts";
import { rpc, sanitizeErrorText } from "../_shared/supabase.ts";
import type { OutboxSnapshot } from "../_shared/types.ts";

const env = (k: string) => Deno.env.get(k);
/** 뽑기 페이지 링크 — NSA 템플릿에는 이 주소를 버튼(웹링크)으로 넣는다. 본문에는 '/' 가 못 들어간다. */
const POKO_APP_URL = "https://code.pokokuji.kr";

type Outcome = "sent" | "failed" | "skipped";

interface RowResult {
  outbox_id: number;
  order_ref?: number;
  outcome: Outcome;
  reason?: string;
  error_code?: string | null;
  attempts?: number | null;
  status?: string | null;
  provider_message_id?: string | null;
}

function verifyCronSecret(req: Request): { ok: boolean; configured: boolean } {
  const secret = (env("CRON_SECRET") ?? "").trim();
  if (!secret) return { ok: false, configured: false };
  const h = (req.headers.get("x-cron-secret") ?? "").trim();
  if (h && timingSafeEqual(h, secret)) return { ok: true, configured: true };
  const auth = req.headers.get("authorization") ?? "";
  if (/^Bearer\s+/i.test(auth)) {
    const token = auth.replace(/^Bearer\s+/i, "").trim();
    if (token && timingSafeEqual(token, secret)) return { ok: true, configured: true };
  }
  return { ok: false, configured: true };
}

function maskCode(code: string): string {
  // 로그에는 앞 5·뒤 4 만 (예: POKO-****-CD34)
  const s = String(code ?? "");
  if (s.length <= 9) return "****";
  return s.slice(0, 5) + "****" + s.slice(-4);
}

async function callRpcSafe(fn: string, args: Record<string, unknown>): Promise<void> {
  try {
    await rpc(fn, args);
  } catch (e) {
    console.error(`[outbox] rpc ${fn} failed: ${sanitizeErrorText(e)}`);
  }
}

async function processRow(outboxId: number): Promise<RowResult> {
  let snap: OutboxSnapshot;
  try {
    snap = await rpc<OutboxSnapshot>("ck_outbox_snapshot", { p_outbox_id: outboxId });
  } catch (e) {
    console.error(`[outbox] snapshot_failed id=${outboxId} ${sanitizeErrorText(e)}`);
    return { outbox_id: outboxId, outcome: "skipped", reason: "snapshot_failed" };
  }
  if (!snap || snap.ok !== true) {
    await callRpcSafe("ck_outbox_abort", {
      p_outbox_id: outboxId,
      p_reason: snap?.reason ?? "no_snapshot",
      p_order_review: false,
      p_outbox_status: "done",
    });
    return { outbox_id: outboxId, outcome: "skipped", reason: snap?.reason ?? "no_snapshot" };
  }

  const { outbox, order, codes, series, settings } = snap;
  const kind = outbox.kind;

  // 1) 자동 발송 스위치 — 자동 행(send_code)에만 적용. 수동 재발송(resend)은 항상 보낸다.
  if (kind === "send_code" && !settings.auto_send_on) {
    await callRpcSafe("ck_outbox_release", { p_outbox_id: outboxId, p_delay_seconds: 600 });
    return { outbox_id: outboxId, order_ref: order.id, outcome: "skipped", reason: "auto_send_off" };
  }

  // 2) 발송 직전 주문 상태 재확인 — 취소된 주문에는 보내지 않는다(지시서 8번)
  if (order.fulfillment_status === "cancelled") {
    await callRpcSafe("ck_outbox_abort", {
      p_outbox_id: outboxId,
      p_reason: "order_cancelled",
      p_order_review: false,
      p_outbox_status: "done",
    });
    return { outbox_id: outboxId, order_ref: order.id, outcome: "skipped", reason: "order_cancelled" };
  }

  const activeCodes = (codes ?? []).filter((c) => !c.revoked && c.revoked_at === null);
  if (activeCodes.length === 0) {
    await callRpcSafe("ck_outbox_abort", {
      p_outbox_id: outboxId,
      p_reason: "no_codes",
      p_order_review: false,
      p_outbox_status: "done",
    });
    return { outbox_id: outboxId, order_ref: order.id, outcome: "skipped", reason: "no_codes" };
  }

  // 3) 수신번호 복호화 — 없거나 파기됐으면 사람이 처리할 검토 대상
  if (!order.buyer_phone_enc || order.phone_purged_at) {
    await callRpcSafe("ck_outbox_abort", {
      p_outbox_id: outboxId,
      p_reason: "no_phone",
      p_order_review: true,
      p_outbox_status: "failed",
    });
    return { outbox_id: outboxId, order_ref: order.id, outcome: "skipped", reason: "no_phone" };
  }

  let to: string;
  try {
    const blob = fromPgBytea(order.buyer_phone_enc);
    if (!blob) throw new Error("phone_blob_invalid");
    to = await decryptPhone(blob);
  } catch {
    await callRpcSafe("ck_outbox_abort", {
      p_outbox_id: outboxId,
      p_reason: "phone_decrypt_failed",
      p_order_review: true,
      p_outbox_status: "failed",
    });
    console.error(`[outbox] decrypt_failed id=${outboxId} last4=${order.buyer_phone_last4 ?? "----"}`);
    return { outbox_id: outboxId, outcome: "skipped", reason: "phone_decrypt_failed" };
  }

  // 4) 설정 확인 — 톡톡 ID·템플릿 ID 가 아직 없으면 시도 횟수를 늘리지 않고 나중에 다시 본다
  if (!settings.talk_id || !settings.template_id) {
    await callRpcSafe("ck_outbox_release", { p_outbox_id: outboxId, p_delay_seconds: 600 });
    return { outbox_id: outboxId, order_ref: order.id, outcome: "skipped", reason: "missing_template_config" };
  }

  // 5) 메시지 조립 — 사용기한은 가장 이른 값(한 주문 코드는 같은 기한)
  const totalDraws = activeCodes.reduce((a, c) => a + Number(c.draw_count || 0), 0);
  const expiresList = activeCodes
    .map((c) => c.expires_at)
    .filter((x): x is string => !!x)
    .sort();
  const expiresAt = expiresList.length ? expiresList[0] : null;

  const variables = buildNsaVariables({
    series: series
      ? { id: series.id, vol: Number(series.vol), name: series.name, short: series.short }
      : order.series_id
        ? { id: order.series_id, vol: 0, short: order.series_id }
        : null,
    quantity: order.quantity,
    totalDraws,
    codes: activeCodes.map((c) => ({
      code: c.code,
      draw_count: Number(c.draw_count),
      expires_at: c.expires_at,
    })),
    expiresAt,
    linkUrl: POKO_APP_URL,
    orderId: order.order_id,
  });
  const buttons = buildNsaButtons(POKO_APP_URL);

  const result = await sendSmartAlert({
    to,
    talkId: settings.talk_id,
    templateId: settings.template_id,
    variables,
    buttons,
    from: settings.sender_number,
    apiKey: env("SOLAPI_API_KEY") ?? "",
    apiSecret: env("SOLAPI_API_SECRET") ?? "",
    dryRun: env("SOLAPI_DRY_RUN") === "1",
  });

  if (result.ok) {
    try {
      await rpc("ck_outbox_success", {
        p_outbox_id: outboxId,
        p_provider_message_id: result.providerMessageId,
        p_template_id: settings.template_id,
      });
    } catch (e) {
      // 발송은 됐는데 기록 갱신 실패 — 잠금이 풀리면 재시도되어 중복 발송될 수 있다.
      // ck_message_logs(order_ref,dedupe_key) 유니크가 남지만, 여기서는 로그만 남긴다.
      console.error(`[outbox] success_record_failed id=${outboxId} ${sanitizeErrorText(e)}`);
    }
    console.log(
      `[outbox] sent id=${outboxId} kind=${kind} order_ref=${order.id} codes=${activeCodes.map((c) => maskCode(c.code)).join(",")} last4=${order.buyer_phone_last4 ?? "----"} dry=${env("SOLAPI_DRY_RUN") === "1"}`,
    );
    return {
      outbox_id: outboxId,
      order_ref: order.id,
      outcome: "sent",
      provider_message_id: result.providerMessageId,
    };
  }

  // 실패 기록. 결과 불명(타임아웃)·설정 오류는 자동 재시도하지 않는다(p_no_retry).
  const noRetry = result.noRetry === true || result.errorCode === "missing_api_key";
  let failRes: { status?: string; attempts?: number; retry_max?: number } | null = null;
  try {
    failRes = await rpc("ck_outbox_fail", {
      p_outbox_id: outboxId,
      p_error_code: result.errorCode ?? "send_failed",
      p_error_message: result.errorMessage ?? "발송 실패",
      p_no_retry: noRetry,
    });
  } catch (e) {
    console.error(`[outbox] fail_record_failed id=${outboxId} ${sanitizeErrorText(e)}`);
  }
  console.warn(
    `[outbox] failed id=${outboxId} kind=${kind} order_ref=${order.id} error=${result.errorCode ?? "send_failed"} attempts=${failRes?.attempts ?? "?"} status=${failRes?.status ?? "?"}`,
  );
  return {
    outbox_id: outboxId,
    order_ref: order.id,
    outcome: "failed",
    error_code: result.errorCode ?? "send_failed",
    attempts: failRes?.attempts ?? null,
    status: failRes?.status ?? null,
  };
}

Deno.serve(async (req: Request): Promise<Response> => {
  const t0 = Date.now();
  if (req.method !== "POST") return methodNotAllowed();

  const auth = verifyCronSecret(req);
  if (!auth.ok) {
    if (!auth.configured) {
      console.error("[outbox] CRON_SECRET not configured");
      return httpJson({ ok: false, error: "cron_secret_not_configured" }, 503);
    }
    return httpJson({ ok: false, error: "unauthorized" }, 401);
  }

  // 선택 본문 { limit?: 1..50 } (비어 있어도 됨)
  let limit = 10;
  try {
    const txt = await req.text();
    if (txt) {
      const j = JSON.parse(txt) as { limit?: number };
      const n = Number(j?.limit);
      if (Number.isFinite(n)) limit = Math.min(50, Math.max(1, Math.trunc(n)));
    }
  } catch {
    /* 본문 파싱 실패는 기본값 사용 */
  }

  let claimed: { ok?: boolean; rows?: Array<{ id: number }> } | null = null;
  try {
    claimed = await rpc("ck_outbox_claim", { p_limit: limit, p_lock_seconds: 180 });
  } catch (e) {
    console.error(`[outbox] claim_failed ${sanitizeErrorText(e)}`);
    return httpJson({ ok: false, error: "claim_failed" }, 500);
  }
  const rows = Array.isArray(claimed?.rows) ? claimed!.rows! : [];
  const results: RowResult[] = [];
  for (const r of rows) {
    try {
      results.push(await processRow(Number(r.id)));
    } catch (e) {
      console.error(`[outbox] row_crashed id=${r.id} ${sanitizeErrorText(e)}`);
      results.push({ outbox_id: Number(r.id), outcome: "failed", reason: "unexpected_error" });
    }
  }

  const sent = results.filter((x) => x.outcome === "sent").length;
  const failed = results.filter((x) => x.outcome === "failed").length;
  const skipped = results.filter((x) => x.outcome === "skipped").length;
  console.log(`[outbox] done claimed=${rows.length} sent=${sent} failed=${failed} skipped=${skipped} ms=${Date.now() - t0}`);

  return httpJson({
    ok: true,
    claimed: rows.length,
    sent,
    failed,
    skipped,
    results: results.map((r) => ({
      outbox_id: r.outbox_id,
      order_ref: r.order_ref ?? null,
      outcome: r.outcome,
      reason: r.reason ?? null,
      error_code: r.error_code ?? null,
      attempts: r.attempts ?? null,
      status: r.status ?? null,
      provider_message_id: r.provider_message_id ?? null,
    })),
  });
});
