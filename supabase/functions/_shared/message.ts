/**
 * 포코코드 주문 자동화 — 네이버 스마트알림(NSA) 메시지 조립
 *
 * ★ 템플릿 변수명은 아직 확정되지 않았다(솔라피·네이버 템플릿 검수 후 확정).
 *   변수 이름표는 아래 NSA_VAR_KEYS 한 곳에만 둔다 — 템플릿이 승인되면 여기만 고치면 된다.
 *
 * ── NSA 템플릿 제약 (솔라피/네이버 톡톡 가이드, 2단계 계획서 0-2) ──────────────
 *   · 템플릿 본문 1,000자 이내
 *   · 본문에 "/" (슬래시) 입력 불가 → 주소는 본문이 아니라 버튼(웹링크)으로 보낸다.
 *     (그래서 사용기한 날짜도 "2026.12.20 14:05" 처럼 점(.)으로 쓴다)
 *   · 버튼은 웹링크 1개만 등록 가능
 *   · 변수는 `#{변수명}` 형태로 치환 — variables 객체의 키가 `#{변수명}` 이다
 *   · 대체문자 발송은 쓰지 않는다: naverOptions.disableSms = true 고정(국외 IP 차단)
 *
 * ── 메시지에 들어가야 하는 7요소 (지시서 7번) ───────────────────────────────
 *   1) 포코코드 주문 감사 인사
 *   2) 시리즈명
 *   3) 총 뽑기 횟수
 *   4) 코드 목록
 *   5) 사용기한 (한국 시간 기준 날짜·시각)
 *   6) 뽑기 페이지 링크 https://code.pokokuji.kr  → 버튼(웹링크)
 *   7) 코드 사용 후 취소·환불 제한 안내
 *      "코드를 사용해 티켓을 열면 상품이 확정되어 단순 변심 취소·환불이 제한됩니다."
 *      (문구 정책 3종은 2026-12-17 승인 — 템플릿 등록 시 이 문장을 본문에 넣는다)
 *
 * 템플릿 본문 예시(관리자가 네이버 템플릿 등록 화면에 넣을 초안 — 검수 필요):
 *   포코코드 주문 감사합니다. 교환코드가 도착했어요.
 *   #{시리즈}
 *   총 #{총횟수}
 *   코드
 *   #{코드}
 *   사용기한 #{사용기한}
 *   코드를 사용해 티켓을 열면 상품이 확정되어 단순 변심 취소·환불이 제한됩니다.
 *   (상품 하자·오배송은 법정 기준에 따라 교환·환불)
 *   ↓ 버튼(웹링크 1개): "코드 입력하러 가기" → https://code.pokokuji.kr
 */

export interface NsaMessageCode {
  code: string;
  draw_count: number;
  expires_at?: string | null;
}

export interface NsaMessageInput {
  series: { id: string; vol: number; name?: string | null; short?: string | null } | null;
  quantity: number | null;
  totalDraws: number;
  codes: NsaMessageCode[];
  /** 코드 사용기한(ISO). 한 주문의 코드는 같은 기한이지만, 방어적으로 가장 이른 값을 쓴다 */
  expiresAt: string | null;
  linkUrl: string;
  orderId?: string | null;
}

/** ★ 확정 후 이 이름표만 고친다 (지금은 계획서 5-3 초안의 변수명) */
export const NSA_VAR_KEYS = {
  series: "#{시리즈}",
  totalDraws: "#{총횟수}",
  codes: "#{코드}",
  expires: "#{사용기한}",
  orderId: "#{주문번호}",
} as const;

/** ISO 시각 → 한국시간(KST) "YYYY.MM.DD HH:mm" ('/' 금지 제약 때문에 점 사용) */
export function formatKst(iso: string | null | undefined): string {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (!Number.isFinite(t)) return "";
  const d = new Date(t + 9 * 3600 * 1000);
  const p2 = (n: number) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}.${p2(d.getUTCMonth() + 1)}.${p2(d.getUTCDate())} ${p2(
    d.getUTCHours(),
  )}:${p2(d.getUTCMinutes())}`;
}

export function buildNsaVariables(input: NsaMessageInput): Record<string, string> {
  const s = input.series;
  const vol = s && Number.isFinite(Number(s.vol)) && Number(s.vol) > 0 ? `${s.vol}탄 ` : "";
  const seriesLabel = s ? `${vol}${s.short || s.name || s.id}`.trim() : "";

  const codes = input.codes.map((c) => c.code);
  // TODO(솔라피 답변): 템플릿 변수 값 안에 줄바꿈(여러 코드 나열)이 허용되는지 확인.
  //   허용되지 않으면 코드를 쉼표로 나열하는 형식으로 바꾼다.
  const codeText = codes.join("\n");
  const kst = formatKst(input.expiresAt);

  const vars: Record<string, string> = {};
  vars[NSA_VAR_KEYS.series] = seriesLabel;
  vars[NSA_VAR_KEYS.totalDraws] = `${input.totalDraws}회`;
  vars[NSA_VAR_KEYS.codes] = codeText;
  vars[NSA_VAR_KEYS.expires] = kst ? `${kst}까지` : "";
  if (input.orderId) vars[NSA_VAR_KEYS.orderId] = String(input.orderId);
  return vars;
}

export interface NsaButton {
  buttonType: string;
  buttonName: string;
  linkMo: string;
  linkPc: string;
}

/**
 * 버튼 1개(웹링크). 링크에 코드를 넣지 않는다 — 1차 제외(지시서 7번).
 * TODO(솔라피 답변): 문서의 Body Params 표는 buttonType/buttonName 이고
 *   Request Structure 예시는 type/name 으로 적혀 있어 이름이 엇갈린다.
 *   실제 발송 테스트에서 어느 쪽이 맞는지 확인 후 이 함수만 고친다.
 *   (템플릿에 버튼이 이미 등록되어 있으면 buttons 자체를 빼도 되는지도 같이 확인)
 */
export function buildNsaButtons(linkUrl: string, buttonName = "코드 입력하러 가기"): NsaButton[] {
  return [
    {
      buttonType: "WL",
      buttonName,
      linkMo: linkUrl,
      linkPc: linkUrl,
    },
  ];
}
