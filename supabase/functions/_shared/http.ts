/** 포코코드 주문 자동화 — Edge Function 응답 도우미 */

export function httpJson(body: unknown, status = 200, extraHeaders: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...extraHeaders,
    },
  });
}

export function methodNotAllowed(): Response {
  return httpJson({ ok: false, error: "method_not_allowed" }, 405, { Allow: "POST" });
}
