/* ============================================================
   POKOCODE — 교환코드 전용 뽑기 (포코코드 / 네이버 스마트스토어)
   v2 · 모던 화이트 컬렉터 + 봉인/실시간 피드 + 번호 선택 뽑기
   · 데이터: Supabase (ck_ 격리 테이블 · RPC 전용)
   · 결제 없음. 결제·환불·배송은 네이버 스마트스토어 주문에서만 처리.
   ============================================================ */

const CONFIG = {
  supabaseUrl: "https://upkwqbooknasjqdjmjhb.supabase.co",
  version: "1.1.16",
  anonKey: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InVwa3dxYm9va25hc2pxZGptamhiIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTU3OTkzMTIsImV4cCI6MjExMTM3NTMxMn0.-pjM_D-mCs7JP88f2v-diApkl33GMHErG6l4JGPu0zQ",
  operator: "포코코드",
  appUrl: "https://code.pokokuji.kr/",
  shipDays: "1~3영업일",
  shipText: "1~3일 · 직수입 최대 3주"
};

const GRADE_COLOR = {
  last: "#a97c22",
  SP1: "#c2942c", SP2: "#d9534f", SP3: "#2f9e7f", SP4: "#3f9ad6", SP5: "#8f6fe0",
  SP6: "#d9629a", SP7: "#d97a35",
  A: "#6d28d9", B: "#8b5cf6", C: "#3f9ad6", D: "#2f9e7f",
  E: "#c1842a", F: "#c9679a", G: "#7d8798", H: "#8aa23a", I: "#3aa6ad", J: "#8f96a3",
  K: "#5b8fb9", L: "#6f8fbf", M: "#8b93b5", N: "#a06fb0", O: "#5f9a86", P: "#7b8fbf",
  Q: "#c08552", R: "#7fa06b", S: "#a48b6a", T: "#6f8fb9", U: "#8b93b5", V: "#b07b8f",
  W: "#8a7b6b", X: "#5b8fb9", Y: "#6f8fbf", Z: "#8b93b5"
};
const isSpGrade = g => /^SP\d+$/.test(String(g));
/* 교환코드 입력 모달의 목적 — "use" 새 코드로 뽑기 / "lookup" 「내 뽑기」 결과 확인 */
let codeMode = "use";

/* ---------------- helpers ---------------- */
const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
const fmt = n => Number(n).toLocaleString("ko-KR");
const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pad2 = n => String(n).padStart(2, "0");
const gradeLabel = g => (g === "last" ? "LAST" : isSpGrade(g) ? g : g + "상");
const gradeCls = g => (g === "last" ? "last" : isSpGrade(g) ? "sp" : g === "A" ? "a" : g === "B" ? "b" : "");
/* 상품 이미지: 볼체인을 잘라낸 크롭을 사방 4.5% 여백의 정사각 썸네일(assets/th)로 먼저 쓰고, 없으면 원본으로 */
const IMG_V = "20261214-25";
const thumbSrc = src => (src ? String(src).replace(/(^|\/)assets\//, "$1assets/th/") + "?v=" + IMG_V : "");
const scrollToEl = (el, block) => { if (el) el.scrollIntoView({ behavior: "smooth", block: block || "start" }); };

function normalize(raw) {
  const alnum = String(raw).toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12);
  const parts = [];
  for (let i = 0; i < alnum.length; i += 4) parts.push(alnum.slice(i, i + 4));
  return parts.join("-");
}
function relTime(ts) {
  const t = new Date(ts).getTime();
  const diff = Math.max(0, Date.now() - t);
  const m = Math.floor(diff / 60000);
  if (m < 1) return "방금 전";
  if (m < 60) return m + "분 전";
  const h = Math.floor(m / 60);
  if (h < 24) return h + "시간 전";
  const d = Math.floor(h / 24);
  if (d === 1) return "어제";
  if (d < 7) return d + "일 전";
  const dt = new Date(ts);
  return (dt.getMonth() + 1) + "/" + dt.getDate();
}
function timeLabel(ts) {
  const d = new Date(ts), n = new Date();
  const hh = pad2(d.getHours()), mm = pad2(d.getMinutes());
  if (d.toDateString() === n.toDateString()) return "오늘 " + hh + ":" + mm;
  return (d.getMonth() + 1) + "/" + d.getDate() + " " + hh + ":" + mm;
}

/* ---------------- 사용기한 (KST) ----------------
   서버가 내려준 expires_at(UTC)을 한국시간으로 표기한다.
   예) 2026.12.17 10:51  /  71시간 42분 남음 */
function kstParts(ts) {
  const d = new Date(new Date(ts).getTime() + 9 * 3600 * 1000);
  return { y: d.getUTCFullYear(), mo: d.getUTCMonth() + 1, d: d.getUTCDate(), h: d.getUTCHours(), mi: d.getUTCMinutes() };
}
function fmtExpiry(ts) {
  if (!ts) return "";
  const p = kstParts(ts);
  return `${p.y}.${pad2(p.mo)}.${pad2(p.d)} ${pad2(p.h)}:${pad2(p.mi)}`;
}
function remainText(ts) {
  const ms = new Date(ts).getTime() - Date.now();
  if (!isFinite(ms)) return "";
  if (ms <= 0) return "기한 지남";
  const m = Math.floor(ms / 60000), h = Math.floor(m / 60);
  return h > 0 ? `${h}시간 ${pad2(m % 60)}분 남음` : `${m}분 남음`;
}
/* 지금 이 순간 사용기한이 지났는지 (서버 판정과 같은 기준: expires_at <= now) */
function isExpired(r) {
  return !!(r && r.expires_at && new Date(r.expires_at).getTime() <= Date.now());
}

/* ---------------- Supabase RPC ---------------- */
async function rpc(fn, args) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 15000);
  try {
    const res = await fetch(CONFIG.supabaseUrl + "/rest/v1/rpc/" + fn, {
      method: "POST",
      headers: {
        "apikey": CONFIG.anonKey,
        "Authorization": "Bearer " + CONFIG.anonKey,
        "Content-Type": "application/json"
      },
      body: JSON.stringify(args || {}),
      signal: ctl.signal
    });
    if (!res.ok) {
      let msg = "HTTP " + res.status;
      try {
        const j = await res.json();
        if (j && j.message) msg = j.message;
      } catch (e) { /* ignore */ }
      throw new Error(msg);
    }
    return await res.json();
  } catch (e) {
    if (e.name === "AbortError") throw new Error("timeout");
    throw e;
  } finally {
    clearTimeout(timer);
  }
}
function errText(e) {
  const m = String(e && e.message || "");
  if (/too_many_attempts/.test(m)) return "비밀번호를 여러 번 틀렸어요. 10분 뒤에 다시 시도해 주세요.";
  if (/timeout|Failed to fetch|NetworkError|Load failed/i.test(m)) return "연결이 잠시 불안정해요. 인터넷을 확인하고 다시 시도해 주세요.";
  return "처리 중 문제가 생겼어요. 잠시 후 다시 시도해 주세요.";
}

/* 사용기한 만료·환불 안내 — 화면·약관·FAQ가 같은 문장을 쓴다 */
const REFUND_SHORT = "기한이 지나면 코드가 중지되고 미사용 회차가 환불됩니다.";
const REFUND_FULL = "배송비를 포함한 결제금액 전액을 환불해 드립니다.";
const REFUND_PART = "이미 확정된 상품은 정상 출고되며, 배송비 4,000원은 유지되고 미사용 회차 금액만 환불해 드립니다.";
function refundTxt(used) { return Number(used) > 0 ? REFUND_PART : REFUND_FULL; }
/* 발급 단위 — 이용안내·FAQ·약관·관리자 발송 문구가 같은 문장을 쓴다 */
const ISSUE_UNIT_TXT = "구매 수량 1개당 상품 확인 코드 1개가 발송됩니다. 여러 개를 구매하신 경우 구매 수량과 같은 개수의 코드가 발송됩니다.";

/* ---------------- 교환코드 주소(#code=) ----------------
   전용 링크는 https://code.pokokuji.kr/#code=POKO-XXXX-XXXX 형식을 쓴다.
   해시는 서버 요청·리퍼러·OG 미리보기에 실리지 않아 코드가 밖으로 새지 않는다.
   옛 ?code= 링크도 읽어 주되, 읽는 즉시 주소에서 지운다. */
function readCodeParam() {
  const hash = String(location.hash || "").replace(/^#/, "");
  let raw = "";
  if (hash) {
    try { raw = new URLSearchParams(hash).get("code") || ""; } catch (e) { raw = ""; }
  }
  if (!raw) raw = params.get("code") || "";
  return raw ? normalize(raw) : "";
}
function stripCodeFromUrl() {
  try {
    const u = new URL(location.href);
    let changed = false;
    if (u.searchParams.has("code")) {
      u.searchParams.delete("code");
      changed = true;
    }
    if (/^#code=/i.test(u.hash)) {
      u.hash = "";
      changed = true;
    }
    if (changed) {
      history.replaceState(history.state || { view: "home" }, "", u.pathname + (u.search || "") + (u.hash || ""));
    }
  } catch (e) { /* 주소를 못 바꿔도 화면은 그대로 진행 */ }
}

/* ---------------- state ---------------- */
const state = {
  series: [],
  lineup: {},          // sid -> rows
  maps: {},            // sid -> {total, taken:Set, today}
  recent: {},          // sid -> rows
  allocs: {},          // sid -> ck_allocation (잠긴 배정표 해시·고정 시각) · v1.1.12
  allocList: null,     // ck_alloc_list (홈 해시 모달용 · 오픈한 전 탄)
  sid: null,
  view: "home",        // home | detail
  redeemed: null,
  queue: [],            // 다중 코드: [{code, tickets, used, left, ...}] (앞에서부터 순서대로 소모)
  session: null,         // 대기열 세션 키 (탭 단위)
  qinfo: null,           // 마지막 대기열 상태 {active, turn, ahead, remaining, expires_in, ...}
  qSeen: false,          // 이 탭이 줄을 선 적이 있는지 (만료 안내 문구 분기)
  qDeadline: 0,          // 내 차례 2분 타이머 종료 시각 (로컬 ms)
  qExpiring: false,
  qWarn: null,           // 대기열 참여가 거절된 이유 (예: 같은 코드 중복)
  agree: false,
  agree1: false,          /* [필수] ① 만 19세 이상·이용약관 동의 */
  agree2: false,          /* [필수] ② 랜덤 배정·취소·환불 제한 확인 — 둘 다 체크해야 state.agree */
  pick: null,
  busy: false,
  /* v1.0.3 — 이번 연속 뽑기(코드 확인 1회)에서 뽑은 결과를 순서대로 쌓는다.
     마지막 회차까지 끝나면 결과 모달의 「이번에 뽑은 N개 모아보기」로 한눈에 보여 준다. */
  sessionBatchDraws: [],
  loading: {},
  fromCode: false     /* #code= 코드 링크로 들어온 방문 — 상세 하단 바에서 코드가 주 버튼 */
};
const params = new URLSearchParams(location.search);
const seriesOf = sid => state.series.find(s => s.id === sid);

/* ---------------- 초경량 트래픽 기록 (방문 · 구매클릭) ----------------
   ck_traffic 에만 쌓이는 내부 분석용이다. 손님 화면에는 어떤 숫자도 보이지 않고,
   기록이 실패해도 화면·뽑기 흐름은 그대로다(모든 오류를 조용히 삼킨다).
   · pageview : 이 탭 세션에서 처음 들어왔을 때 1회 (utm_source, 없으면 유입 도메인)
   · buy_click: `스마트스토어 구매`를 누른 순간, 어느 탄(series_id)인지와 함께 */
const TRACK_PV_KEY = "kujicode.pv.v1";
function trackRef() {
  const clean = s => String(s || "").toLowerCase().replace(/[^a-z0-9._-]/g, "").slice(0, 40);
  let utm = "";
  try { utm = params.get("utm_source") || params.get("utm_medium") || ""; } catch (e) {}
  if (clean(utm)) return clean(utm);
  let host = "";
  try {
    if (document.referrer) host = new URL(document.referrer).hostname.replace(/^www\./, "");
  } catch (e) {}
  if (host && host !== location.hostname.replace(/^www\./, "")) return clean(host) || "ref";
  return "direct";
}
function track(event, seriesId) {
  try {
    fetch(CONFIG.supabaseUrl + "/rest/v1/rpc/ck_track", {
      method: "POST",
      keepalive: true,
      credentials: "omit",
      headers: {
        "apikey": CONFIG.anonKey,
        "Authorization": "Bearer " + CONFIG.anonKey,
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        p_event: event,
        p_series: seriesId || null,
        p_ref: trackRef(),
        p_mobile: /Mobi|Android|iPhone|iPad|iPod/i.test(navigator.userAgent || "")
      })
    }).catch(() => {});
  } catch (e) { /* 기록 실패는 손님에게 알리지 않는다 */ }
}
function trackPageview() {
  try {
    if (sessionStorage.getItem(TRACK_PV_KEY)) return;
    sessionStorage.setItem(TRACK_PV_KEY, "1");
  } catch (e) { /* 저장이 막혀도 이번 진입은 기록한다 */ }
  track("pageview", state.view === "detail" ? state.sid : null);
}

/* ---------------- toast ---------------- */
let toastTimer = null;
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  const bar = $("#dbar");
  const pick = $("#pickBar");
  const above = (bar && !bar.hidden) || (pick && !pick.hidden);
  el.classList.toggle("above-bar", !!above);
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
}

/* ---------------- screens / modals ---------------- */
function showScreen(name) {
  /* 상세를 벗어나면 입력 모달이 화면과 함께 사라지지 않도록 먼저 닫고 스크롤 잠금을 풀린다 */
  if (name !== "detail" && !$("#codeModal").hidden) closeModal($("#codeModal"));
  $("#scHome").hidden = name !== "home";
  $("#scDetail").hidden = name !== "detail";
  $("#scAdmin").hidden = name !== "admin";
  window.scrollTo(0, 0);
  updatePickBar();
  updateDetailBar();
}
/* 모달 뒤 배경 잠금 — iOS 사파리는 body 만으로는 뒤 배경이 따라 스크롤되므로
   html 까지 잠그고 body 를 fixed 로 고정한 뒤, 닫을 때 스크롤 위치를 되돌린다. */
const lockScroll = (() => {
  let y = 0, on = false;
  return {
    apply() {
      const html = document.documentElement, b = document.body;
      if (!on) {
        y = window.scrollY || window.pageYOffset || 0;
        html.style.overflow = "hidden";
        html.style.overscrollBehavior = "none";
        b.style.position = "fixed";
        b.style.top = -y + "px";
        b.style.left = "0";
        b.style.right = "0";
        b.style.width = "100%";
        b.style.overflow = "hidden";
        b.style.overscrollBehavior = "none";
        on = true;
      }
    },
    release() {
      const html = document.documentElement, b = document.body;
      if (!on) return;
      html.style.overflow = "";
      html.style.overscrollBehavior = "";
      b.style.position = "";
      b.style.top = "";
      b.style.left = "";
      b.style.right = "";
      b.style.width = "";
      b.style.overflow = "";
      b.style.overscrollBehavior = "";
      on = false;
      window.scrollTo(0, y);
    }
  };
})();

function openModal(el) {
  el.hidden = false;
  lockScroll.apply();
  updatePickBar();
  updateDetailBar();
}
function closeModal(el) {
  el.hidden = true;
  if ($("#resultModal").hidden && $("#sealModal").hidden && $("#legalModal").hidden && $("#prizeModal").hidden && $("#noticeModal").hidden && $("#codeModal").hidden && $("#histModal").hidden && $("#batchModal").hidden && $("#installModal").hidden && $("#fairModal").hidden && $("#eventModal").hidden) {
    lockScroll.release();
  }
  updatePickBar();
  updateDetailBar();
}

/* ---------------- 필독 안내 (코드 입력 첫 클릭 시 1회) ----------------
   홈 첫 진입에는 자동으로 띄우지 않는다. 코드 입력 버튼을 처음 눌렀을 때 한 번만 먼저 띄우고,
   '확인'·'자세히 보기'를 누르면 localStorage에 영구 기록해 다시는 띄우지 않는다.
   코드 링크(#code=)로 들어온 경우에는 모달을 거치지 않는다. */
const NOTICE_SEEN_KEY = "kujicode.notice.seen.v2";
function noticeSeen() {
  try { return localStorage.getItem(NOTICE_SEEN_KEY) === "1"; } catch (e) { return false; }
}
function markNoticeSeen() {
  try { localStorage.setItem(NOTICE_SEEN_KEY, "1"); } catch (e) {}
}
function noticeOpen() { return !$("#noticeModal").hidden; }

/* 안내가 떠 있는 동안 미뤄 둔 동작(?code= 딥링크의 코드 확인 등) */
let afterNotice = null;
function runAfterNotice(fn) {
  if (noticeOpen()) { afterNotice = fn; return false; }
  fn();
  return true;
}
function flushAfterNotice() {
  const fn = afterNotice;
  afterNotice = null;
  if (fn) setTimeout(fn, 60);
}
/* keepPending=true(자세히 보기 → 이용안내)면 미뤄 둔 동작을 바로 실행하지 않고
   이용안내를 닫을 때 이어서 실행한다. */
function closeNotice(remember, keepPending) {
  if (remember !== false) markNoticeSeen();
  closeModal($("#noticeModal"));
  if (!keepPending) flushAfterNotice();
}
/* 코드 입력 버튼을 처음 눌렀을 때 한 번만 필독 안내를 먼저 띄운다.
   안내가 떠 있는 동안에는 코드 입력창을 함께 열지 않고,
   확인(또는 자세히 보기 → 이용안내 닫힘)을 누르면 코드 입력창이 이어서 열린다. */
function queueCodeAfterNotice(opts) {
  afterNotice = () => openCodeModal(opts, true);
  if (!noticeOpen()) openModal($("#noticeModal"));
}

/* ---------------- 홈 화면에 추가 (설치형 웹앱 안내) ----------------
   아이폰은 자동 푸시 알림을 보낼 수 없으므로 "알림이 온다"는 식으로 쓰지 않고,
   홈 화면 아이콘으로 앱처럼 바로 열리는 것만 안내한다. */
function isStandalone() {
  try {
    if (navigator.standalone === true) return true;
    return !!(window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
  } catch (e) { return false; }
}
function isIOSDevice() {
  const ua = navigator.userAgent || "";
  if (/iPhone|iPad|iPod/i.test(ua)) return true;
  return /Macintosh/i.test(ua) && (navigator.maxTouchPoints || 0) > 1;
}
/* 인앱 브라우저(카톡·인스타 등)면 앱 이름 — 이 안에서는 '홈 화면에 추가'가 막힌다 */
function inAppName() {
  const ua = navigator.userAgent || "";
  if (/KAKAOTALK/i.test(ua)) return "카카오톡";
  if (/NAVER\(inapp/i.test(ua)) return "네이버";
  if (/Instagram/i.test(ua)) return "인스타그램";
  if (/FBAN|FBAV/i.test(ua)) return "페이스북";
  if (/Line\//i.test(ua)) return "라인";
  return "";
}
/* 안드로이드 크롬이 주는 설치 팝업 — 한 번만 쓴다 */
let installEvt = null;
function installSync() {
  const b = $("#installBanner");
  if (b) b.hidden = isStandalone();
}
function openInstallModal() {
  const name = inAppName();
  const tip = $("#installInapp");
  if (tip) tip.hidden = !name;
  const t = $("#installInappTitle");
  if (t && name) t.textContent = name + " 안에서는 바로 추가되지 않아요";
  const ios = isIOSDevice();
  if ($("#stepIos")) $("#stepIos").classList.toggle("on", ios);
  if ($("#stepAos")) $("#stepAos").classList.toggle("on", !ios);
  openModal($("#installModal"));
}
async function onInstallTap() {
  /* ① 안드로이드 크롬: 네이티브 설치 팝업을 먼저 시도 */
  if (installEvt) {
    const evt = installEvt;
    installEvt = null;
    try {
      evt.prompt();
      const choice = await evt.userChoice;
      if (choice && choice.outcome === "accepted") return;
    } catch (e) {}
  }
  /* ② 그 밖(아이폰·카톡 인앱 등): 기종별 안내 모달 */
  openInstallModal();
}

/* ---------------- live ticker (지금은 홈에서 내려 둠 — 살아 있는 #ticker 가 있을 때만 그린다) ---------------- */
let tickerTimer = null, tickerIdx = 0;
function renderTicker() {
  const wrap = $("#ticker");
  if (!wrap) return;
  const rows = (state.recent[state.sid] || []).slice(0, 6);
  let html;
  if (!rows.length) {
    html = `<span class="it on"><span class="tx empty">아직 뜯긴 티켓이 없어요 · 첫 번째 주인공을 기다리는 중</span></span>`;
  } else {
    html = rows.map(r => `<span class="it">
      <b>${r.ticket_no ? esc(r.ticket_no) + "번" : "LAST"}</b>
      <span class="tx">${esc(gradeLabel(r.grade))} ${esc(r.prize_name)}</span>
      <em>${esc(relTime(r.drawn_at))}</em>
    </span>`).join("");
  }
  wrap.innerHTML = html;
  tickerIdx = 0;
  clearInterval(tickerTimer);
  const items = $$(".it", wrap);
  items.forEach((it, i) => it.classList.toggle("on", i === 0));
  if (items.length <= 1) return;
  tickerTimer = setInterval(() => {
    const list = $$(".it", wrap);
    if (list.length <= 1) return;
    tickerIdx = (tickerIdx + 1) % list.length;
    list.forEach((it, i) => it.classList.toggle("on", i === tickerIdx));
  }, 3800);
}

/* ---------------- 방금 누가 뽑았을까? — 실시간 최근 당첨 피드 (v1.1.12) -
   ck_recent_draws 의 ticket_no · grade · prize_name · drawn_at 만 쓴다(개인정보 없음).
   행 표기: `12/16 14:22 · 37번 티켓 · B상 · 상품명` */
function feedWhen(ts) {
  const d = new Date(ts);
  if (!isFinite(d.getTime())) return "—";
  return `${d.getMonth() + 1}/${d.getDate()} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}
function feedRowHtml(r) {
  const isLast = r.grade === "last";
  const tk = r.ticket_no
    ? `<span class="fd-tk">${fmt(r.ticket_no)}번 티켓</span>`
    : `<span class="fd-tk">보너스</span>`;
  return `<li class="fd-row">
    <span class="fd-when">${esc(feedWhen(r.drawn_at))}</span>
    ${tk}
    <span class="fd-g${isLast ? " g-last" : ""}">${esc(gradeLabel(r.grade))}</span>
    <span class="fd-nm">${esc(r.prize_name || "")}</span>
  </li>`;
}
function renderFeed() {
  const list = $("#feedList");
  if (!list) return;
  const rows = (state.recent[state.sid] || []).slice(0, 5);
  const has = rows.length > 0;
  const empty = $("#feedEmpty"), sub = $("#feedSub"), note = $("#feedNote");
  list.hidden = !has;
  if (empty) empty.hidden = has;
  if (note) note.hidden = !has;
  if (sub) sub.innerHTML = has
    ? `최근 당첨 <b>${rows.length}건</b> · 뽑는 순간 서버에 기록돼요`
    : "당첨이 기록되면 여기에 바로 쌓여요";
  if (!has) { list.innerHTML = ""; return; }
  list.innerHTML = rows.map(feedRowHtml).join("");
}

/* 상세 상단 「배정표 잠금」 배지 — 실제 해시를 보여 준다 */
function shortHash(h) {
  const v = String(h || "");
  return v.length >= 20 ? v.slice(0, 8) + "…" + v.slice(-4) : "—";
}
function renderFairBadge() {
  const box = $("#fairBadge");
  if (!box) return;
  const a = state.allocs[state.sid];
  if (!a) { box.hidden = true; return; }
  box.hidden = false;
  const hashEl = $("#fairHashShort");
  if (hashEl) hashEl.textContent = shortHash(a.hash);
  const tEl = $("#fairTotal");
  if (tEl) tEl.textContent = fmt(a.total);
  const chip = $("#fairLockChip");  if (chip) {
    const open = !!a.revealed;
    chip.classList.toggle("open", open);
    chip.innerHTML = `<i aria-hidden="true"></i>${open ? "원본 공개" : "잠김"}`;
  }
  const note = $("#fairBadge .fair-note");
  if (note) note.innerHTML = a.revealed
    ? `<b>판 종료 · ${fmt(a.total)}장 배정표 원본 공개</b><span class="fn-dot">·</span><span class="fn-sub">해시 재계산으로 확인 가능</span>`
    : `<b>판 시작 전 ${fmt(a.total)}장 배정표 암호화 완료</b><span class="fn-dot">·</span><span class="fn-sub">운영자 조작 불가</span>`;
}

/* ---------------- 해시 검증 모달 ----------------
   · 상세에서 열면 그 탄의 64자리 고정 해시 · 고정 시각
   · 홈에서 열면 오픈한 전 탄의 해시 요약 + 검증 원리 */
function fxDay(ts) {
  const d = new Date(ts);
  if (!isFinite(d.getTime())) return "—";
  return `${d.getMonth() + 1}/${d.getDate()} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}
async function openFairModal(mode) {
  const a = mode === "home" ? null : state.allocs[state.sid];
  const one = $("#fxOne"), listBox = $("#fxListBox");
  if (a) {
    if (one) one.hidden = false;
    if (listBox) listBox.hidden = true;
    const h = String(a.hash || "");
    const ha = $("#fxHashA"), hb = $("#fxHashB");
    if (ha) ha.textContent = h.slice(0, 32) || "—";
    if (hb) hb.textContent = h.slice(32);
    const st = $("#fxState");
    if (st) st.textContent = a.revealed ? "원본 공개" : "원본 공개 전";
    const la = $("#fxLockAt");
    if (la) la.textContent = fxDay(a.lock_at);
    const rv = $("#fxReveal");
    if (rv) rv.textContent = a.revealed ? fxDay(a.revealed_at) : "판 종료 후";
    const ok = $("#fxOk");
    if (ok) ok.hidden = !(a.revealed && a.hash_match !== false);
  } else {
    if (one) one.hidden = true;
    if (listBox) listBox.hidden = false;
    const rows = await loadAllocList();
    const n = $("#fxListN");
    if (n) n.textContent = rows.length ? `오픈 ${rows.length}개 탄 · 잠김` : "아직 없음";
    const ul = $("#fxList");
    if (ul) ul.innerHTML = rows.map(r => `<li>
      <span class="hx-nm">${esc(r.vol)}탄 ${esc(r.short || r.name || "")}</span>
      <span class="hx-cd">${esc(shortHash(r.hash))}</span>
      <span class="hx-lk">${r.revealed ? "공개" : "잠김"}</span>
    </li>`).join("") || `<li><span class="hx-nm">—</span><span class="hx-cd">불러오는 중…</span></li>`;
  }
  openModal($("#fairModal"));
  const sheet = $("#fairModal .sheet");
  if (sheet) sheet.scrollTop = 0;
}
function closeFair() {
  closeModal($("#fairModal"));
}

/* ---------------- series ---------------- */
/* 남은 수량 → 게이지 비율 */
function seriesGauge(s) {
  const left = Number(s.remaining) || 0;
  const total = Number(s.total) || 0;
  const pct = total > 0 ? Math.max(0, Math.min(100, Math.round(left / total * 100))) : 0;
  return { left, total, pct };
}
/* 게이지 오른쪽 잔여 수량 값 — 남은 장수 / 전체 장수 (완판이면 '완판') */
function leftValueHtml(g) {
  return g.left > 0 ? `<b>${fmt(g.left)}</b> / ${fmt(g.total)}` : "완판";
}

/* 카드 제목 2줄 — 윗줄 말머리('일본한정!') / 아랫줄 시리즈명.
   끝의 '컬렉션'은 네 장이 같은 단어로 끝나 정보가 없고 14px에서 잘리므로 항상 뗀다(v1.1) */
function seriesTitleLines(s) {
  const full = String(s.name || s.short || "").trim();
  const m = full.match(/^(.{1,14}?[!！])\s*(.+)$/);
  if (!m) return [full.replace(/\s*컬렉션$/, ""), ""];
  let body = m[2].replace(/\s*컬렉션$/, "");
  return [m[1], body];
}
/* 카드 폭에 맞춰 제목 글씨 크기를 줄인다 — 4장 모두 2줄로 꼭 맞게(칼라인), 넘치면 말줄임 */
function fitCardTitles(wrap) {
  const host = wrap || $("#seriesList");
  if (!host) return;
  $$(".scard .nm", host).forEach(nm => {
    const lines = $$("b, .ln2", nm);
    if (!lines.length) return;
    const fits = () => lines.every(l => l.scrollWidth <= l.clientWidth + 0.5);
    /* v1.1.1: 카드 상품명 16px — 카드 폭(360)에 맞춰 14.5px까지만 줄인다 */
    let size = 16;                      // CSS 기본값(--fs-card)과 같게 시작
    for (let i = 0; i < 20 && !fits() && size > 14.5; i++) {
      size -= 0.25;
      nm.style.fontSize = size.toFixed(2) + "px";
    }
  });
}

/* 「입문추천」 배지 — 4탄(우사기천국) 카드의 `4탄` 라벨 바로 옆에만 붙는다 */
function isEntrySeries(s) {
  return Number(s.vol) === 4 || String(s.id) === "usagi";
}

function renderSeries() {
  const wrap = $("#seriesList");
  if (!state.series.length) {
    wrap.innerHTML = `<div class="series-skel" role="status" aria-live="polite">
      <p class="skel-tx">상품 정보를 불러오는 중…</p>
      <div class="skel-row"><i></i><i></i><i></i></div>
    </div>`;
    return;
  }
  wrap.innerHTML = state.series.map(s => {
    const g = seriesGauge(s);
    const [t1, t2] = seriesTitleLines(s);
    const surl = seriesStoreUrl(s) || "";
    /* 카드 몸통(상세 이동)은 div[role=button] — 안에 스마트스토어 구매 링크(a)를 넣기 위해서다 */
    return `<div class="scard${g.left > 0 ? "" : " out"}" data-sid="${esc(s.id)}" role="button" tabindex="0">
      <span class="stop"><span class="lft"><span class="vol">${s.vol}탄</span>${isEntrySeries(s) ? '<span class="recbadge">입문추천</span>' : ""}</span><span class="ck"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12.5 9.5 18 20 6.5" /></svg></span></span>
      <span class="cv"><img src="${esc(s.cover)}" alt="${esc(s.name || s.short)}" loading="lazy"></span>
      <span class="nm"><b class="ln1">${esc(t1)}</b><span class="ln2">${esc(t2)}</span></span>
      <span class="ga">
        <span class="ga-h"><span class="ga-k">잔여 수량</span><span class="ga-v">${leftValueHtml(g)}</span></span>
        <span class="gauge" aria-hidden="true"${g.pct >= 100 ? ' style="display:none"' : ""}><i style="width:${g.pct}%"></i></span>
      </span>
      <span class="pr">${Number(s.price_krw) > 0 ? `<b>${fmt(s.price_krw)}원</b> / 회` : ""}</span>
      <a class="scbuy" href="${esc(surl)}" target="_blank" rel="noopener" data-sid="${esc(s.id)}">
        <span>구매하기</span>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>
      </a>
    </div>`;
  }).join("");
  $$(".scard", wrap).forEach(b => {
    b.addEventListener("click", e => {
      if (e.target.closest(".scbuy")) return;   /* 구매하기 링크는 스마트스토어로만 나간다 */
      openSeries(b.dataset.sid);
    });
    b.addEventListener("keydown", e => {
      if (e.target !== b) return;                /* 내부 구매 링크의 키보드 조작은 그대로 */
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openSeries(b.dataset.sid); }
    });
  });
  $$(".scbuy", wrap).forEach(a => a.addEventListener("click", e => {
    e.stopPropagation();
    track("buy_click", a.dataset.sid || null);
  }));
  fitCardTitles(wrap);
  try { if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitCardTitles(wrap)); } catch (e) {}
}

/* 홈 카드 한 장의 수치(잔여 수량·게이지 폭·완판 상태)만 갱신한다 */
function applySeriesCard(el, s) {
  const g = seriesGauge(s);
  el.classList.toggle("out", !(g.left > 0));
  const v = el.querySelector(".ga-v");
  if (v) {
    const html = leftValueHtml(g);
    if (v.innerHTML !== html) v.innerHTML = html;
  }
  const bar = el.querySelector(".gauge > i");
  if (bar) {
    const w = g.pct + "%";
    if (bar.style.width !== w) bar.style.width = w;
  }
  /* 잔여가 100%면 3px 막대가 카드 폭을 다 채워 '잔여 수량 99/99' 밑줄처럼 보인다 — 그리지 않는다 */
  const gw = el.querySelector(".gauge");
  if (gw) gw.style.display = g.pct >= 100 ? "none" : "";
  return true;
}

/* ---------------- prizes (detail view) ---------------- */
const PZ_ZOOM = `<span class="zoom" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="6.4"/><path d="M16 16l4.2 4.2M8.6 11h4.8M11 8.6v4.8"/></svg></span>`;

/* 등급 서열: SP1~SP9 → A~Z 순 */
function gradeRank(g) {
  const s = String(g || "").toUpperCase();
  if (isSpGrade(s)) return parseInt(s.slice(2), 10) || 0;
  if (s === "LAST") return -1;
  return 100 + (s.charCodeAt(0) - 65);
}
/* '이번 박스 주목할 경품' 두 번째: LAST를 뺀 남은 경품 중 최상위 등급(SP1 우선, 없으면 A상 → 최고가)
   — 남은 수량이 있는 등급을 먼저 고르고, 다 팔렸으면 서열 1위를 그대로 보여준다 */
function topSecond(rows, last) {
  const rest = rows.filter(r => r !== last);
  if (!rest.length) return null;
  const byRank = rest.slice().sort((a, b) => gradeRank(a.grade) - gradeRank(b.grade));
  return byRank.find(r => (Number(r.remaining) || 0) > 0) || byRank[0];
}

function prizeBar(rem, tot) {
  if (tot <= 1) return "";            // 1장짜리(단품·LAST)는 진행바가 의미 없어 표시하지 않음
  const pct = tot > 0 ? Math.max(0, Math.min(100, Math.round(rem / tot * 100))) : 0;
  return `<div class="bar"><span class="tr"><i style="width:${pct}%"></i></span><span class="tx">${rem > 0 ? `${rem} / ${tot}` : "완판"}</span></div>`;
}
/* 라인업 카드 수치 — 실시간 당첨 확률 문구 / 잔여 게이지 폭 (전체 렌더와 부분 갱신이 같은 값을 쓴다) */
function prizeProbHtml(g, totalRemain) {
  if (g.grade === "last") return "마지막 1장 보너스";
  const rem = Number(g.remaining) || 0;
  const prob = totalRemain > 0 ? (rem * 100 / totalRemain) : 0;
  return `당첨 확률 <b>${(prob || 0).toFixed(1)}%</b>`;
}
function prizeBarPct(g) {
  const rem = Number(g.remaining) || 0, tot = Number(g.total) || 0;
  return tot > 0 ? Math.max(0, Math.min(100, Math.round(rem / tot * 100))) : 0;
}

function renderPrizes() {
  const rows = state.lineup[state.sid] || [];
  const s = seriesOf(state.sid);

  // 상세 화면 상단 시리즈 정보
  if (s) {
    $("#dVol").textContent = s.vol + "탄";
    $("#dName").textContent = s.name || s.short;
    $("#dPrice").textContent = Number(s.price_krw) > 0 ? fmt(s.price_krw) : "—";
    $("#dLeft").textContent = fmt(Number(s.remaining) || 0);
    const cover = $("#dCover");
    if (cover.getAttribute("data-cover") !== s.cover) {
      cover.setAttribute("data-cover", s.cover);
      cover.src = s.cover;
      cover.alt = s.short;
    }
  }
  const sumTot = rows.filter(r => r.grade !== "last").reduce((a, r) => a + (Number(r.total) || 0), 0);
  const hasLast = rows.some(r => r.grade === "last");
  $("#lineupCount").textContent = rows.length ? `${rows.length}종` : "—";
  $("#lineupNote").innerHTML = rows.length
    ? `총 <b>${fmt(sumTot)}</b>장${hasLast ? " (LAST상 별도 1장)" : ""} · 남은 수량 기준`
    : "";

  /* 전체 라인업: 1열 가로형 카드 — 재고 상태 · 잔여/전체 게이지 · 실시간 당첨 확률 */
  const totalRemain = rows.filter(r => r.grade !== "last").reduce((a, r) => a + (Number(r.remaining) || 0), 0);
  $("#prizeGrid").innerHTML = rows.map((g, i) => {
    const rem = Number(g.remaining) || 0, tot = Number(g.total) || 0;
    const cls = g.grade === "last" ? "g-last" : isSpGrade(g.grade) ? "g-sp" : g.grade === "A" ? "g-a" : g.grade === "B" ? "g-b" : "g-plain";
    const isLast = g.grade === "last";
    const barPct = prizeBarPct(g);
    return `<div class="pline${rem > 0 ? "" : " out"}" data-i="${i}" role="button" tabindex="0" aria-label="${esc(gradeLabel(g.grade))} ${esc(g.name)} 상세 보기">
      <div class="pli">
        <img src="${esc(thumbSrc(g.img))}" alt="${esc(g.name)}" width="92" height="92" decoding="async" loading="eager" onerror="this.onerror=null;this.src='${esc(g.img)}'">
      </div>
      <div class="plc">
        <div class="pl-r1">
          <span class="g ${cls}">${esc(gradeLabel(g.grade))}</span>
          <span class="st${rem > 0 ? "" : " out"}"><i></i>${rem > 0 ? "재고 있음" : "소진 완료"}</span>
        </div>
        <b class="nm">${esc(g.name)}</b>
        <div class="pl-r2">
          <span class="prob">${prizeProbHtml(g, totalRemain)}</span>
          <span class="pl-rem">잔여 ${fmt(rem)}/${fmt(tot)}</span>
        </div>
        <div class="pl-bar"${barPct >= 100 ? " hidden" : ""}>
          <span class="tr"><i style="width:${barPct}%"></i></span>
        </div>
      </div>
    </div>`;
  }).join("") || `<div class="empty">라인업을 불러오는 중…</div>`;
}

/* 라인업 카드 한 장의 수치(재고 상태·당첨 확률·게이지 폭·잔여 수량)만 갱신한다 */
function applyPrizeRow(el, g, totalRemain) {
  const rem = Number(g.remaining) || 0, tot = Number(g.total) || 0;
  const has = rem > 0;
  el.classList.toggle("out", !has);
  const st = el.querySelector(".st");
  if (st) {
    st.classList.toggle("out", !has);
    const html = `<i></i>${has ? "재고 있음" : "소진 완료"}`;
    if (st.innerHTML !== html) st.innerHTML = html;
  }
  const prob = el.querySelector(".prob");
  if (prob) {
    const html = prizeProbHtml(g, totalRemain);
    if (prob.innerHTML !== html) prob.innerHTML = html;
  }
  const bar = el.querySelector(".pl-bar .tr > i");
  if (bar) {
    const w = prizeBarPct(g) + "%";
    if (bar.style.width !== w) bar.style.width = w;
  }
  /* 잔여 100%인 등급은 막대를 그리지 않는다(14행이 전부 밑줄처럼 보이던 문제) */
  const barWrap = el.querySelector(".pl-bar");
  if (barWrap) barWrap.hidden = prizeBarPct(g) >= 100;
  const remTx = el.querySelector(".pl-rem");
  if (remTx) {
    const html = `잔여 ${fmt(rem)}/${fmt(tot)}`;
    if (remTx.textContent !== html) remTx.textContent = html;
  }
  return true;
}

/* ---------------- PRIZE INFO 상세 모달 ---------------- */
/* 여러 종류 중 랜덤 발송 상품의 갤러리 매핑 (기준 이미지 → 실제 구성 이미지들) */
const GALLERY = {
  "assets/en-15-n-blanket.webp": {
    note: "A·B 2종 중 1종 랜덤 배송",
    imgs: ["assets/gallery/en-15-blanket-set.webp"],
    caps: ["2종 구성"]
  },
  "assets/en-16-o-pouch-chiikawa.webp": {
    note: "8종 중 1종 랜덤 배송",
    imgs: ["assets/gallery/en-pouch-8.webp"],
    caps: ["8종 구성"]
  },
  "assets/en-24-w-canister.webp": {
    note: "4종 중 1종 랜덤 배송",
    imgs: ["assets/gallery/en-24-canister-set.webp"],
    caps: ["4종 구성"]
  },
  "assets/ky-12-k-acrylic-stand.webp": {
    note: "12종 중 1종 랜덤 배송",
    imgs: ["assets/ky-12-k-acrylic-stand.webp", "assets/gallery/ky-stand-lineup.webp"],
    caps: ["패키지", "12종 전체"]
  },
  "assets/ky-13-l-acrylic-keychain.webp": {
    note: "12종 중 1종 랜덤 배송",
    imgs: ["assets/ky-13-l-acrylic-keychain.webp", "assets/gallery/ky-key-lineup.webp"],
    caps: ["패키지", "12종 전체"]
  },
  "assets/ky-14-m-sticker-collection.webp": {
    note: "50종 디자인 중 5매 랜덤 배송",
    imgs: ["assets/ky-14-m-sticker-collection.webp", "assets/gallery/ky-sticker-board.webp"],
    caps: ["패키지", "50종 구성"]
  }
};
const pz = { rows: [], g: null, imgs: [], caps: [], idx: 0 };

function galleryOf(g) {
  const def = GALLERY[String(g.img || "")];
  if (def) return def;
  return { note: "", imgs: g.img ? [g.img] : [], caps: [] };
}
function pctTxt(p) {
  if (!isFinite(p) || p <= 0) return "0%";
  if (p >= 99.95) return "100%";
  return (p < 1 ? p.toFixed(2).replace(/0$/, "") : p.toFixed(1)) + "%";
}
/* 초기 확률 = 처음 총량 기준, 현재 확률 = 지금 남은 장수 기준 (LAST는 박스 마지막 티켓 확률) */
function probOf(rows, g) {
  const rest = rows.filter(r => r.grade !== "last");
  const sumT = rest.reduce((a, r) => a + (Number(r.total) || 0), 0);
  const sumR = rest.reduce((a, r) => a + (Number(r.remaining) || 0), 0);
  if (g.grade === "last") {
    return { init: sumT ? 100 / sumT : 0, cur: sumR ? 100 / sumR : 0 };
  }
  return {
    init: sumT ? (Number(g.total) || 0) * 100 / sumT : 0,
    cur: sumR ? (Number(g.remaining) || 0) * 100 / sumR : 0
  };
}

function setPzIdx(k) {
  const n = pz.imgs.length;
  if (!n) return;
  pz.idx = Math.max(0, Math.min(n - 1, k));
  $("#pzTrack").style.transform = `translateX(-${pz.idx * 100}%)`;
  const imgs = $$("#pzTrack img");
  [pz.idx - 1, pz.idx, pz.idx + 1].forEach(j => {
    const im = imgs[j];
    if (im && !im.getAttribute("src")) im.src = im.dataset.src;
  });
  $$("#pzDots i").forEach((d, j) => d.classList.toggle("on", j === pz.idx));
  $("#pzIdx").textContent = (pz.idx + 1) + " / " + n;
  $("#pzPrev").disabled = pz.idx === 0;
  $("#pzNext").disabled = pz.idx === n - 1;
  const cap = pz.caps[pz.idx];
  $("#pzIdx").title = cap ? cap : "";
}

function openPrize(i) {
  const rows = state.lineup[state.sid] || [];
  const g = rows[i];
  if (!g) return;
  pz.rows = rows; pz.g = g;
  const gal = galleryOf(g);
  pz.imgs = gal.imgs.slice();
  pz.caps = gal.caps || [];
  pz.idx = 0;

  const badge = $("#pzGrade");
  badge.className = "pz-badge " + (g.grade === "last" ? "g-last" : isSpGrade(g.grade) ? "g-sp" : g.grade === "A" ? "g-a" : g.grade === "B" ? "g-b" : "");
  badge.textContent = gradeLabel(g.grade);
  $("#pzCount").textContent = (i + 1) + "번째 · " + rows.length + "종";
  $("#pzName").textContent = g.name;

  const s = seriesOf(state.sid);
  const rem = Number(g.remaining) || 0, tot = Number(g.total) || 0;
  $("#pzBrand").textContent = s ? (s.name || s.short) : "포코코드";
  $("#pzPrice").textContent = s && Number(s.price_krw) > 0 ? fmt(s.price_krw) + "원 / 회" : "—";
  const p = probOf(rows, g);
  $("#pzProb").innerHTML = `초기 ${pctTxt(p.init)}<em>→</em>현재 <span class="cur">${pctTxt(p.cur)}</span>`;
  $("#pzShip").textContent = CONFIG.shipText + " · 합배송";
  const leftEl = $("#pzLeft");
  leftEl.innerHTML = `${fmt(rem)}<em>/</em>${fmt(tot)}`;
  leftEl.classList.toggle("out", rem <= 0);

  if (gal.note) { $("#pzRandTx").textContent = gal.note; $("#pzRand").hidden = false; }
  else $("#pzRand").hidden = true;

  $("#pzNote").textContent = g.grade === "last"
    ? "LAST는 박스의 마지막 티켓을 뽑으면 추가로 발송됩니다. 확률은 지금 남은 장수 기준입니다."
    : "확률은 지금 남은 장수 기준입니다. 번호는 자리 번호이고, 상품은 판 시작 전 잠근 배정표 순서대로 서버에서 배정됩니다.";

  $("#pzTrack").innerHTML = pz.imgs.map((src, k) => `<div class="pz-slide"><img ${k === 0 ? `src="${esc(src)}"` : ""} data-src="${esc(src)}" alt="${esc(g.name)}${pz.imgs.length > 1 ? " " + (k + 1) : ""}" draggable="false"></div>`).join("");
  $("#pzDots").innerHTML = pz.imgs.map((_, k) => `<i data-k="${k}" role="button" tabindex="0" aria-label="${k + 1}번째 이미지"></i>`).join("");
  const multi = pz.imgs.length > 1;
  $("#pzPrev").hidden = !multi;
  $("#pzNext").hidden = !multi;
  $("#pzDots").hidden = !multi;
  $("#pzIdx").hidden = !multi;
  setPzIdx(0);
  openModal($("#prizeModal"));
  $(".pz-sheet").scrollTop = 0;
}

function closePrize() {
  closeModal($("#prizeModal"));
}

function bindPrizeCards() {
  ["#prizeGrid"].forEach(sel => {
    const host = $(sel);
    if (!host) return;
    const open = card => { if (card && card.dataset.i != null) openPrize(Number(card.dataset.i)); };
    host.addEventListener("click", e => open(e.target.closest("[data-i]")));
    host.addEventListener("keydown", e => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const card = e.target.closest("[data-i]");
      if (!card) return;
      e.preventDefault();
      open(card);
    });
  });
}

/* ---------------- ticket grid ---------------- */
function renderGrid() {
  const grid = $("#numgrid");
  const m = state.maps[state.sid];
  const total = m ? m.total : 0;
  if (!total) {
    grid.innerHTML = "";
    return;
  }
  let html = "";
  for (let n = 1; n <= total; n++) {
    const taken = m.taken.has(n);
    const on = state.pick === n;
    html += `<button class="n${taken ? " taken" : ""}${on ? " on" : ""}" data-n="${n}" type="button"${taken ? ' tabindex="-1" aria-disabled="true"' : ""} aria-label="${n}번 티켓${taken ? " 뜯김" : ""}">${n}</button>`;
  }
  grid.innerHTML = html;
}

function pickNumber(n) {
  const m = state.maps[state.sid];
  if (!m || m.taken.has(n)) return;
  if (!state.redeemed || state.busy) return;
  if (state.qinfo && state.qinfo.active && !state.qinfo.turn) return;   // 대기 중에는 번호 선택 불가
  state.pick = state.pick === n ? null : n;
  $$("#numgrid .n").forEach(b => b.classList.toggle("on", Number(b.dataset.n) === state.pick));
  $("#pickLabel").innerHTML = `선택 <b>${state.pick ? state.pick : "—"}</b>`;
  renderStage();
  if (state.pick) queuePickBar();
}

/* 아무 번호나 골라줘 — 남은(미사용) 번호 중 하나를 무작위로 골라 선택하고,
   바로 [동의하고 뜯기]를 누를 수 있는 자리로 이동한다. (서버 호출 없음) */
function luckyPick() {
  if (!state.redeemed) {
    toast("교환코드를 먼저 확인해 주세요");
    openCodeModal();
    return;
  }
  if (stageMode() !== "ready") {
    toast(state.qinfo && state.qinfo.active && !state.qinfo.turn ? "아직 내 차례가 아니에요" : "지금은 번호를 고를 수 없어요");
    return;
  }
  const m = state.maps[state.sid];
  if (!m) { toast("번호판을 불러오는 중이에요. 잠시 뒤 다시 눌러 주세요"); return; }
  const total = Number(m.total) || 0;
  const free = [];
  for (let i = 1; i <= total; i++) if (!m.taken.has(i)) free.push(i);
  if (!free.length) { toast("지금은 남은 번호가 없어요"); return; }
  const n = free[Math.floor(Math.random() * free.length)];
  state.pick = n;
  $$("#numgrid .n").forEach(b => b.classList.toggle("on", Number(b.dataset.n) === n));
  $("#pickLabel").innerHTML = `선택 <b>${n}</b>`;
  renderStage();
  const cell = $(`#numgrid .n[data-n="${n}"]`);
  if (cell) {
    cell.classList.remove("pop"); void cell.offsetWidth; cell.classList.add("pop");
    /* 고른 번호가 화면 위쪽에 남도록 스크롤 — 아래에 동의·뜯기 영역과 하단 `동의하고 뽑기` 바가 함께 보인다 */
    const vh = window.innerHeight || 0;
    const y = cell.getBoundingClientRect().top + window.scrollY - Math.round(vh * 0.3);
    window.scrollTo({ top: Math.max(0, y), behavior: "smooth" });
  }
  try { if (navigator.vibrate) navigator.vibrate(12); } catch (e) {}
  setTimeout(() => { queuePickBar(); if (!state.agree) toast(`${n}번을 골랐어요 · 아래 안내에 동의하고 뜯어 주세요`); }, 320);
}

/* ---------------- 선택 번호 하단 고정 바 ----------------
   번호를 고르면 화면 아래에 `선택한 N번 + 다음 단계` 바를 띄운다.
   동의·뽑기 영역이 이미 화면에 보이거나 모달이 열려 있으면 숨긴다(중복 방지). */
let pickBarRaf = 0;
function actionZoneVisible() {
  const btn = $("#btnDraw");
  if (!btn || btn.offsetParent === null) return false;
  const r = btn.getBoundingClientRect();
  const vh = window.innerHeight || 0;
  return r.top < vh - 6 && r.bottom > 0;
}
function queuePickBar() {
  if (pickBarRaf) return;
  pickBarRaf = requestAnimationFrame(() => { pickBarRaf = 0; updatePickBar(); updateDetailBar(); });
}
function updatePickBar() {
  const bar = $("#pickBar");
  if (!bar) return;
  const stage = $("#stage");
  const modalOpen = !!document.querySelector(".modal:not([hidden])");
  /* 푸터(약관·사업자정보 링크)가 화면에 들어오면 바를 지워 링크 탭을 가리지 않는다 */
  const foot = document.querySelector("#scDetail .foot");
  const footVisible = !!foot && foot.getBoundingClientRect().top < (window.innerHeight || 0) - 8;
  const show = !!(state.view === "detail" && stage && !stage.hidden && !$("#scDetail").hidden
    && stageMode() === "ready" && state.pick && !modalOpen && !footVisible && !actionZoneVisible());
  bar.hidden = !show;
  if (!show) return;
  $("#pbNo").textContent = state.pick;
  const left = state.redeemed ? Number(state.redeemed.left) || 0 : 0;
  $("#pbLeft").textContent = left > 0 ? "남은 " + left + "회" : "";
  const needAgree = !state.agree;
  $("#pbGoTx").textContent = needAgree ? "동의하고 뽑기" : "티켓 뜯기";
  $("#btnPickGo").classList.toggle("wait", needAgree);
  $("#btnPickGo").setAttribute("aria-label",
    `선택한 ${state.pick}번${left > 0 ? ` · 남은 ${left}회` : ""} · ${needAgree ? "동의하고 뽑기" : "티켓 뜯기"} 위치로 이동`);
}
function pickBarGo() {
  const target = (!state.agree && !$("#agreeBox").hidden) ? $("#agreeBox") : $("#btnDraw");
  if (!target || target.offsetParent === null) return;
  const top = target.getBoundingClientRect().top + window.scrollY - 64 - Math.max(120, (window.innerHeight || 0) * 0.42);
  window.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
  target.classList.remove("flash-zone");
  void target.offsetWidth;
  target.classList.add("flash-zone");
  setTimeout(() => target.classList.remove("flash-zone"), 1200);
  setTimeout(updatePickBar, 420);
  if (state.agree) { try { $("#btnDraw").focus({ preventScroll: true }); } catch (e) {} }
}

/* ---------------- stage ---------------- */
/* 지금 당장 쓸 수 있는 코드 — 남은 횟수가 있고 기한이 지나지 않은 첫 코드.
   기한이 지났어도 만료 전에 1순위가 되어 서버가 준 보호 시간(grace_until) 안이면 쓸 수 있다. */
function graceLeft(c) {
  const t = c && c.grace_until ? new Date(c.grace_until).getTime() : 0;
  return t > Date.now() ? t - Date.now() : 0;
}
function usableCode() {
  return (state.queue || []).find(c => {
    if (!c || (Number(c.left) || 0) <= 0) return false;
    if (!c.expires_at || new Date(c.expires_at).getTime() > Date.now()) return true;
    return !!c.protected && graceLeft(c) > 0;
  }) || null;
}

function stageMode() {
  if (!state.sid) return "noseries";
  if (!state.redeemed) return "code";
  if (state.busy) return "drawing";
  if ((Number(state.redeemed.left) || 0) <= 0) return "used";
  /* 남은 횟수는 있는데 기한이 지나 쓸 수 있는 코드가 하나도 없으면 만료.
     만료 2분 보호 중인 코드는 usableCode() 가 살아 있는 것으로 보므로 여기서 걸리지 않는다. */
  const usable = usableCode();
  if (!usable && (state.queue || []).length) return "expired";
  if (isExpired(state.redeemed) && !usable) return "expired";
  const s = seriesOf(state.redeemed.series_id);
  if (s && (Number(s.remaining) || 0) <= 0) return "soldout";
  const q = state.qinfo;
  if (q && q.active && !q.turn) return "queued";
  return "ready";
}

function renderStage() {
  const s = seriesOf(state.sid);
  const r = state.redeemed;
  const mode = stageMode();
  /* 사용기한이 지났지만 서버가 준 2분 보호 시간이 남아 있는 상태 (만료 2분 보호 복원) */
  const prot = !!(r && r.protected && graceLeft(r) > 0);
  const stage = $("#stage");
  const hint = $("#stageHint");
  const btn = $("#btnDraw");
  const ct = $("#btnDrawCt");
  const tx = $("#btnDrawTx");

  // 코드 확인 전에는 교환 티켓 박스를 아예 감춤 (코드 확인 순간에만 열린다)
  const showStage = !!r;
  const wasHidden = stage.hidden;
  stage.hidden = !showStage;
  if (showStage && wasHidden) {
    stage.classList.remove("reveal");
    void stage.offsetWidth;
    stage.classList.add("reveal");
  }

  $("#stageSeries").textContent = s ? s.vol + "탄" : "—";
  $("#tkTitle").textContent = s ? s.short + " · 교환 티켓" : "교환 티켓";
  $("#tkSub").textContent = s
    ? `포코코드 · ${s.vol}탄 ${fmt(Number(s.total) || 0)}장 한정 · 실물 배송`
    : "포코코드 · 실물 배송";
  $("#tkCode").textContent = r
    ? (r.multi > 1 ? `${r.codes[0]} +${r.multi - 1}` : r.code)
    : "POKO-••••-••••";
  $("#tkNo").textContent = r
    ? `${Math.min(r.used + 1, r.tickets)}회차 / ${r.tickets}회`
    : "— / —";

  /* 사용기한 — 코드를 확인한 뒤 티켓 카드 아래에 날짜·시각(KST)과 남은 시간을 보여 준다.
     모든 회차를 다 쓴 코드는 남은 시간 대신 '사용 완료'로 표시한다. */
  const expEl = $("#tkExp");
  if (expEl) {
    const usedUp = !!(r && (Number(r.left) || 0) <= 0);
    expEl.hidden = !(r && (r.expires_at || usedUp));
    if (r && (r.expires_at || usedUp)) {
      const k = $("#tkExp .k");
      /* 보호 시간 안에서는 기한 지남(over) 대신 보호 종료 시각을 보여 준다 */
      if (k) k.textContent = usedUp ? "상태" : (prot ? "보호 시간" : "사용기한");
      $("#tkExpWhen").textContent = usedUp ? "사용 완료" : fmtExpiry(prot ? r.grace_until : r.expires_at);
      $("#tkExpLeft").textContent = usedUp ? "" : remainText(prot ? r.grace_until : r.expires_at);
      expEl.classList.toggle("over", usedUp || (!prot && isExpired(r)));
      expEl.classList.toggle("soon", !usedUp && !prot && !isExpired(r) && new Date(r.expires_at).getTime() - Date.now() <= 6 * 3600 * 1000);
    }
  }

  // 동의 박스
  const queued = mode === "queued";
  $("#agreeBox").hidden = queued || mode === "expired" || !(r && (Number(r.left) || 0) > 0 && mode !== "soldout");
  if (!$("#agreeBox").hidden) {
    const c1 = $("#agreeChk"), c2 = $("#agreeChk2");
    if (c1) c1.checked = !!state.agree1;
    if (c2) c2.checked = !!state.agree2;
  }

  // 라스트 10장 대기열: 번호판·동의·뽑기 버튼은 내 차례에만
  const board = $("#stage .pickhead");
  const legend = $("#stage .legend");
  const bnote = $("#stage .board-note");
  if (board) board.hidden = queued || mode === "expired";
  if (bnote) bnote.hidden = queued || mode === "expired";
  $("#numgrid").hidden = queued || mode === "expired";
  if (legend) legend.hidden = queued || mode === "expired";
  btn.hidden = queued;
  const bar = $("#turnBar");
  if (bar) {
    bar.hidden = !(state.qinfo && state.qinfo.active && state.qinfo.turn && mode === "ready");
    if (!bar.hidden) tickTurn();
  }

  // 단계 표시
  const stepOn = mode === "drawing" ? 3 : (r ? ((mode === "ready" || mode === "queued" || mode === "expired") ? 2 : 3) : 1);
  $$("#steps .step").forEach(el => {
    const n = Number(el.dataset.s);
    el.classList.toggle("on", n === stepOn && mode !== "used" && mode !== "expired");
    el.classList.toggle("done", n < stepOn || ((mode === "used" || mode === "expired") && n <= 2));
  });

  // 잠금/힌트/버튼
  stage.classList.toggle("locked", !(mode === "ready" || mode === "drawing"));
  const label = $("#pickLabel");
  label.innerHTML = `선택 <b>${state.pick ? state.pick : "—"}</b>`;

  const canPick = mode === "ready" || mode === "drawing";
  btn.disabled = true;
  btn.classList.remove("ready");
  ct.textContent = "";
  tx.textContent = "티켓 뜯기";
  hint.textContent = "코드를 확인하면 티켓 번호가 열립니다";

  if (mode === "noseries") {
    hint.textContent = "시리즈를 먼저 선택해 주세요";
  } else if (mode === "code") {
    hint.textContent = "코드를 확인하면 티켓 번호가 열립니다";
  } else if (mode === "used") {
    tx.textContent = "코드 사용 완료";
    ct.textContent = "0회";
    hint.textContent = "이 코드는 모든 횟수를 사용했어요 · 다음 코드를 넣으면 이어서 뽑을 수 있어요";
  } else if (mode === "expired") {
    tx.textContent = "사용기한 만료";
    ct.textContent = "중지";
    hint.innerHTML = `사용기한이 지나 코드가 중지되었어요. <b>${refundTxt(r.used)}</b>`;
  } else if (mode === "soldout") {
    tx.textContent = "시리즈 완판";
    hint.textContent = "준비된 수량이 모두 소진되었어요";
  } else if (mode === "drawing") {
    tx.textContent = "뜯는 중…";
    hint.textContent = "잠시만 기다려 주세요";
  } else if (mode === "queued") {
    hint.textContent = "내 차례가 되면 번호판이 열립니다";
  } else if (mode === "ready") {
    ct.textContent = `남은 ${r.left}회`;
    if (!state.agree) {
      tx.textContent = "동의 후 뜯을 수 있어요";
      hint.textContent = "위 안내에 동의해 주세요";
    } else if (!state.pick) {
      tx.textContent = "번호를 골라 주세요";
      hint.textContent = prot
        ? "만료 2분 보호 중이에요 · 보호 시간 안에 번호를 골라 주세요"
        : "뜯고 싶은 티켓 번호를 탭하세요";
    } else {
      tx.textContent = `${state.pick}번 티켓 뜯기`;
      hint.textContent = prot
        ? `${state.pick}번 티켓을 뜯으면 바로 당첨 결과가 열립니다 · 보호 시간 안이에요`
        : `${state.pick}번 티켓을 뜯으면 바로 당첨 결과가 열립니다`;
      btn.disabled = false;
      btn.classList.add("ready");
    }
  }
  if (canPick && !state.pick && state.agree) label.innerHTML = `선택 <b>—</b>`;
  /* 모든 회차를 쓴 코드 — 남은 코드를 바로 넣는 버튼을 보여 준다 */
  const nextBtn = $("#btnNextCode");
  if (nextBtn) nextBtn.hidden = mode !== "used";
  renderQueueCard();
  updatePickBar();
}

/* ---------------- code / verify ---------------- */
const ICON_ERR = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/></svg>`;
const ICON_OK = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg>`;
const ICON_INFO = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.6h.01"/></svg>`;

function setMsg(type, html) {
  const el = $("#codeMsg");
  el.hidden = false;
  el.className = "code-msg " + type;
  el.innerHTML = html;
}
/* 새 코드를 입력·붙여넣기 시작하면 이전 오류·안내 문구를 즉시 지운다
   (고치고 있는데 예전 빨간 박스가 남아 있으면 고객이 헷갈린다) */
function clearCodeErr() {
  const el = $("#codeMsg");
  if (!el) return;
  if (el.classList.contains("err") || el.classList.contains("info")) {
    el.hidden = true;
    el.className = "code-msg";
    el.innerHTML = "";
  }
}
function renderCodeMeta() {
  const el = $("#metaLeft");
  if (!el) return;   /* #codeMeta(.meta2) 삭제(1차 피드백) — 요소가 없으면 조용히 건너뛴다 */
  if (state.redeemed) {
    const left = Number(state.redeemed.left) || 0;
    el.textContent = left > 0 ? `남은 뽑기 ${left}회` : "코드 사용 완료";
    el.style.color = left > 0 ? "" : "var(--ink3)";
  } else {
    el.textContent = "코드 확인 전";
    el.style.color = "var(--ink3)";
  }
}

function renderCodeMsg() {
  const el = $("#codeMsg");
  const r = state.redeemed;
  /* 확인된 코드가 없을 때도 방금 띄운 오류 문구는 화면 갱신에 지워지지 않게 둔다
     (시리즈 이동·입력 변경·코드 지우기는 각자 문구를 직접 닫는다) */
  if (!r) { if (!el.classList.contains("err")) el.hidden = true; return; }
  const left = Number(r.left) || 0;
  el.hidden = false;
  if (left > 0) {
    el.className = "code-msg ok";
    const scope = r.multi > 1 ? `${r.multi}개 코드 · 총 ${r.tickets}회` : `${r.tickets}회`;
    /* 이미 사용한 코드를 빼고 확인했으면 그 사실을 함께 남긴다 (v1.1.8) */
    const skipNote = Number(r.skippedUsed) > 0
      ? `<em class="msg-sub">이미 사용한 코드 ${Number(r.skippedUsed)}개는 제외하고 남은 ${r.multi}개로 코드를 확인했어요.</em>`
      : "";
    el.innerHTML = ICON_OK + `<span><b>${r.series_vol}탄 ${esc(r.series_short)}</b> · ${scope} 코드 확인 완료 — 남은 <b>${left}회</b>${skipNote}</span>`;
  } else {
    el.className = "code-msg err";
    el.innerHTML = ICON_ERR + `<span>${r.multi > 1 ? `${r.multi}개 코드` : "이 코드"}는 <b>${r.tickets}회를 모두 사용</b>했어요. 새 코드를 입력해 주세요.</span>`;
  }
}

/* ---------------- 사용을 마친 코드 — 당첨 결과 다시 보기 ----------------
   이미 모든 횟수를 쓴 코드를 넣으면 오류 문구 대신 그 코드로 뽑은 결과 카드를 보여 준다.
   ?code= 딥링크로 같은 코드를 다시 열었을 때도 동작한다. */
let histSrc = null;      // 지금 #histModal 에 그려진 결과 (모아보기용 · v1.0.3)
async function showCodeHistory(code) {
  let res;
  try {
    res = await rpc("ck_code_results", { p_code: code });
  } catch (e) {
    return false;
  }
  if (!res || !res.ok) return false;
  if (!Array.isArray(res.drawn) || !res.drawn.length) return false;
  renderHistory(res);
  if (!$("#codeModal").hidden) closeCodeModal();
  openModal($("#histModal"));
  const list = $("#histList");
  if (list) list.scrollTop = 0;
  return true;
}

function renderHistory(res) {
  const drawn = Array.isArray(res.drawn) ? res.drawn : [];
  $("#histSub").textContent =
    `${res.series_vol}탄 ${res.series_short} · ${drawn.length}개 결과 · CODE ${res.code}`;
  $("#histList").innerHTML = drawn.map(d => {
    const isLast = d.grade === "last" || d.is_last === true;
    const cls = isLast ? "last" : isSpGrade(d.grade) ? "sp" : d.grade === "A" ? "a" : d.grade === "B" ? "b" : "";
    const gt = isLast ? `LAST<em>상</em>`
      : isSpGrade(d.grade) ? `${esc(d.grade)}<em>등급</em>`
      : `${esc(d.grade)}<em>상</em>`;
    const raw = d.img_url || "";
    const img = raw
      ? `<img src="${esc(thumbSrc(raw))}" data-fb="${esc(raw)}" alt="" loading="lazy">`
      : "";
    const when = d.drawn_at ? timeLabel(d.drawn_at) : "";
    return `<div class="hit${isLast ? " last" : ""}" data-i="${drawn.indexOf(d)}" role="button" tabindex="0" aria-label="${esc(d.prize_name || "")} 결과 다시 보기·이미지 저장">
      <span class="hit-g ${cls}">${gt}</span>
      <span class="hit-img">${img}</span>
      <span class="hit-tx"><b>${esc(d.prize_name || "")}</b><span>${d.ticket_no ? `No.${d.ticket_no}` : "LAST 보너스"}${when ? " · " + esc(when) : ""}</span></span>
      <span class="hit-go" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11"/><path d="M7.5 10.5 12 15l4.5-4.5"/><path d="M5 19h14"/></svg>
      </span>
    </div>`;
  }).join("");
  $$("#histList img").forEach(im => im.addEventListener("error", () => {
    const fb = im.dataset.fb;
    if (fb && im.src !== fb) { im.src = fb; }
  }, { once: true }));
  /* 목록의 결과를 누르면 그 결과를 결과 모달로 다시 열어 준다 — 거기서 이미지 저장 */
  $$("#histList .hit").forEach(el => {
    const open = () => openHistoryItem(drawn[Number(el.dataset.i)], res);
    el.addEventListener("click", open);
    el.addEventListener("keydown", e => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    });
  });
  /* 2개 이상이면 「모아보기」로 같은 카드 그리드를 연다 (v1.0.3) */
  histSrc = {
    code: res.code,
    series_id: res.series_id,
    series_vol: res.series_vol,
    series_short: res.series_short,
    items: drawn.map(d => ({
      grade: d.grade, name: d.prize_name, img: d.img_url || "",
      ticket_no: d.ticket_no || null, code: res.code,
      series_id: res.series_id, series_vol: res.series_vol, series_short: res.series_short,
      is_last: d.is_last === true || d.grade === "last", is_bonus: false
    }))
  };
  const hb = $("#histBatch");
  if (hb) hb.hidden = drawn.length < 2;
}

/* 다시 보기 목록의 한 줄 → 결과 모달 재열람 (결과 이미지 저장 버튼 그대로 사용) */
function openHistoryItem(d, res) {
  if (!d || !res) return;
  const item = {
    code: res.code,
    series_id: res.series_id,
    series_vol: res.series_vol,
    series_short: res.series_short,
    grade: d.grade,
    name: d.prize_name,
    img: d.img_url || "",
    ticket_no: d.ticket_no || null,
    left: 0,
    series_remaining: 0,
    bonus: null,
    fromHistory: true
  };
  if (!$("#histModal").hidden) closeModal($("#histModal"));
  showResult(item);
}

/* ---------------- 내 뽑기 — 이 기기에 남기는 당첨 기록 ----------------
   「내 뽑기」 메뉴를 눌렀을 때 네트워크를 기다리지 않고 바로 보여 주려고,
   이 기기에서 뽑은 결과를 localStorage 에 남긴다. 서버 기록(ck_code_results)이
   더 정확하므로, 여기 기록은 화면을 빨리 열고 오프라인에서도 보여 주는 용도다. */
const RESULTS_KEY = "kujicode.results.v1";
const RESULTS_MAX = 60;
function localResults() {
  try {
    const a = JSON.parse(localStorage.getItem(RESULTS_KEY) || "[]");
    return Array.isArray(a) ? a.filter(r => r && r.code && r.prize_name) : [];
  } catch (e) { return []; }
}
function rememberResult(res) {
  if (!res || res.fromHistory || !res.code) return;
  try {
    const list = localResults();
    const rec = {
      code: res.code,
      series_id: res.series_id || "",
      series_vol: res.series_vol || 0,
      series_short: res.series_short || "",
      ticket_no: res.ticket_no || null,
      grade: res.grade || "",
      prize_name: res.name || res.prize_name || "",
      img_url: res.img || "",
      is_last: res.grade === "last",
      drawn_at: new Date().toISOString()
    };
    const key = r => `${r.code}|${r.ticket_no || ""}|${r.grade}|${r.prize_name}`;
    const seen = new Set(list.map(key));
    if (!seen.has(key(rec))) list.push(rec);
    try { localStorage.setItem(RESULTS_KEY, JSON.stringify(list.slice(-RESULTS_MAX))); } catch (e) {}
  } catch (e) {}
}
/* 코드(없으면 가장 최근 코드)의 기록을 renderHistory 가 쓰는 모양으로 */
function localHistoryFor(code) {
  const all = localResults();
  if (!all.length) return null;
  const target = code || all[all.length - 1].code;
  const rows = all.filter(r => r.code === target);
  if (!rows.length) return null;
  const last = rows[rows.length - 1];
  return {
    code: target,
    series_id: last.series_id,
    series_vol: last.series_vol,
    series_short: last.series_short,
    drawn: rows.map(r => ({
      ticket_no: r.ticket_no, grade: r.grade, prize_name: r.prize_name,
      img_url: r.img_url, is_last: !!r.is_last, drawn_at: r.drawn_at
    }))
  };
}
/* 코드 하나의 결과 열기 — 이 기기 기록을 먼저 보여 주고, 없으면 서버 기록을 본다 */
async function openHistoryFor(code) {
  const local = localHistoryFor(code);
  if (local) {
    renderHistory(local);
    if (!$("#codeModal").hidden) closeCodeModal();
    openModal($("#histModal"));
    const list = $("#histList");
    if (list) list.scrollTop = 0;
    return true;
  }
  return showCodeHistory(code);
}
/* 「내 뽑기」 메뉴 — 저장된 결과 → 서버 기록 → 코드 입력(조회) 순으로 안내 */
async function openMyDraw() {
  /* v1.1.12 — 열기 전에 서버에 없는 옛 기록(이전 테스트 60건 등)을 먼저 정리한다 */
  try { await pruneLocalRecords(); } catch (e) {}
  /* v1.0.3 — 이 기기 기록이 2개 이상이면 마지막 1건만 보여 주지 않고
     「내가 뽑은 상품 한눈에 보기」로 이 기기에서 뽑은 결과를 모아 보여 준다.
     (1장짜리 코드를 10개 연속으로 뽑으면 「내 뽑기」에 마지막 1개만 보이던 문제) */
  const all = localResults();
  if (all.length >= 2) {
    const items = all.slice().reverse().map(r => ({
      grade: r.grade, name: r.prize_name, img: r.img_url || "",
      ticket_no: r.ticket_no || null, code: r.code || "",
      series_id: r.series_id || "", series_vol: r.series_vol || 0, series_short: r.series_short || "",
      is_last: r.is_last === true || r.grade === "last", is_bonus: false
    }));
    if (openBatchModal(items, { title: "내가 뽑은 상품 한눈에 보기", lookup: true })) return;
  }
  const used = usedCodes();
  /* v1.0.2 부터 used 에는 '뽑기를 끝낸 코드'만 들어간다. 일부만 뽑고 앱을 나간 경우처럼
     used 가 비어 있어도, 이 기기에 남은 당첨 기록(kujicode.results)의 최근 코드로 찾아 간다. */
  const seen = localResults();
  const candidates = [];
  if (used.length) candidates.push(used[used.length - 1]);
  if (seen.length) candidates.push(seen[seen.length - 1].code);
  for (const code of candidates.filter((c, i, a) => c && a.indexOf(c) === i)) {
    const local = localHistoryFor(code);
    if (local) {
      renderHistory(local);
      openModal($("#histModal"));
      const list = $("#histList");
      if (list) list.scrollTop = 0;
      return;
    }
    const shown = await showCodeHistory(code);
    if (shown) return;
  }
  openCodeModal({ mode: "lookup" });
}

/* ---------------- 다중 코드 입력 (최대 10개) ---------------- */
const CODE_MAX = 10;
const CODE_RE = /^(POKO|CHII)-[A-Z0-9]{4}-[A-Z0-9]{4}$/;
const nthCode = k => `${k + 1}번째 코드`;

function codeInputs() { return Array.from($$("#codeFields input")); }
function toggleRowClear() { $("#codeClear").hidden = $("#codeInput").value.length === 0; }

/* 필수 확인은 번호판 아래 '뽑기 직전 동의' 1곳으로 일원화했다 (v32). */

/* ---------------- 전체 메시지 붙여넣기 ----------------
   카톡·문자로 받은 안내문을 통째로 복사해 두고 누르면, 그 안의 교환코드만 골라
   입력칸에 한 줄씩 채운다. 이 기기에서 이미 사용한 코드와 중복 코드는 거르고
   한 번에 10개까지만 넣은 뒤, 남은 개수와 이어서 넣는 방법을 알려 준다. */
/* v1.0.2 — 키를 v2로 올려 리셋했다. v1 은 '확인만 하고 아직 뽑지 않은 코드'까지 저장돼
   붙여넣기 때 멀쩡한 코드가 빠지는 원인이었다. 이제는 실제로 뽑기를 끝내(left=0) 쓴 코드만 적는다. */
const USED_CODES_KEY = "kujicode.used.v2";
function usedCodes() {
  try {
    const a = JSON.parse(localStorage.getItem(USED_CODES_KEY) || "[]");
    return Array.isArray(a) ? a.map(normalize) : [];
  } catch (e) { return []; }
}
function rememberUsedCodes(codes) {
  const list = usedCodes();
  (codes || []).forEach(c => {
    const v = normalize(c);
    if (v && CODE_RE.test(v) && !list.includes(v)) list.push(v);
  });
  try { localStorage.setItem(USED_CODES_KEY, JSON.stringify(list.slice(-300))); } catch (e) {}
}

/* ---------------- 옛 기록 자동 정리 (v1.1.12) ----------------
   이 기기(localStorage)에 남은 뽑기·사용코드 기록 중 서버 ck_codes 에 없는 코드는 지운다.
   (이전 테스트 때 저장된 1탄 60건이 계속 「내 뽑기」에 뜨던 문제)
   · 서버가 확실히 답했을 때만 지운다 — 통신 실패·응답 이상이면 아무것도 건드리지 않는다.
   · 한 번에 200개까지만 확인하고, 확인하지 못한 코드의 기록은 그대로 둔다. */
async function pruneLocalRecords() {
  const results = localResults();
  const used = usedCodes();
  const codes = Array.from(new Set([
    ...results.map(r => normalize(r.code)).filter(v => CODE_RE.test(v)),
    ...used.filter(v => CODE_RE.test(v))
  ])).slice(0, 200);
  if (!codes.length) return { removed: 0 };

  let res;
  try {
    res = await rpc("ck_codes_exist", { p_codes: codes });
  } catch (e) {
    return { removed: 0, offline: true };          /* 확인 실패 → 그대로 둔다 */
  }
  if (!res || res.ok !== true || !Array.isArray(res.found)) return { removed: 0, offline: true };

  const checked = new Set(codes);
  const found = new Set(res.found.map(v => normalize(v)));
  const keepResults = results.filter(r => {
    const c = normalize(r.code);
    return !checked.has(c) || found.has(c);
  });
  const keepUsed = used.filter(c => {
    const v = normalize(c);
    return !checked.has(v) || found.has(v);
  });

  const deadResults = results.length - keepResults.length;
  const deadUsed = used.length - keepUsed.length;
  if (!deadResults && !deadUsed) return { removed: 0 };

  try {
    if (deadResults) localStorage.setItem(RESULTS_KEY, JSON.stringify(keepResults));
    if (deadUsed) localStorage.setItem(USED_CODES_KEY, JSON.stringify(keepUsed));
  } catch (e) {}
  return { removed: deadResults + deadUsed, codes: deadResults };
}
/* 안내문에서 교환코드만 추출 — 대소문자·줄바꿈·하이픈·칸띄우기와 상관없이 */
function extractCodes(text) {
  const raw = String(text || "").toUpperCase();
  const out = [];
  const re = /(?:POKO|CHII)[-\s]?[A-Z0-9]{4}[-\s]?[A-Z0-9]{4}/g;
  let m;
  while ((m = re.exec(raw))) {
    const tail = raw.charAt(m.index + m[0].length);
    if (/[A-Z0-9]/.test(tail)) continue;          // 더 긴 글자의 일부면 코드가 아니다
    const c = normalize(m[0]);
    if (CODE_RE.test(c) && !out.includes(c)) out.push(c);
  }
  return out;
}
function setCodeRows(list) {
  const vals = list.slice(0, CODE_MAX);
  while (codeInputs().length > Math.max(1, vals.length)) {
    const extra = $$("#codeFields .field.extra");
    if (!extra.length) break;
    extra[extra.length - 1].remove();
  }
  while (codeInputs().length < vals.length) appendCodeRow();
  codeInputs().forEach((inp, k) => { inp.value = vals[k] || ""; });
  renumberRows();
  syncAddBtn();
  toggleRowClear();
}
function applyPastedCodes(found) {
  const used = usedCodes();
  const current = codeInputs().map(i => normalize(i.value)).filter(Boolean);
  /* 붙여넣은 안내문의 코드를 세 갈래로 나눈다 — 새 코드 · 이미 입력칸에 있는 코드 · 이미 뽑기를 끝낸 코드 */
  const inInput = found.filter(c => current.includes(c));
  const usedLocal = found.filter(c => !current.includes(c) && used.includes(c));
  const fresh = found.filter(c => !current.includes(c) && !used.includes(c));
  const keep = current.slice(0, CODE_MAX);
  const take = fresh.slice(0, Math.max(0, CODE_MAX - keep.length));
  const rest = Math.max(0, fresh.length - take.length);      // 10개를 넘겨 못 넣은 수
  /* 뺀 코드가 '입력칸 중복'인지 '사용 완료'인지 뭉뚱그리지 않고 정확히 나눠 안내한다 */
  const skipParts = [];
  if (inInput.length) skipParts.push(`이미 입력된 코드 <b>${inInput.length}개</b>`);
  if (usedLocal.length) skipParts.push(`이미 사용한 코드 <b>${usedLocal.length}개</b>`);
  const skipTxt = skipParts.length ? skipParts.join(", ") + "는 빼고 " : "";
  if (take.length) {
    setCodeRows(keep.concat(take));
    if (state.redeemed) resetRedeem();
    toggleRowClear();
  }
  if (rest > 0) {
    setMsg("info", ICON_INFO + `<span><b>한 번에 최대 ${CODE_MAX}개까지 가능해요.</b> ${skipTxt}${take.length}개를 먼저 입력했어요. 나머지 <b>${rest}개</b>는 뽑기 완료 후 같은 메시지를 다시 붙여넣으면 이어서 입력돼요.</span>`);
  } else if (!take.length) {
    /* 넣은 코드가 이미 이 기기에서 쓴 코드뿐이면, 막지 않고 그 코드의 당첨 결과를 바로 보여 준다 */
    if (usedLocal.length) {
      openHistoryFor(usedLocal[0]).then(shown => {
        if (shown) return;
        /* 결과 기록을 찾지 못했으면 '새 코드가 없다'고 막지 않고, 결과를 확인하는 길을 준다 */
        setMsg("info", ICON_INFO + `<span><b>이미 뽑기가 완료된 코드${usedLocal.length > 1 ? ` ${usedLocal.length}개` : ""}예요.</b> 당첨 결과를 확인하시겠어요?</span>`
          + `<button class="msg-link" type="button" data-hist="${esc(usedLocal[0])}">당첨 결과 확인</button>`);
        $$("#codeMsg [data-hist]").forEach(b => b.addEventListener("click", () => openHistoryFor(b.dataset.hist)));
      });
      return;
    }
    setMsg("info", ICON_INFO + `<span>이미 입력된 코드 <b>${inInput.length}개</b>예요. 다른 코드를 넣거나 바로 코드 확인을 눌러 주세요.</span>`);
  } else if (skipTxt) {
    setMsg("ok", ICON_OK + `<span>${skipTxt}<b>${take.length}개</b>를 넣었어요. ${codeMode === "lookup" ? "<b>내 결과 확인하기</b>를 누르면 결과를 보여 드려요." : "아래 버튼을 눌러 코드를 확인해 주세요."}</span>`);
  } else {
    setMsg("ok", ICON_OK + `<span>교환코드 <b>${take.length}개</b>를 넣었어요. ${codeMode === "lookup" ? "<b>내 결과 확인하기</b>를 누르면 결과를 보여 드려요." : "아래 버튼을 눌러 코드를 확인해 주세요."}</span>`);
  }
  renderVerifyBtn();   /* 붙여넣기(버튼·직접 붙여넣기)로 유효한 코드가 들어오면 시작 버튼 활성화 */
}
async function pasteFromClipboard() {
  let text = "";
  try {
    text = await navigator.clipboard.readText();
  } catch (e) {
    setMsg("err", ICON_ERR + "<span>클립보드를 읽을 수 없어요. 입력칸을 길게 눌러 <b>붙여넣기</b> 해 주세요.</span>");
    try { codeInputs()[0].focus(); } catch (err) {}
    return;
  }
  const found = extractCodes(text);
  if (!found.length) {
    setMsg("err", ICON_ERR + "<span>복사한 메시지에서 교환코드를 찾지 못했어요. <b>POKO-XXXX-XXXX</b> 형태인지 확인해 주세요.</span>");
    return;
  }
  applyPastedCodes(found);
}

function syncAddBtn() {
  const n = codeInputs().length;
  const btn = $("#btnAddCode");
  if (!btn) return;
  $("#addCodeCt").textContent = `${n} / ${CODE_MAX}`;
  const full = n >= CODE_MAX;
  btn.disabled = full;
  btn.title = full ? `코드는 최대 ${CODE_MAX}개까지 입력할 수 있어요` : "";
}

function renumberRows() {
  $$("#codeFields .field.extra").forEach((row, i) => {
    const no = i + 2;
    row.dataset.row = i + 1;
    const rn = $(".rn", row); if (rn) rn.textContent = no;
    const inp = $("input", row); if (inp) inp.setAttribute("aria-label", `${no}번째 교환코드`);
    const rm = $(".rm", row); if (rm) rm.setAttribute("aria-label", `${no}번째 코드 삭제`);
  });
}

function appendCodeRow() {
  const n = codeInputs().length;
  const no = n + 1;
  const row = document.createElement("div");
  row.className = "field extra";
  row.dataset.row = n;
  row.innerHTML = `<span class="rn" aria-hidden="true">${no}</span>
    <input type="text" inputmode="text" autocomplete="off" autocapitalize="characters" spellcheck="false"
           maxlength="14" placeholder="POKO-XXXX-XXXX" aria-label="${no}번째 교환코드">
    <button class="rm" type="button" aria-label="${no}번째 코드 삭제">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
    </button>`;
  $("#codeFields").appendChild(row);
  renumberRows();
  syncAddBtn();
  return row;
}

function addCodeRow() {
  if (codeInputs().length >= CODE_MAX) { toast(`한 번에 최대 ${CODE_MAX}개까지 가능해요`); return; }
  const row = appendCodeRow();
  const inp = $("input", row);
  inp.focus();
  try { inp.scrollIntoView({ behavior: "smooth", block: "center" }); } catch (e) {}
}

function removeCodeRow(row) {
  if (!row) return;
  row.remove();
  renumberRows();
  syncAddBtn();
  resetRedeem();
}

function clearExtraRows() {
  $$("#codeFields .field.extra").forEach(r => r.remove());
  renumberRows();
  syncAddBtn();
}

/* 교환코드 입력칸을 처음 상태로 — 확인하지 않은 입력값·추가 칸·오류 문구를 함께 정리 */
function resetCodeInputs() {
  const first = $("#codeInput");
  if (first) first.value = "";
  const clr = $("#codeClear");
  if (clr) clr.hidden = true;
  clearExtraRows();
  const msg = $("#codeMsg");
  if (msg) { msg.hidden = true; msg.innerHTML = ""; }
  renderVerifyBtn();   /* 빈 입력으로 돌아갔으니 시작 버튼 비활성화 */
}

/* 문제가 있는 입력칸을 흔들어 표시 */
function markRow(k) {
  const inputs = codeInputs();
  const inp = inputs[k];
  if (!inp) return;
  const row = inp.closest(".field");
  if (row) {
    row.classList.remove("shake");
    void row.offsetWidth;
    row.classList.add("shake");
    setTimeout(() => row.classList.remove("shake"), 700);
  }
  try { inp.focus(); } catch (e) {}
}

/* 코드 여러 개 → 화면이 쓰는 하나의 티켓 묶음으로 합산 */
function aggregateQueue(queue) {
  const list = (queue || []).filter(c => c && (Number(c.tickets) || 0) > 0);
  if (!list.length) return null;
  const first = list[0];
  const tickets = list.reduce((a, c) => a + (Number(c.tickets) || 0), 0);
  const used = list.reduce((a, c) => a + (Number(c.used) || 0), 0);
  /* 여러 코드를 묶었을 때는 ‘아직 살아 있는’ 기한 중 가장 빠른 것을 보여 준다.
     모두 지났을 때만 만료 상태가 된다(한 코드만 만료됐다고 다른 코드까지 막지 않는다). */
  const exps = list.map(c => c.expires_at).filter(Boolean).sort();
  const now = Date.now();
  const live = exps.filter(e => new Date(e).getTime() > now);
  return {
    code: list.length > 1 ? `${first.code} 외 ${list.length - 1}개` : first.code,
    codes: list.map(c => c.code),
    multi: list.length,
    series_id: first.series_id,
    series_vol: first.series_vol,
    series_short: first.series_short,
    tickets,
    used,
    left: Math.max(tickets - used, 0),
    /* 여러 코드를 묶었을 때는 가장 먼저 끝나는 기한을 보여 준다 */
    expires_at: live[0] || exps[0] || null,
    expired_codes: list.filter(c => c.expires_at && new Date(c.expires_at).getTime() <= now).length,
    /* 만료 2분 보호 중인 코드 — 보호 종료 시각이 남아 있으면 화면은 만료가 아니라 이어서 뽑기 상태 */
    protected: list.some(c => c.protected && c.grace_until && new Date(c.grace_until).getTime() > now),
    grace_until: list.filter(c => c.protected && c.grace_until && new Date(c.grace_until).getTime() > now)
      .map(c => c.grace_until).sort()[0] || null,
    series_remaining: Number(first.series_remaining) || 0
  };
}

function resetRedeem() {
  state.redeemed = null;
  state.queue = [];
  state.pick = null;
  state.sessionBatchDraws = [];
  state.qinfo = null;
  state.qWarn = null;
  state.qSeen = false;
  state.qDeadline = 0;
  const msg = $("#codeMsg");
  if (msg) msg.hidden = true;
  renderAll();
}

/* ---------------- 코드 확인 버튼 상태 (확인 완료 → 티켓 번호 선택하기) ---------------- */
function codesConfirmed() {
  const r = state.redeemed;
  if (!r || (Number(r.left) || 0) <= 0) return false;
  const now = codeInputs().map(i => normalize(i.value)).filter(Boolean).sort();
  const was = (r.codes || []).map(normalize).filter(Boolean).sort();
  if (!now.length || now.length !== was.length) return false;
  return now.every((v, k) => v === was[k]);
}

/* 입력한 코드 중 값이 있는 칸이 모두 유효한 형식(CODE_RE)인가 — 빈 입력이면 false */
function codeInputsValid() {
  const filled = codeInputs().map(i => normalize(i.value)).filter(Boolean);
  return filled.length > 0 && filled.every(v => CODE_RE.test(v));
}

function renderVerifyBtn() {
  const btn = $("#btnVerify");
  if (!btn) return;
  const look = codeMode === "lookup";
  const done = !look && codesConfirmed();
  btn.classList.toggle("is-verified", done);
  const tx = $("#btnVerifyTx");
  if (tx) tx.textContent = look ? "내 결과 확인하기"
    : (done ? "티켓 번호 선택하기" : "코드 확인하고 뽑기 시작");
  btn.setAttribute("aria-label", look ? "내 결과 확인하기"
    : (done ? "티켓 번호 선택하기 — 번호판으로 이동" : "코드 확인하고 뽑기 시작"));
  /* 코드 미입력·형식 오류면 시작 버튼을 비활성화 — 유효한 형식(POKO-XXXX-XXXX)일 때만 연다 */
  btn.disabled = !!state.verifying || !(done || codeInputsValid());
}

/* 동의 상태 한 곳에서 바꾸기 — 저장하지 않는다. 체크박스 2개를 함께 맞춘다 */
function setAgree(v) {
  state.agree1 = state.agree2 = !!v;
  state.agree = !!v;
  const c1 = $("#agreeChk"), c2 = $("#agreeChk2");
  if (c1) c1.checked = state.agree1;
  if (c2) c2.checked = state.agree2;
}

/* 번호판(티켓 선택 영역)으로 부드럽게 이동 — 상단 고정 바를 고려한 오프셋 */
function scrollToBoard() {
  const head = $("#stage .pickhead");
  const target = (head && !head.hidden) ? head : $("#stage");
  if (!target) return;
  const top = target.getBoundingClientRect().top + window.scrollY - 64;
  window.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
}

async function verifyCode(auto) {
  const inputs = codeInputs();
  const btn = $("#btnVerify");
  const vals = inputs.map(i => normalize(i.value));
  inputs.forEach((i, k) => { if (i.value !== vals[k]) i.value = vals[k]; });

  /* 필수 확인 2개 없이는 확인(제출)을 진행하지 않는다 — ?code= 딥링크 자동 확인은 제외
     (딥링크는 안내 링크로 바로 넘어오는 길이고, 실제 뽑기는 번호판의 동의 체크로 한 번 더 막힌다) */
  // 값이 있는 칸만 검증 (빈 칸은 무시)
  const filled = vals.map((v, k) => ({ v, k })).filter(f => !!f.v);
  if (!filled.length) {
    setMsg("err", ICON_ERR + "<span>교환코드를 입력해 주세요.</span>");
    inputs[0].focus();
    return false;
  }
  const many = filled.length > 1;
  for (const f of filled) {
    if (!CODE_RE.test(f.v)) {
      setMsg("err", ICON_ERR + `<span>${many ? `<b>${nthCode(f.k)}</b> ` : ""}형식이 올바르지 않아요. <b>POKO-XXXX-XXXX</b> 형태로 입력해 주세요.</span>`);
      markRow(f.k);
      return false;
    }
  }
  const seen = new Map();
  for (const f of filled) {
    if (seen.has(f.v)) {
      setMsg("err", ICON_ERR + `<span><b>${nthCode(seen.get(f.v))}</b>와 <b>${nthCode(f.k)}</b>에 같은 코드가 들어갔어요. 서로 다른 코드를 넣어 주세요.</span>`);
      markRow(f.k);
      return false;
    }
    seen.set(f.v, f.k);
  }

  btn.disabled = true;
  state.verifying = true;
  const vtx = $("#btnVerifyTx");
  if (vtx) vtx.textContent = "확인 중…";
  else btn.textContent = "확인 중…";
  const rows = [];
  /* v1.1.8 — 여러 코드를 한 번에 넣었는데 그중 일부가 이미 다 쓴 코드여도
     거기서 멈추지 않고 나머지 코드를 계속 확인한다(예전에는 1개만 걸려도 번호판이 열리지 않았다). */
  const skippedUsed = [];
  const fail = (k, html) => { setMsg("err", ICON_ERR + `<span>${html}</span>`); markRow(k); return false; };
  try {
    for (const f of filled) {
      let res;
      try {
        res = await rpc("ck_redeem", { p_code: f.v, p_session: state.session });
      } catch (e) {
        return fail(f.k, `<b>${nthCode(f.k)}</b>를 확인하지 못했어요. ${esc(errText(e))}`);
      }
      if (!res || !res.ok) {
        /* 사용기한 만료 — 코드는 중지되고 결제 금액은 환불된다.
           이미 뽑은 회차가 있으면 결과를 다시 볼 수 있게 버튼을 함께 준다. */
        if (res && res.reason === "expired") {
          const usedCnt = Number(res.used) || 0;
          if ((Number(res.left) || 0) <= 0) {
            rememberUsedCodes([res.code || f.v]);
            const shown = await openHistoryFor(res.code || f.v);
            if (shown) return false;
          }
          const when = res.expires_at ? fmtExpiry(res.expires_at) : "";
          const pre = many ? `<b>${nthCode(f.k)}</b> — ` : "";
          const sub = [when ? `사용기한 ${when}` : "",
                       usedCnt > 0 ? `이미 뽑은 ${usedCnt}회는 그대로 발송됩니다` : ""]
                       .filter(Boolean).join(" · ");
          setMsg("err", ICON_ERR + `<span>${pre}<b>사용기한이 지나 코드가 중지되었어요.</b> ${refundTxt(usedCnt)}`
            + (sub ? `<em class="msg-sub">${esc(sub)}</em>` : "") + `</span>`
            + (usedCnt > 0
                ? `<button class="msg-link" type="button" data-hist="${esc(res.code || f.v)}">내 당첨 결과 보기</button>`
                : ""));
          markRow(f.k);
          $$("#codeMsg [data-hist]").forEach(b => b.addEventListener("click", () => openHistoryFor(b.dataset.hist)));
          return false;
        }
        const map = {
          format: "형식이 올바르지 않아요. <b>POKO-XXXX-XXXX</b> 형태로 확인해 주세요.",
          not_found: "등록되지 않은 코드예요. 톡톡·문자로 받은 코드를 다시 확인해 주세요.",
          revoked: "사용이 중지된 코드예요. 스마트스토어 톡톡으로 문의해 주세요.",
          closed: "이 시리즈는 현재 운영이 종료되었어요. 스마트스토어 톡톡으로 문의해 주세요."
        };
        const why = map[res && res.reason] || "코드를 확인하지 못했어요. 다시 시도해 주세요.";
        return fail(f.k, many ? `<b>${nthCode(f.k)}</b> — ${why}` : why);
      }
      if (rows.length && res.series_id !== rows[0].series_id) {
        return fail(f.k, `<b>${nthCode(f.k)}</b>는 <b>${res.series_vol}탄 ${esc(res.series_short)}</b> 코드예요. 한 번에는 같은 시리즈 코드만 넣을 수 있어요.`);
      }
      const left = Number(res.left) || 0;
      if (left <= 0) {
        rememberUsedCodes([res.code || f.v]);
        /* 여러 개를 넣은 경우 — 이 코드만 빼고 다음 코드를 계속 확인한다 (v1.1.8) */
        if (many) { skippedUsed.push(res.code || f.v); continue; }
        /* 이미 다 쓴 코드 — 오류 문구만 띄우지 않고 그 코드로 뽑은 당첨 결과를 다시 보여 준다 */
        const shown = await openHistoryFor(res.code || f.v);
        if (shown) return false;
        /* 기록을 이 순간 못 불러왔을 때도 막지 않고 다시 확인할 길을 준다 */
        setMsg("info", ICON_INFO + `<span><b>이미 뽑기가 완료된 코드예요.</b> 당첨 결과를 확인하시겠어요?</span>`
          + `<button class="msg-link" type="button" data-hist="${esc(res.code || f.v)}">당첨 결과 확인</button>`);
        $$("#codeMsg [data-hist]").forEach(b => b.addEventListener("click", () => openHistoryFor(b.dataset.hist)));
        return false;
      }
      rows.push({
        code: res.code, series_id: res.series_id,
        series_vol: res.series_vol, series_short: res.series_short,
        tickets: Number(res.tickets) || 0, used: Number(res.used) || 0, left,
        expires_at: res.expires_at || null,
        /* 사용기한이 지난 코드라도 서버가 보호 시간을 주면 이어서 뽑을 수 있다 */
        protected: !!res.protected, grace_until: res.grace_until || null,
        series_remaining: Number(res.series_remaining) || 0,
        queue: res.queue || null,
        queue_reason: res.queue_reason || null
      });
    }

    /* 입력한 코드가 전부 이미 사용된 경우 — 예전처럼 그 코드의 당첨 결과를 보여 준다 (v1.1.8) */
    if (!rows.length && skippedUsed.length) {
      const shown = await openHistoryFor(skippedUsed[0]);
      if (shown) return false;
      setMsg("info", ICON_INFO + `<span><b>이미 뽑기가 완료된 코드예요.</b> 당첨 결과를 확인하시겠어요?</span>`
        + `<button class="msg-link" type="button" data-hist="${esc(skippedUsed[0])}">당첨 결과 확인</button>`);
      $$("#codeMsg [data-hist]").forEach(b => b.addEventListener("click", () => openHistoryFor(b.dataset.hist)));
      return false;
    }

    const first = rows[0];
    /* 일부만 이미 사용된 경우 — 입력칸에서 그 코드를 빼고 남은 코드로 정상 진행한다 (v1.1.8) */
    if (skippedUsed.length) setCodeRows(rows.map(r => r.code));
    /* 새 코드를 확인했으니 코드 사용 동의는 다시 받는다 (매번 직접 체크) */
    setAgree(false);
    /* 확인만 한 코드는 '사용 완료'로 적지 않는다 (v1.0.2 수정).
       예전에는 여기서 확인한 코드를 전부 kujicode.used 에 넣어서, 아직 뽑지 않은 코드가
       [전체 메시지 붙여넣기] 때 '이미 사용한 코드'로 걸러지는 버그가 있었다.
       이제는 실제로 뽑기를 끝내 남은 횟수가 0이 된 코드만 doDraw 에서 기록한다. */
    /* 라스트 10장 구간인데 대기열 자리를 못 얻은 경우 (다른 기기가 같은 코드로 이미 대기 중 등)
       — 티켓을 열어도 서버가 뽑기를 막으므로, 여기서 이유를 먼저 알려 준다 */
    const needQueue = Number(first.series_remaining) >= 1 && Number(first.series_remaining) <= 10;
    const qres = rows.map(c => c.queue).find(q => q && q.active) || null;
    if (needQueue && !qres) {
      const why = first.queue_reason;
      const html = why === "code_in_use"
        ? "이 교환코드는 <b>이미 다른 기기·탭에서 대기 중</b>이에요. 그 화면에서 이어서 진행해 주세요. 같은 코드로는 한 자리만 설 수 있어요."
        : "라스트 10장 구간이라 <b>대기열 참여</b>가 필요해요. 잠시 뒤 다시 시도해 주세요.";
      state.qWarn = why || "queue";
      return fail(filled[0].k, html);
    }
    state.queue = rows;
    state.redeemed = aggregateQueue(rows);
    /* 제외한 코드 수를 묶음에 실어 renderCodeMsg() 가 안내 문구를 계속 보여 주게 한다 */
    if (state.redeemed && skippedUsed.length) state.redeemed.skippedUsed = skippedUsed.length;
    state.pick = null;
    /* 새 뽑기 세션 — 이번에 뽑은 결과 모아보기 기록을 여기서 비운다 (v1.0.3) */
    state.sessionBatchDraws = [];
    state.qWarn = null;
    if (!qres) state.qSeen = false;
    state.qinfo = qres;
    if (qres) state.qDeadline = qres.turn ? Date.now() + (Number(qres.expires_in) || 120) * 1000 : 0;
    toggleRowClear();
    /* 「내 뽑기」로 열린 입력에서 아직 안 뽑은 코드를 넣은 경우 — 그대로 이어서 뽑게 안내 */
    if (codeMode === "lookup") toast("아직 뽑지 않은 코드예요 · 이어서 뽑을 수 있어요");
    if (first.series_id !== state.sid) {
      state.sid = first.series_id;
      toast(`${first.series_vol}탄 코드라 시리즈를 바꿨어요`);
    }
    if (seriesOf(first.series_id)) seriesOf(first.series_id).remaining = Number(first.series_remaining) || 0;

    if (seriesOf(first.series_id)) {
      // 코드가 확인되면 그 시리즈 상세 화면으로 들어가 교환 티켓을 연다
      await openSeries(first.series_id, { push: true });
    } else {
      renderAll();
      await Promise.all([ensureLineup(state.sid), loadMap(state.sid), loadRecent(state.sid)]);
      renderAll();
    }
    if (rows.some(r => r.protected)) toast("사용기한이 지난 코드지만 보호 시간 안이에요 · 남은 뽑기를 이어서 할 수 있어요");
    if (skippedUsed.length) toast(`이미 사용한 코드 ${skippedUsed.length}개는 빼고 ${rows.length}개 코드로 확인했어요`);
    else if (rows.length > 1) toast(`${rows.length}개 코드 · 총 ${state.redeemed.tickets}회 확인 완료`);
    if (qres) { toast("라스트 10장 구간이에요 · 대기열로 진행합니다"); refreshQueue(); }
    /* 코드 확인이 끝나면 입력 모달을 닫고 번호판으로 넘긴다 */
    if (!$("#codeModal").hidden) closeCodeModal();
    renderAll();
    setTimeout(() => scrollToEl($("#stage")), 100);
    return true;
  } catch (e) {
    setMsg("err", ICON_ERR + "<span>" + esc(errText(e)) + "</span>");
    return false;
  } finally {
    state.verifying = false;
    renderVerifyBtn();
  }
}

/* ---------------- data loads ---------------- */
async function loadSeries(opts) {
  const silent = !!(opts && opts.silent);
  try {
    const rows = await rpc("ck_series_list");
    /* v1.1.14 — v1.1.13의 가격 오름차순 정렬을 걷어내고 ck_series_list 가 주는 원순서
       (sort 1→4 = 1탄 11,900 → 2탄 10,900 → 3탄 12,900 → 4탄 8,500)로 되돌린다 */
    state.series = Array.isArray(rows)
      ? rows.map(r => ({ ...r, remaining: Number(r.remaining) || 0, total: Number(r.total) || 0 }))
      : [];
    if (!state.series.length) {
      if (!silent) $("#seriesList").innerHTML = `<div class="empty">현재 열린 시리즈가 없습니다.</div>`;
      return;
    }
    if (!state.sid || !seriesOf(state.sid)) state.sid = state.series[0].id;
    /* 주기 갱신에서는 여기서 다시 그리지 않는다 — renderLive()가 수치만 바꿔 넣는다 */
    if (!silent) renderSeries();
  } catch (e) {
    if (!silent) $("#seriesList").innerHTML = `<div class="empty">${esc(errText(e))}</div>`;
  }
}

async function ensureLineup(sid) {
  if (!sid) return;
  try {
    const rows = await rpc("ck_public_lineup", { p_series: sid });
    state.lineup[sid] = Array.isArray(rows) ? rows : [];
  } catch (e) {
    state.lineup[sid] = state.lineup[sid] || [];
  }
}

async function loadMap(sid) {
  if (!sid) return;
  try {
    const m = await rpc("ck_ticket_map", { p_series: sid });
    state.maps[sid] = {
      total: Number(m && m.total) || 0,
      taken: new Set(Array.isArray(m && m.taken) ? m.taken.map(Number) : []),
      today: Number(m && m.today) || 0
    };
  } catch (e) {
    state.maps[sid] = state.maps[sid] || { total: 0, taken: new Set(), today: 0 };
  }
}

/* 번호판만 가볍게 다시 읽어 바뀐 번호(뜯김)만 화면에 반영 */
async function refreshBoard() {
  const sid = state.sid;
  if (!sid) return;
  try {
    const m = await rpc("ck_ticket_map", { p_series: sid });
    const total = Number(m && m.total) || 0;
    const taken = new Set(Array.isArray(m && m.taken) ? m.taken.map(Number) : []);
    const prev = state.maps[sid];
    const changed = !prev || prev.total !== total || taken.size !== prev.taken.size
      || Array.from(taken).some(n => !prev.taken.has(n));
    state.maps[sid] = { total, taken, today: Number(m && m.today) || 0 };
    if (!changed) return;
    if (state.pick && taken.has(state.pick)) {
      state.pick = null;
      toast("방금 다른 분이 뜯은 번호예요. 다른 번호를 골라 주세요");
    }
    renderGrid();
    renderStage();
    renderCodeMeta();
    Promise.all([loadRecent(sid), loadSeries({ silent: true })]).then(() => { renderLive(); renderTicker(); }).catch(() => {});
  } catch (e) { /* 조용히 넘어가고 다음 주기에 다시 시도 */ }
}

async function loadRecent(sid) {
  if (!sid) return;
  try {
    const rows = await rpc("ck_recent_draws", { p_series: sid, p_limit: 8 });
    state.recent[sid] = Array.isArray(rows) ? rows : [];
  } catch (e) {
    state.recent[sid] = state.recent[sid] || [];
  }
}

function renderAll() {
  renderSeries();
  renderPrizes();
  renderGrid();
  renderStage();
  renderCodeMeta();
  renderCodeMsg();
  renderVerifyBtn();
  renderFairBadge();
  renderFeed();
  updateDetailBar();
}

/* ---------------- 조작 불가 · 잠긴 배정표 (v1.1.12) ------------------
   판이 시작되기 전에 서버가 총 장수만큼의 배정표를 무작위로 만들어 SHA-256 해시로 잠그고(ck_allocs),
   공개 조회 RPC(ck_allocation / ck_alloc_list)로 해시만 먼저 내려준다. 추첨(ck_draw)은 그 잠긴
   순서를 그대로 따르므로, 손님은 판이 끝난 뒤 원본으로 해시를 다시 계산해 확인할 수 있다. */
async function loadAlloc(sid) {
  if (!sid) return;
  try {
    const a = await rpc("ck_allocation", { p_series: sid });
    state.allocs[sid] = (a && a.ok) ? a : null;
  } catch (e) {
    state.allocs[sid] = state.allocs[sid] || null;
  }
}
async function loadAllocList() {
  try {
    const rows = await rpc("ck_alloc_list");
    state.allocList = Array.isArray(rows) ? rows : [];
  } catch (e) {
    state.allocList = state.allocList || [];
  }
  return state.allocList;
}

/* ---------------- 주기적 갱신: 이미 그린 DOM의 수치만 부분 업데이트 ----------------
   renderAll()은 시리즈 카드·라인업 카드의 innerHTML을 다시 만들어 상품 이미지를 매번
   새로 요청한다. 주기 갱신으로 데이터만 바뀔 때는 그 구조는 그대로 두고 잔여 수량·
   게이지 폭·당첨 확률·재고 상태 같은 수치만 갱신한다(이미지 재요청·깜빡임 없음).
   화면 구조가 아직 맞지 않으면(첫 렌더·시리즈 이동 직후) 전체 렌더로 넘긴다. */
function updateSeriesLive() {
  const wrap = $("#seriesList");
  if (!wrap) return false;
  const cards = $$(".scard", wrap);
  if (!state.series.length || cards.length !== state.series.length) return false;
  for (let i = 0; i < cards.length; i++) {
    if (cards[i].dataset.sid !== String(state.series[i].id)) return false;
  }
  state.series.forEach((s, i) => applySeriesCard(cards[i], s));
  return true;
}

function updatePrizesLive() {
  const s = seriesOf(state.sid);
  if (s) {
    const dl = $("#dLeft");
    if (dl) dl.textContent = fmt(Number(s.remaining) || 0);
  }
  const rows = state.lineup[state.sid] || [];
  const grid = $("#prizeGrid");
  if (!grid) return false;
  const els = $$(".pline", grid);
  if (!els.length) return true;            // 라인업이 아직 안 그려졌으면 건드리지 않는다
  if (rows.length !== els.length) return false;
  for (let i = 0; i < els.length; i++) {
    if (els[i].dataset.i !== String(i)) return false;
  }
  const totalRemain = rows.filter(r => r.grade !== "last").reduce((a, r) => a + (Number(r.remaining) || 0), 0);
  rows.forEach((g, i) => applyPrizeRow(els[i], g, totalRemain));
  return true;
}

function updateGridLive() {
  const grid = $("#numgrid");
  const m = state.maps[state.sid];
  if (!grid) return false;
  if (!m || !m.total) return true;         // 번호판이 열려 있지 않으면 그대로 둔다
  const btns = $$(".n", grid);
  if (btns.length !== m.total) return false;
  btns.forEach(b => {
    const n = Number(b.dataset.n);
    const taken = m.taken.has(n);
    if (b.classList.contains("taken") === taken) return;
    b.classList.toggle("taken", taken);
    if (taken) {
      b.setAttribute("tabindex", "-1");
      b.setAttribute("aria-disabled", "true");
      b.setAttribute("aria-label", `${n}번 티켓 뜯김`);
    } else {
      b.removeAttribute("tabindex");
      b.removeAttribute("aria-disabled");
      b.setAttribute("aria-label", `${n}번 티켓`);
    }
  });
  return true;
}

function renderLive() {
  /* 다른 분이 먼저 뜯은 번호를 고르고 있었으면 선택을 비운다 (전체 렌더였던 예전과 같은 동작) */
  const m = state.maps[state.sid];
  if (state.pick && m && m.taken.has(state.pick)) {
    state.pick = null;
    toast("방금 다른 분이 뜯은 번호예요. 다른 번호를 골라 주세요");
  }
  let ok = updateSeriesLive();
  if (state.view === "detail") ok = updatePrizesLive() && ok;
  if (state.view === "detail") ok = updateGridLive() && ok;
  if (!ok) { renderAll(); return; }
  renderStage();
  renderCodeMeta();
  renderCodeMsg();
  renderVerifyBtn();
  renderFairBadge();
  renderFeed();
  updateDetailBar();
}

/* ---------------- view navigation (홈 ↔ 시리즈 상세) ---------------- */
function navUrl(sid) {
  const u = new URL(location.href);
  u.searchParams.delete("code");
  if (/^#code=/i.test(u.hash)) u.hash = "";
  if (sid) u.searchParams.set("series", sid);
  else u.searchParams.delete("series");
  return u.pathname + (u.search || "") + (u.hash || "");
}
/* 상세 화면 히스토리 상태 — canBack 은 '이 엔트리 뒤에 이 사이트의 홈 기준점이 있다'는 표시.
   이 표시가 없으면 history.back() 이 사이트 밖으로 나가므로 절대 쓰지 않는다. */
function detailState(sid, canBack) {
  return canBack ? { view: "detail", sid, canBack: true } : { view: "detail", sid };
}
function canGoBackInSite() {
  return !!(history.state && history.state.view === "detail" && history.state.canBack === true);
}
/* 교환코드·티켓 스테이지는 시리즈 상세 화면 전용 */
function placeStage() {
  const st = $("#stage");
  const host = $("#stageHostDetail");
  if (st && host && st.parentElement !== host) host.appendChild(st);
}

/* ---------------- 교환코드 입력 모달 ----------------
   mode: "use" = 새 코드로 뽑기(기본) / "lookup" = 「내 뽑기」에서 결과 확인 */
function applyCodeMode() {
  const look = codeMode === "lookup";
  const sheet = $("#codeModal .sheet");
  if (sheet) sheet.classList.toggle("lookup", look);
  const t = $("#codeTitle");
  if (t) t.textContent = look ? "내 뽑기 결과 확인" : "교환코드 입력";
  const sub = $("#codeSub");
  if (sub) sub.textContent = look
    ? "사용한 코드를 넣으면 당첨된 결과를 다시 보여 드려요"
    : "톡톡·문자로 받은 코드를 넣으면 티켓 번호가 열립니다";
  /* 안내 문구 통일(4차): 위쪽 게이트 줄을 없애고 버튼 아래 .code-safe 한 곳에 모았다.
     결과 다시보기(lookup) 모드에서는 "번호를 고르면 동의" 안내 대신 코드 보관 안내를 보여 준다. */
  const safeTx = $("#codeSafeTx");
  if (safeTx) safeTx.textContent = look
    ? "사용한 코드를 다시 넣으면 언제든 결과를 볼 수 있으니 코드를 꼭 보관해 주세요."
    : "코드 확인만으로는 상품이 확정되지 않아요. 뽑기 직전에 동의를 한 번 받아요.";
  const add = $("#btnAddCode");
  if (add) add.hidden = look;
  /* '코드가 없으신가요?' 구매 링크는 코드를 받아 결과를 찾는 모드(lookup)에서는 숨긴다 */
  const sl = $("#codeStoreLink");
  if (sl) sl.hidden = look;
  renderVerifyBtn();
}
/* 코드 입력 모달 하단의 스마트스토어 링크 — 보고 있는 시리즈(없으면 4탄 입문 상품)로 보낸다 */
function codeStoreUrl() {
  const cur = state.view === "detail" ? seriesOf(state.sid) : null;
  return (cur && seriesStoreUrl(cur)) || STORE_URLS[4];
}
function syncCodeStoreLinks() {
  const url = codeStoreUrl();
  ["#codeStoreLink", "#metaStore"].forEach(sel => {
    const a = $(sel);
    if (a) a.setAttribute("href", url);
  });
}
function openCodeModal(opts, skipNotice) {
  /* 아직 필독 안내를 안 본 기기면 안내를 먼저 한 번 띄우고, 닫으면 이어서 코드 입력창을 연다.
     (#code= 딥링크 확인 결과처럼 skipNotice=true인 경로는 안내 없이 바로 연다) */
  if (!skipNotice && !noticeSeen()) { queueCodeAfterNotice(opts); return; }
  /* 이전 시도에서 남은 빨간 오류 문구를 즉시 지운다(검수 4-1)
     단, 방금 verifyCode()가 띄운 문구를 그대로 보여 줘야 하는 경로(#code= 딥링크 실패)는 지우지 않는다 */
  if (!(opts && opts.keepMsg)) clearCodeErr();
  codeMode = opts && opts.mode === "lookup" ? "lookup" : "use";
  /* 사용을 모두 마친 코드는 칸을 비우고 새 코드를 받는다 */
  if (state.redeemed && (Number(state.redeemed.left) || 0) <= 0) {
    resetRedeem();
    resetCodeInputs();
  }
  applyCodeMode();
  syncCodeStoreLinks();
  renderCodeMeta();
  renderVerifyBtn();
  openModal($("#codeModal"));
  setTimeout(() => { try { $("#codeInput").focus({ preventScroll: true }); } catch (e) {} }, 200);
}
function closeCodeModal() {
  closeModal($("#codeModal"));
}

/* ---------------- 시리즈별 스마트스토어 상품 URL ----------------
   네이버 스마트스토어 `스튜디오 초연`(smartstore.naver.com/mongsine)에 등록된 1~4탄 상품.
   `스마트스토어 구매` 버튼은 지금 보고 있는 탄의 상품으로만 나간다.
   (DB 시리즈 행에 smartstoreUrl 이 있으면 그 값을 먼저 쓴다) */
const STORE_URLS = {
  1: "https://smartstore.naver.com/mongsine/products/13949496477",  /* 1탄 일본한정 모구모구 교토 */
  2: "https://smartstore.naver.com/mongsine/products/13951581168",  /* 2탄 아프지마! 치이카와 클리닉 */
  3: "https://smartstore.naver.com/mongsine/products/13951565605",  /* 3탄 세븐일레븐 에니마이 */
  4: "https://smartstore.naver.com/mongsine/products/13950363070"   /* 4탄 우사기천국 레어 마스코트 */
};
const DRAFT_KEY = "kujicode.draft.codes.v1";
/* 외부(스마트스토어)로 나가기 전에 입력 중인 코드를 이 탭에 잠시 저장해 둔다 —
   돌아와서 새로고침돼도 다시 입력할 필요가 없다. */
function saveDraftCodes() {
  try {
    const vals = codeInputs().map(i => normalize(i.value)).filter(v => CODE_RE.test(v));
    if (vals.length) sessionStorage.setItem(DRAFT_KEY, JSON.stringify(vals));
  } catch (e) {}
}
function restoreDraftCodes() {
  try {
    const raw = sessionStorage.getItem(DRAFT_KEY);
    if (!raw) return false;
    sessionStorage.removeItem(DRAFT_KEY);
    const list = (JSON.parse(raw) || []).map(normalize).filter(v => CODE_RE.test(v));
    if (!list.length) return false;
    setCodeRows(list);
    toggleRowClear();
    return true;
  } catch (e) { return false; }
}
function seriesStoreUrl(s) {
  if (!s) return null;
  return s.smartstoreUrl || s.smartstore_url || STORE_URLS[s.vol] || null;
}
/* 히어로 버튼은 시리즈 선택(#seriesSection)으로 부드럽게 스크롤한다 — 스마트스토어 링크·구매 클릭 추적 없음 */
function onHeroScroll() {
  const target = $("#seriesSection");
  if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
}
/* 오픈 이벤트 상세 모달 — 히어로 배너(#eventBanner)를 누르면 열린다 */
function openEventModal() {
  const el = $("#eventModal");
  if (!el) return;
  openModal(el);
  const sheet = el.querySelector(".event-sheet");
  if (sheet) sheet.scrollTop = 0;
}
function closeEventModal() {
  const el = $("#eventModal");
  if (el) closeModal(el);
}
function onStoreBuy() {
  const url = seriesStoreUrl(seriesOf(state.sid));
  if (url) {
    track("buy_click", state.sid || null);   /* 스마트스토어로 나가기 전에 어느 탄을 눌렀는지 1건 */
    saveDraftCodes();
    window.open(url, "_blank", "noopener");
    return;
  }
  toast("스마트스토어 오픈 준비 중입니다. 구매 후 받은 교환코드로 바로 뽑아보세요!");
}

/* ---------------- 상세 하단 고정 바 (구매 · 코드 입력) ---------------- */
function updateDetailBar() {
  const bar = $("#dbar");
  if (!bar) return;
  const modalOpen = !!document.querySelector(".modal:not([hidden])");
  const foot = document.querySelector("#scDetail .foot");
  const footVisible = !!foot && foot.getBoundingClientRect().top < (window.innerHeight || 0) - 8;
  /* 코드를 확인해 번호판이 열리면 기존 `선택한 번호 뽑기` 바에 자리를 넘긴다 */
  const stageOpen = state.redeemed && !$("#stage").hidden;
  const show = !!(state.view === "detail" && !$("#scDetail").hidden && !modalOpen && !footVisible && !stageOpen);
  bar.hidden = !show;
  /* v1.1.4 · 스마트스토어 상품 URL이 아직 null이어도 `스마트스토어 구매` 버튼은
     숨기지 않고 `코드 입력하고 뽑기`와 나란히 둔다(조미연 님 "버튼도 만들어여지").
     v1.1.7 부터 1~4탄 STORE_URLS 가 모두 채워졌으므로 각 탄의 상품 페이지로 바로 나간다.
     (URL 이 비어 있는 탄은 onStoreBuy 가 준비 중 안내 토스트를 띄운다) */
  const sb = $("#btnStore");
  if (sb && sb.hidden) sb.hidden = false;
  bar.classList.remove("solo");
  /* 구매동선 1차 개편: 기본은 스마트스토어가 주 버튼. #code= 코드 링크로 들어온 경우만 반대.
     반대(보조)일 때는 짧은 라벨로 바꿔 두 버튼이 한 줄에 꽉 들어가게 한다. */
  bar.classList.toggle("from-code", !!state.fromCode);
  const stx = sb && sb.querySelector("span");
  if (stx) stx.textContent = state.fromCode ? "스마트스토어 구매" : "스마트스토어에서 구매하기";
}

async function openSeries(sid, opts) {
  const o = opts || {};
  if (!seriesOf(sid) || state.busy) return;
  const prevSid = state.sid;
  state.sid = sid;
  state.pick = null;
  /* 시리즈를 옮기면 이전 탄에서 확인하지 않은 입력값·추가 칸은 남기지 않는다
     (방금 코드를 확인해 그 코드의 탄으로 넘어온 경우에는 입력값을 그대로 둔다) */
  const switched = !!prevSid && prevSid !== sid;
  if (state.redeemed && state.redeemed.series_id !== sid) {
    state.redeemed = null;
    state.queue = [];
    state.qinfo = null;
    state.qSeen = false;
    state.qDeadline = 0;
    resetCodeInputs();
    toast("시리즈를 바꿔 코드를 다시 확인해 주세요");
  } else if (switched) {
    resetCodeInputs();
  }
  state.view = "detail";
  placeStage();
  showScreen("detail");
  renderAll();
  renderTicker();
  if (o.push !== false) {
    /* 히스토리에는 항상 '이 사이트의 홈' 기준점을 깔고 그 위에 상세를 쌓는다.
       ?code=·?series= 딥링크로 홈을 거치지 않고 상세가 열린 경우에도 기준점이 없으면
       먼저 깔아 두어, `‹ 전체 시리즈`·브라우저 뒤로가기가 사이트 밖(about:blank)으로 나가지 않게 한다. */
    const cur = history.state || {};
    if (cur.view === "detail" && cur.canBack === true) {
      /* 이미 홈 기준점 위에 쌓인 상세 — 시리즈만 바꾸고 뒤로가기 대상(홈)은 그대로 둔다 */
      history.replaceState(detailState(sid, true), "", navUrl(sid));
    } else {
      if (cur.view !== "home") history.replaceState({ view: "home" }, "", navUrl(null));
      history.pushState(detailState(sid, true), "", navUrl(sid));
    }
  }
  await Promise.all([ensureLineup(sid), state.maps[sid] ? null : loadMap(sid), loadRecent(sid), loadAlloc(sid)]);
  renderAll();
}

function goHome(opts) {
  const o = opts || {};
  state.view = "home";
  showScreen("home");
  renderAll();
  renderTicker();
  const cur = history.state || {};
  if (o.push) history.pushState({ view: "home" }, "", navUrl(null));
  /* 상세 엔트리에 그대로 앉은 채 홈을 보이면 히스토리와 화면이 어긋난다 — 홈 기준점으로 덮어쓴다 */
  else if (cur.view === "detail") history.replaceState({ view: "home" }, "", navUrl(null));
  const target = $("#seriesSection");
  if (target) {
    const top = target.getBoundingClientRect().top + window.scrollY - 62;
    window.scrollTo(0, Math.max(0, top));
  }
}

/* ---------------- 라스트 10장 2분 대기열 ----------------
   잔여 티켓이 1~10장일 때만 켜집니다. 11장 이상이면 예전과 똑같이 바로 뽑습니다.
   · 코드 확인(ck_redeem) 성공 → 이 탭의 세션이 자동으로 줄을 섭니다.
   · 1순위만 번호판이 열리고 2분 카운트다운, 2순위부터는 대기 카드. */
function sessionId() {
  const KEY = "kujicode.session.v1";
  try {
    let v = sessionStorage.getItem(KEY);
    if (!v) {
      v = (window.crypto && crypto.randomUUID) ? crypto.randomUUID()
        : "s" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
      sessionStorage.setItem(KEY, v);
    }
    return v;
  } catch (e) { return "s" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10); }
}

function setQueue(q) {
  const prev = state.qinfo;
  state.qinfo = (q && q.active) ? q : null;
  const cur = state.qinfo;
  if (cur && cur.joined) state.qSeen = true;
  if (cur && cur.turn) state.qDeadline = Date.now() + (Number(cur.expires_in) || 120) * 1000;
  else state.qDeadline = 0;
  /* 만료 2분 보호 상태를 서버 대기열과 맞춘다 — 내 차례가 끝나면 보호도 끝난 것으로 본다 */
  if (state.queue && state.queue.some(c => c && c.protected)) {
    const until = (cur && cur.turn && cur.deadline) ? cur.deadline : null;
    state.queue.forEach(c => {
      if (!c || !c.protected) return;
      if (until) c.grace_until = until;
      else { c.protected = false; c.grace_until = null; }
    });
    if (state.redeemed) {
      const kept = state.queue.filter(c => c && c.protected && c.grace_until
        && new Date(c.grace_until).getTime() > Date.now());
      state.redeemed.protected = kept.length > 0;
      state.redeemed.grace_until = kept.length ? kept[0].grace_until : null;
    }
  }
  if (cur && cur.turn && !(prev && prev.turn)) {
    state.qExpiring = false;
    if (prev) toast("내 차례예요! 2분 안에 티켓을 골라 주세요");
  }
  renderStage();
}

function renderQueueCard() {
  const el = $("#queueCard");
  if (!el) return;
  const q = state.qinfo;
  const r = state.redeemed;
  const show = !!(q && q.active && r && (Number(r.left) || 0) > 0 && stageMode() === "queued");
  el.hidden = !show;
  if (!show) return;
  const rem = Math.max(0, Number(q.remaining) || 0);
  const joined = !!q.joined;
  const ahead = Math.max(0, Number(q.ahead) || 0);
  const wait = Math.max(Number(q.waiting) || 1, 1);
  $("#qcTitle").textContent = `라스트상 경쟁 구간(남은 ${rem}장) 대기열`;
  $("#qcRem").textContent = String(rem);
  $("#qcSub").innerHTML = joined
    ? `내 앞 대기 <b>${ahead}</b>명 · 남은 차례 자동 안내`
    : (state.qWarn === "code_in_use"
        ? `이 교환코드는 <b>다른 기기</b>에서 대기 중`
        : (state.qSeen
            ? `순서가 끝났어요 · 다시 줄을 서면 맨 뒤에서 시작`
            : `아직 줄을 서지 않았어요 · 번호판을 열려면 대기열 참여`));
  $("#qcFill").parentElement.hidden = !joined;
  $("#qcFill").style.width = joined ? Math.max(4, Math.round((1 - ahead / wait) * 100)) + "%" : "0%";
  const expired = !joined && state.qSeen;
  const btn = $("#btnQJoin");
  btn.hidden = joined;
  btn.textContent = expired ? "다시 줄 서기" : "대기열 참여";
  $("#qcNote").textContent = joined
    ? "차례가 되면 번호판이 자동으로 열립니다. 2분 안에 티켓을 골라 주세요."
    : state.qWarn === "code_in_use"
      ? "이미 이 코드로 줄을 선 화면이 있어요. 그 화면에서 이어서 진행해 주세요. 같은 코드로는 한 자리만 설 수 있어요."
      : expired
        ? "2분이 지나 순서가 넘어갔어요. 교환코드는 그대로 남아 있으니 다시 줄을 서면 맨 뒤에서 시작합니다."
        : "라스트 10장 구간이라 대기열로 진행해요. 줄을 서면 순서대로 번호판이 열립니다.";
  $("#qcWait").hidden = !joined;
}

/* 사용기한 남은 시간 — 1초마다 숫자만 바꾸고, 기한이 넘어으면 단계를 만료로 바꾼다 */
function tickExpiry() {
  const el = $("#tkExp");
  const r = state.redeemed;
  if (!el || el.hidden || !r) return;
  if ((Number(r.left) || 0) <= 0) return;          // 다 쓴 코드는 '사용 완료' 표시 그대로 둔다
  if (!r.expires_at) return;
  const left = remainText(r.expires_at);
  const em = $("#tkExpLeft");
  if (em && em.textContent !== left) em.textContent = left;
  const over = isExpired(r);
  if (over !== el.classList.contains("over")) {
    renderStage();            // 기한이 넘어가면 번호판·버튼을 만료 상태로
    return;
  }
  el.classList.toggle("soon", !over && new Date(r.expires_at).getTime() - Date.now() <= 6 * 3600 * 1000);
}

/* 1순위 2분 카운트다운 */
function tickTurn() {
  const bar = $("#turnBar");
  if (!bar || bar.hidden || !state.qDeadline) return;
  const left = Math.max(0, state.qDeadline - Date.now());
  const sec = Math.ceil(left / 1000);
  $("#turnLeft").textContent = pad2(Math.floor(sec / 60)) + ":" + pad2(sec % 60);
  const fill = $("#turnBarFill");
  if (fill) fill.style.width = Math.max(0, Math.min(100, (left / 120000) * 100)) + "%";
  bar.classList.toggle("urgent", sec <= 20);
  if (left <= 0 && !state.busy && !state.qExpiring) {
    state.qExpiring = true;
    refreshQueue();
  }
}

async function refreshQueue() {
  const sid = state.sid;
  if (!sid || !state.redeemed || state.busy) return;
  try {
    const q = await rpc("ck_queue_status", { p_series: sid, p_session: state.session });
    const before = state.qinfo;
    setQueue(q);
    if (before && before.turn && !(q && q.turn) && q && q.active) {
      toast("2분이 지나 순서가 넘어갔어요 · 코드는 그대로예요");
    }
    if (!q || !q.active) {
      // 대기열이 꺼졌다(0장·11장 이상): 번호판을 서버 상태로 다시 맞춘다
      await loadMap(sid);
      renderAll();
    }
  } catch (e) { /* 다음 주기에 다시 */ }
}

async function joinQueue() {
  const sid = state.sid;
  if (!sid || state.busy) return;
  const first = (state.queue || []).find(c => (Number(c.left) || 0) > 0) || (state.queue || [])[0];
  try {
    const r = await rpc("ck_queue_join", { p_series: sid, p_session: state.session, p_code: first ? first.code : null });
    if (r && r.ok) { state.qWarn = null; state.qSeen = true; setQueue(r.queue); toast("대기열에 등록했어요"); }
    else if (r && r.reason === "closed") toast("이 시리즈는 현재 운영이 종료되었어요");
    else if (r && r.reason === "no_code") toast("교환코드를 먼저 확인해 주세요");
    else if (r && r.reason === "code_in_use") {
      state.qWarn = "code_in_use";
      renderStage();
      toast("이 교환코드는 이미 다른 기기에서 대기 중이에요");
    }
  } catch (e) { toast(errText(e)); }
}

async function leaveQueue() {
  const sid = state.sid;
  if (!sid || !state.redeemed) return;
  try {
    const r = await rpc("ck_queue_leave", { p_series: sid, p_session: state.session });
    if (r && r.ok) state.qinfo = null;
    state.qDeadline = 0;
  } catch (e) { /* 만료로도 정리된다 */ }
}

/* ---------------- draw ---------------- */
function spawnFx() {
  const fx = $("#fx");
  fx.innerHTML = "";
  const colors = ["#6d28d9", "#a97c22", "#2f9e7f", "#0e1524", "#c97a9e", "#c4b5fd"];
  for (let i = 0; i < 16; i++) {
    const el = document.createElement("i");
    el.style.left = 6 + Math.random() * 88 + "%";
    el.style.background = colors[i % colors.length];
    el.style.animationDelay = (Math.random() * .35).toFixed(2) + "s";
    el.style.setProperty("--dx", (Math.random() * 140 - 70).toFixed(0) + "px");
    el.style.setProperty("--rot", (Math.random() * 620 + 200).toFixed(0) + "deg");
    fx.appendChild(el);
  }
}

/* ---------------- 티켓 뜯기 연출 (0.9초 · SKIP) --------------
   [동의하고 뜯기]로 ck_draw 응답을 받은 직후, 종이 티켓이 오른쪽에서 왼쪽으로 뜯기며
   아래 상품이 드러나는 연출을 보여 준 뒤 결과 모달을 연다.
   SKIP 버튼·Esc·Enter 로 즉시 넘어갈 수 있다. */
function peelPoly(p, jit) {
  const x = Math.max(0, Math.min(1, 1 - p)) * 100;
  const n = (jit && jit.length) ? jit.length - 1 : 9;
  const pts = ["0% 0%"];
  for (let i = 0; i <= n; i++) {
    const e = (i === 0 || i === n) ? 0 : (jit ? jit[i] : 0);
    pts.push((x + e).toFixed(2) + "% " + (i / n * 100).toFixed(2) + "%");
  }
  pts.push("0% 100%");
  return "polygon(" + pts.join(",") + ")";
}

function playReveal(res) {
  return new Promise(resolve => {
    const ov = $("#revealOv");
    const cover = $("#rvCover");
    const skip = $("#rvSkip");
    if (!ov || !cover || !skip) { resolve(); return; }

    const hi = res.grade === "last" || res.grade === "A" || res.grade === "B" || isSpGrade(res.grade);
    ov.hidden = false;
    ov.classList.remove("out");
    ov.classList.toggle("hi", hi);
    ov.classList.toggle("last", res.grade === "last");
    ov.style.setProperty("--p", "0");
    $("#rvK").textContent = `POKOCODE · ${res.series_vol}탄`;
    $("#rvT").textContent = res.grade === "last" ? "마지막 티켓을 뜯는 중…" : "티켓을 뜯는 중…";
    $("#rvNo").textContent = res.ticket_no ? `No. ${res.ticket_no}` : "No. —";
    $("#rvSub").textContent = hi ? "좋은 기운이 느껴져요 · 결과가 곧 열립니다" : "번호판이 열리는 순간, 결과가 확정됩니다";
    const img = $("#rvImg");
    img.onerror = () => { img.onerror = null; img.src = res.img; };
    img.src = thumbSrc(res.img);
    img.alt = res.name || "";
    try { if (navigator.vibrate) navigator.vibrate(res.grade === "last" ? [12, 24, 18] : 10); } catch (e) {}

    const jit = Array.from({ length: 22 }, () => (Math.random() * 2 - 1) * 0.95);
    const dur = 900;
    const t0 = performance.now();
    let raf = 0, done = false;

    const cleanup = () => {
      document.removeEventListener("keydown", onKey, true);
      skip.removeEventListener("click", finish);
    };
    const finish = () => {
      if (done) return;
      done = true;
      cancelAnimationFrame(raf);
      cleanup();
      ov.classList.add("out");
      setTimeout(() => {
        ov.hidden = true;
        ov.classList.remove("out", "hi", "last");
        cover.style.clipPath = "";
        cover.style.removeProperty("--x");
        ov.style.removeProperty("--p");
        resolve();
      }, 150);
    };
    const onKey = e => {
      if (e.key === "Escape" || e.key === "Enter" || e.key === " ") { e.preventDefault(); finish(); }
    };
    const tick = now => {
      const p = Math.min(1, (now - t0) / dur);
      const e = p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
      cover.style.clipPath = peelPoly(e, jit);
      cover.style.setProperty("--x", ((1 - e) * 100).toFixed(2) + "%");
      ov.style.setProperty("--p", e.toFixed(3));
      if (p >= 1) { finish(); return; }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    skip.addEventListener("click", finish);
    document.addEventListener("keydown", onKey, true);
  });
}

/* ---------------- 짧은 효과음 (Web Audio · 실패하면 무음) ----------------
   티켓을 뜯을 때와 결과가 열릴 때만 울린다. 오디오를 못 쓰는 환경에서는
   조용히 넘어가고 화면 동작은 그대로다. */
let audioCtx = null;
function sfx(kind) {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    if (!audioCtx) audioCtx = new AC();
    if (audioCtx.state === "suspended") audioCtx.resume();
    const t0 = audioCtx.currentTime;
    const beep = (freq, start, dur, gain, type) => {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = type || "sine";
      o.frequency.setValueAtTime(freq, t0 + start);
      g.gain.setValueAtTime(0.0001, t0 + start);
      g.gain.linearRampToValueAtTime(gain, t0 + start + 0.012);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + start + dur);
      o.connect(g); g.connect(audioCtx.destination);
      o.start(t0 + start); o.stop(t0 + start + dur + 0.03);
    };
    if (kind === "tear") {                 // 종이 뜯는 짧은 소리
      beep(440, 0, 0.09, 0.05, "triangle");
      beep(320, 0.06, 0.11, 0.04, "triangle");
    } else if (kind === "hi") {            // 상위 등급 — 두 음 상승
      beep(680, 0, 0.15, 0.06);
      beep(900, 0.11, 0.20, 0.05);
    } else {                                // 일반 결과
      beep(560, 0, 0.13, 0.05);
      beep(720, 0.09, 0.15, 0.04);
    }
  } catch (e) { /* 무음 처리 */ }
}

/* 이 등급 잔여 — 결과 모달의 한 줄 (라인업이 갱신되면 같이 다시 계산) */
function resStockText(res) {
  if (!res) return "";
  const rows = state.lineup[res.series_id] || [];
  if (res.grade === "last") return "LAST상은 시리즈당 1점 · 이번 시리즈의 마지막 티켓 보너스예요";
  const g = rows.find(r => r.grade === res.grade);
  if (!g) return "";
  const rem = Number(g.remaining) || 0;
  return rem > 0
    ? `${esc(gradeLabel(res.grade))} 잔여 <b>${fmt(rem)}장</b>`
    : `${esc(gradeLabel(res.grade))} 잔여 <b>0장</b> · 이 등급은 모두 나갔어요`;
}
function refreshResStock() {
  const el = $("#resStock");
  if (!el) return;
  const txt = resStockText(state.lastResult);
  el.hidden = !txt;
  el.innerHTML = txt;
}

function showResult(res) {
  const isLast = res.grade === "last";
  const hist = !!res.fromHistory;          // '내 당첨 결과 다시 보기'에서 연 결과
  const agg = hist ? null : state.redeemed;
  const totalLeft = hist ? 0 : (agg ? Number(agg.left) || 0 : Number(res.left) || 0);
  const codeIdx = agg && agg.multi > 1 ? agg.codes.indexOf(res.code) + 1 : 0;
  const gradeEl = $("#resGrade");
  gradeEl.classList.toggle("last", isLast);
  gradeEl.classList.toggle("sp", isSpGrade(res.grade));
  gradeEl.style.setProperty("--gc", GRADE_COLOR[res.grade] || "#6d28d9");
  gradeEl.innerHTML = isLast ? `LAST<span>상</span>`
    : isSpGrade(res.grade) ? `${esc(res.grade)}<span>등급</span>`
    : `${esc(res.grade)}<span>상</span>`;
  $("#resSeries").textContent = res.series_vol + "탄";
  const img = $("#resImg");
  img.onerror = () => { img.onerror = null; img.src = res.img; };
  img.src = thumbSrc(res.img);
  img.alt = res.name;
  $("#resName").textContent = res.name;
  $("#resMeta").textContent = `${res.series_vol}탄 ${res.series_short}`;
  /* v1.1.9 — 길게 이어져 어색하게 접히던 메타 줄을 두 줄로 정돈한다(티켓·회차 / 코드).
     '남은 N회'는 바로 위 '남은 횟수' 줄과 같은 말이라 뺐다. */
  const ticketTx = `티켓 번호 ${res.ticket_no ? res.ticket_no + "번" : "—"}`
    + (codeIdx ? ` · ${codeIdx}번째 코드` : "");
  $("#resNo").innerHTML = `<span class="rno-l">${esc(ticketTx)}</span>`
    + (res.code ? `<span class="rno-c">CODE <b>${esc(res.code)}</b></span>` : "");

  const bonus = $("#resBonus");
  if (res.bonus) {
    bonus.hidden = false;
    bonus.innerHTML = `<b>LAST상 추가 당첨</b> <span>${esc(res.bonus.name)}</span>`;
  } else {
    bonus.hidden = true;
  }

  const left = totalLeft;
  const leftEl = $("#resLeft");
  leftEl.classList.toggle("done", left === 0);
  leftEl.innerHTML = hist ? `내 당첨 결과 다시 보기`
    : (left > 0 ? `남은 횟수 <b>${left}회</b>` : `코드 사용 완료`);

  const again = $("#btnAgain");
  const other = $("#btnSeries");
  const stock = Number(res.series_remaining) || 0;
  if (hist) {
    again.hidden = true;
    if (other) other.hidden = true;
  } else if (left > 0 && stock > 0) {
    again.hidden = false;
    again.textContent = `한 번 더 뽑기 · ${left}회`;
    if (other) other.hidden = true;
  } else {
    again.hidden = true;
    if (other) other.hidden = false;
  }
  /* 이번에 뽑은 N개 모아보기 — 마지막 회차까지 끝났고 2개 이상 뽑았을 때만 (v1.0.3) */
  const batchBtn = $("#btnBatch");
  if (batchBtn) {
    const recs = Array.isArray(state.sessionBatchDraws) ? state.sessionBatchDraws : [];
    /* N 은 티켓 수 — LAST 보너스는 그리드에 한 장 더 붙지만 개수에는 세지 않는다 */
    const n = recs.filter(d => !d.is_bonus).length;
    const done = hist ? true : (left <= 0 || stock <= 0);
    const showBatch = !hist && n >= 2 && done;
    batchBtn.hidden = !showBatch;
    if (showBatch) {
      const tx = $("#btnBatchTx");
      if (tx) tx.textContent = `이번에 뽑은 ${n}개 모아보기`;
      batchBtn.setAttribute("aria-label", `이번에 뽑은 ${n}개 상품 한눈에 모아보기`);
    }
  }
  $("#btnHome").textContent = "확인";
  const act = $$(".ractions")[0];
  if (act) act.classList.toggle("single", again.hidden && (!other || other.hidden));

  spawnFx();
  state.lastResult = res;
  /* 이 기기에 당첨 기록을 남긴다 — 「내 뽑기」에서 바로 다시 볼 수 있게 */
  if (!hist) rememberResult(res);
  refreshResStock();
  openModal($("#resultModal"));
  sfx(isLast || res.grade === "A" || res.grade === "B" || isSpGrade(res.grade) ? "hi" : "ok");
  /* 결과 카드 PNG를 미리 만들어 둔다 — 저장 버튼을 누른 순간 곧바로 공유 시트를 열 수 있게
     (iOS Safari는 클릭 제스처 안에서만 navigator.share를 허용한다) */
  setTimeout(() => { prepareResultCard(res); }, 350);
}

/* ---------------- 결과 이미지 저장 (Canvas → PNG 공유/다운로드) ---------------- */
const CARD_FONT = '"Apple SD Gothic Neo","Malgun Gothic","Noto Sans KR","Noto Sans CJK KR","Pretendard",sans-serif';

function cvRound(ctx, x, y, w, h, r) {
  const rr = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}
function cvSpaced(ctx, text, cx, y, spacing) {
  const chars = Array.from(text);
  const widths = chars.map(c => ctx.measureText(c).width);
  const total = widths.reduce((a, b) => a + b, 0) + spacing * Math.max(0, chars.length - 1);
  let x = cx - total / 2;
  chars.forEach((c, i) => { ctx.fillText(c, x, y); x += widths[i] + spacing; });
}
function cvWrap(ctx, text, maxW, maxLines) {
  const words = String(text || "").split(/\s+/).filter(Boolean);
  const lines = [];
  let cur = "";
  const flush = () => { if (cur) { lines.push(cur); cur = ""; } };
  for (const w of words) {
    const test = cur ? cur + " " + w : w;
    if (ctx.measureText(test).width <= maxW) { cur = test; continue; }
    flush();
    if (lines.length >= maxLines) break;
    if (ctx.measureText(w).width <= maxW) { cur = w; continue; }
    let buf = "";
    for (const ch of Array.from(w)) {
      if (ctx.measureText(buf + ch).width > maxW && buf) {
        lines.push(buf); buf = ch;
        if (lines.length >= maxLines) break;
      } else buf += ch;
    }
    cur = buf;
    if (lines.length >= maxLines) break;
  }
  if (lines.length < maxLines) flush();
  if (lines.length > maxLines) lines.length = maxLines;
  return lines;
}
function loadImg(src) {
  return new Promise(resolve => {
    if (!src) { resolve(null); return; }
    const im = new Image();
    im.onload = () => resolve(im);
    im.onerror = () => resolve(null);
    im.src = src;
  });
}

/* 결과 이미지에 그릴 때 교환코드는 뒷 4자리를 가린다 — SNS 공유로 남은 회차·코드가 새지 않게 */
function maskCode(code) {
  const c = String(code || "");
  return c.replace(/-([A-Z0-9]{4})$/, "-****");
}

async function renderResultCard(res) {
  const W = 1080, H = 1350;
  const cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const ctx = cv.getContext("2d");
  const isLast = res.grade === "last";
  const sp = isSpGrade(res.grade);

  try { if (document.fonts && document.fonts.load) await document.fonts.load('26px Meta'); } catch (e) {}
  try { if (document.fonts && document.fonts.ready) await document.fonts.ready; } catch (e) {}

  /* 배경 */
  const bg = ctx.createLinearGradient(0, 0, W, H);
  if (isLast) { bg.addColorStop(0, "#fffdf6"); bg.addColorStop(.55, "#fdf5e2"); bg.addColorStop(1, "#f1e0b7"); }
  else { bg.addColorStop(0, "#faf7ff"); bg.addColorStop(.55, "#f4efff"); bg.addColorStop(1, "#e9def8"); }
  ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
  const halo = ctx.createRadialGradient(W / 2, 320, 30, W / 2, 320, 640);
  halo.addColorStop(0, isLast ? "rgba(255,214,120,.55)" : "rgba(160,120,255,.26)");
  halo.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = halo; ctx.fillRect(0, 0, W, H);

  /* 카드 */
  const C = { x: 60, y: 60, w: 960, h: 1230, r: 56 };
  ctx.save();
  ctx.shadowColor = "rgba(18,30,60,.16)"; ctx.shadowBlur = 46; ctx.shadowOffsetY = 18;
  ctx.fillStyle = "#ffffff";
  cvRound(ctx, C.x, C.y, C.w, C.h, C.r); ctx.fill();
  ctx.restore();

  const cx = W / 2;
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";

  /* 상단 악센트 */
  ctx.fillStyle = isLast ? "#c99a2e" : "#6d28d9";
  cvRound(ctx, C.x + 44, C.y + 44, 92, 9, 5); ctx.fill();

  /* 포코코드 */
  ctx.fillStyle = "#8592a3";
  ctx.font = '26px Meta, ' + CARD_FONT;
  cvSpaced(ctx, "포코코드", cx, C.y + 112, 12);
  ctx.textAlign = "center";
  ctx.font = '700 25px ' + CARD_FONT;
  ctx.fillStyle = "#4a5568";
  ctx.fillText("포코코드 · 교환 티켓", cx, C.y + 152);

  /* 당첨 상품 */
  ctx.font = '900 30px ' + CARD_FONT;
  ctx.fillStyle = isLast ? "#a97c22" : "#6d28d9";
  cvSpaced(ctx, "당첨 상품", cx, C.y + 216, 9);

  /* 시리즈 */
  ctx.textAlign = "center";
  ctx.font = '800 38px ' + CARD_FONT;
  ctx.fillStyle = "#0e1524";
  ctx.fillText(`${res.series_vol}탄 ${res.series_short || ""}`.trim(), cx, C.y + 272);

  /* 등급 배지 — 앱 안의 배지와 같이 검정 한 색(v1.1.0). 등급은 글자로만 읽힌다 */
  const bY = C.y + 372, bR = 84;
  ctx.beginPath(); ctx.arc(cx, bY, bR, 0, Math.PI * 2); ctx.fillStyle = "#0e1524"; ctx.fill();
  ctx.lineWidth = 7; ctx.strokeStyle = "#ffffff"; ctx.stroke();
  const badgeInk = "#ffffff";
  ctx.fillStyle = badgeInk;
  ctx.textBaseline = "middle";
  if (isLast) {
    ctx.font = '900 34px ' + CARD_FONT;
    cvSpaced(ctx, "LAST", cx, bY - 10, 3);
    ctx.font = '800 20px ' + CARD_FONT;
    ctx.fillText("상", cx, bY + 30);
  } else {
    ctx.font = '900 62px ' + CARD_FONT;
    ctx.fillText(String(res.grade || ""), cx, bY - (sp ? 4 : 0));
    if (!sp) { ctx.font = '800 22px ' + CARD_FONT; ctx.fillText("상", cx, bY + 46); }
  }
  ctx.textBaseline = "alphabetic";

  /* 상품 이미지 */
  const P = { x: 120, y: C.y + 476, w: 840, h: 400 };
  ctx.save();
  ctx.shadowColor = "rgba(20,32,60,.07)"; ctx.shadowBlur = 26; ctx.shadowOffsetY = 8;
  ctx.fillStyle = "#f7f9fe";
  cvRound(ctx, P.x, P.y, P.w, P.h, 36); ctx.fill();
  ctx.restore();
  ctx.strokeStyle = "#e9eef8"; ctx.lineWidth = 2;
  cvRound(ctx, P.x, P.y, P.w, P.h, 36); ctx.stroke();

  const im = await loadImg(res.img);
  if (im && im.width) {
    const box = { x: P.x + 34, y: P.y + 26, w: P.w - 68, h: P.h - 52 };
    const s = Math.min(box.w / im.width, box.h / im.height);
    const dw = im.width * s, dh = im.height * s;
    ctx.drawImage(im, box.x + (box.w - dw) / 2, box.y + (box.h - dh) / 2, dw, dh);
  } else {
    ctx.fillStyle = "#c8d2e3"; ctx.font = '700 28px ' + CARD_FONT; ctx.textAlign = "center";
    ctx.fillText("이미지 준비 중", cx, P.y + P.h / 2);
  }

  /* LAST 보너스 — 이미지 패널 위 골드 라벨 */
  if (res.bonus) {
    ctx.font = '800 21px ' + CARD_FONT;
    const label = "LAST상 추가 당첨";
    const tw = ctx.measureText(label).width;
    const pw = tw + 42, ph = 44;
    const px = P.x + 26, py = P.y + 22;
    ctx.fillStyle = "rgba(255,247,226,.96)";
    cvRound(ctx, px, py, pw, ph, 12); ctx.fill();
    ctx.strokeStyle = "#ecd9a8"; ctx.lineWidth = 2;
    cvRound(ctx, px, py, pw, ph, 12); ctx.stroke();
    ctx.fillStyle = "#8a6416"; ctx.textAlign = "center";
    ctx.fillText(label, px + pw / 2, py + ph / 2 + 8);
  }

  /* 상품명 */
  ctx.textAlign = "center";
  ctx.fillStyle = "#0e1524";
  ctx.font = '900 44px ' + CARD_FONT;
  const nameLines = cvWrap(ctx, res.name, 800, 2);
  let ny = C.y + 950;
  nameLines.forEach(ln => { ctx.fillText(ln, cx, ny); ny += 50; });

  /* 티켓 번호 */
  ctx.font = '800 27px ' + CARD_FONT;
  ctx.fillStyle = "#4a5568";
  const noTxt = res.ticket_no ? `TICKET No. ${res.ticket_no}` : "LAST BONUS";
  ctx.fillText(`${noTxt}  ·  ${maskCode(res.code)}`, cx, ny + 38);

  /* 구분선 + 푸터 */
  ctx.strokeStyle = "#eef1f6"; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(C.x + 90, C.y + 1130); ctx.lineTo(C.x + C.w - 90, C.y + 1130); ctx.stroke();
  ctx.font = '26px Meta, ' + CARD_FONT;
  ctx.fillStyle = "#8592a3";
  ctx.textAlign = "center";
  cvSpaced(ctx, "code.pokokuji.kr", cx, C.y + 1174, 6);

  return await new Promise(r => {
    try { cv.toBlob(b => r(b), "image/png"); } catch (e) { r(null); }
  });
}

let cardCache = null;   // { key, blob } — 결과 모달이 열릴 때 미리 렌더
function cardKey(res) {
  return [res && res.code, res && res.ticket_no, res && res.grade, res && res.img].join("|");
}
async function prepareResultCard(res) {
  if (!res) return null;
  if (cardCache && cardCache.key === cardKey(res)) return cardCache.blob;
  try {
    const blob = await renderResultCard(res);
    if (blob) cardCache = { key: cardKey(res), blob };
    return blob;
  } catch (e) {
    return null;
  }
}

async function saveResultImage(res) {
  const btn = $("#btnSaveImg"), tx = $("#btnSaveImgTx");
  if (!res || !btn || btn.disabled) return;
  const old = tx.textContent;
  btn.disabled = true;
  tx.textContent = "이미지 만드는 중…";
  try {
    let blob = cardCache && cardCache.key === cardKey(res) ? cardCache.blob : null;
    if (!blob) blob = await prepareResultCard(res);
    if (!blob) throw new Error("no_blob");
    const fname = `pokocode-${res.series_vol || ""}tan-${res.ticket_no || 0}.png`;
    const file = new File([blob], fname, { type: "image/png" });
    /* 공유 시트는 터치 기기에서만 시도한다 — PC 크롬은 navigator.canShare 가 true라도
       navigator.share 가 실패하면 저장이 안 되고 조용히 끝나는 문제가 있었다. */
    const touch = (navigator.maxTouchPoints || 0) > 0
      && !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
    if (touch && navigator.share && navigator.canShare && navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: "포코코드 당첨 결과" });
        return;
      } catch (e) {
        /* 사용자가 공유를 취소한 경우에만 그대로 끝낸다. 그 밖의 실패는 다운로드로 이어 간다. */
        if (e && e.name === "AbortError") return;
      }
    }
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = fname;
    a.rel = "noopener";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    toast("결과 이미지를 저장했어요");
  } catch (e) {
    toast("이미지를 저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
  } finally {
    btn.disabled = false;
    tx.textContent = old;
  }
}

/* ---------------- 이번에 뽑은 상품 모아보기 (v1.0.3) ----------------
   여러 장을 연속으로 뽑았을 때 결과를 2열 카드 그리드로 한눈에 모아 본다.
   · 결과 모달 「이번에 뽑은 N개 모아보기」 — 이번 배치(코드 확인 1회)가 끝났을 때
   · 「내 뽑기」 「모아보기」 — 이 기기에서 뽑은 기록 전체
   이미지에는 교환코드를 넣지 않는다(티켓 번호만). */
const batchState = { items: [], lookup: false };

/* 등급 정렬 순서 — LAST 보너스 → LAST → SP → A~Z */
function batchRank(key) {
  const k = String(key || "");
  if (k === "PLUS") return -1;
  if (k === "last") return 0;
  const m = /^SP(\d+)$/.exec(k);
  if (m) return 1 + Number(m[1]) / 1000;
  return 2 + (k.charCodeAt(0) || 0) / 10000;
}
const batchGradeKey = it => (it && it.is_bonus ? "PLUS" : String((it && it.grade) || ""));
function batchGradeLabel(key) {
  const k = String(key || "");
  if (k === "PLUS") return "LAST+";
  if (k === "last") return "LAST";
  if (!k) return "—";
  return isSpGrade(k) ? k : k + "상";
}
function batchChipCls(key) {
  const k = String(key || "");
  if (k === "PLUS" || k === "last") return " last";
  if (isSpGrade(k)) return " sp";
  if (k === "A" || k === "B") return " hi";
  return "";
}
function batchChipsHtml(items) {
  const count = new Map();
  items.forEach(it => {
    const k = batchGradeKey(it);
    count.set(k, (count.get(k) || 0) + 1);
  });
  const keys = Array.from(count.keys()).sort((a, b) => batchRank(a) - batchRank(b));
  return keys.map(k =>
    `<span class="bchip${batchChipCls(k)}"><b>${esc(batchGradeLabel(k))}</b> ${count.get(k)}</span>`
  ).join("");
}
/* 카드 좌상단 등급 배지 — LAST 는 금색, 상위 등급은 색으로 구분 */
function batchBadgeHtml(it) {
  const g = String(it.grade || "");
  if (it.is_bonus) return `LAST<em>+</em>`;
  if (g === "last" || it.is_last) return `LAST<em>상</em>`;
  if (isSpGrade(g)) return `${esc(g)}<em>등급</em>`;
  if (!g) return `—`;
  return `${esc(g)}<em>상</em>`;
}
function batchNormItems(items) {
  return (items || []).filter(it => it && (it.name || it.prize_name)).map(it => ({
    grade: String(it.grade || ""),
    name: it.name || it.prize_name || "",
    img: it.img || it.img_url || "",
    ticket_no: it.ticket_no || null,
    code: it.code || "",
    series_id: it.series_id || "",
    series_vol: it.series_vol || 0,
    series_short: it.series_short || "",
    is_last: it.is_last === true || it.grade === "last",
    is_bonus: it.is_bonus === true
  }));
}

function openBatchModal(items, opts) {
  const o = opts || {};
  const list = batchNormItems(items);
  if (!list.length) return false;
  batchState.items = list;
  batchState.lookup = !!o.lookup;
  const n = list.length;
  const series = [];
  list.forEach(it => {
    const k = `${it.series_vol || ""}탄 ${it.series_short || ""}`.replace(/^탄\s*/, "").trim();
    if (k && series.indexOf(k) < 0) series.push(k);
  });
  $("#batchTitle").textContent = o.title || "이번에 뽑은 상품 한눈에 보기";
  const bonusN = list.filter(it => it.is_bonus).length;
  const subParts = [];
  if (series.length) subParts.push(series.length === 1 ? series[0] : "여러 시리즈");
  subParts.push(`총 ${n}개` + (bonusN ? " (LAST 보너스 포함)" : ""));
  $("#batchSub").textContent = subParts.join(" · ");
  $("#batchChips").innerHTML = batchChipsHtml(list);
  $("#batchGrid").innerHTML = list.map((it) => {
    const cls = it.is_last || it.is_bonus ? " last" : isSpGrade(it.grade) ? " sp" : it.grade === "A" ? " a" : it.grade === "B" ? " b" : "";
    const img = it.img
      ? `<img src="${esc(thumbSrc(it.img))}" data-fb="${esc(it.img)}" alt="" loading="eager">`
      : "";
    const no = it.is_bonus ? "LAST 보너스" : (it.ticket_no ? `#${it.ticket_no}번` : "—");
    return `<div class="bcard${cls}">
      <div class="bcard-img">
        <span class="bcard-g${cls}">${batchBadgeHtml(it)}</span>
        ${img}
      </div>
      <p class="bcard-n">${esc(it.name)}</p>
      <p class="bcard-no">${esc(no)}</p>
    </div>`;
  }).join("");
  $$("#batchGrid img").forEach(im => im.addEventListener("error", () => {
    const fb = im.dataset.fb;
    if (fb && im.src !== fb) { im.src = fb; }
  }, { once: true }));
  const lk = $("#batchLookup");
  if (lk) lk.hidden = !batchState.lookup;
  const grid = $("#batchGrid");
  if (grid) grid.scrollTop = 0;
  openModal($("#batchModal"));
  /* 저장 버튼을 누른 순간 곧바로 공유 시트를 열 수 있게 미리 그려 둔다 */
  setTimeout(() => { prepareBatchCard(list); }, 320);
  return true;
}
function closeBatchModal() {
  closeModal($("#batchModal"));
}

/* ---------- 모아보기 이미지 (Canvas → PNG) ---------- */
function batchKey(items) {
  return items.map(it => [it.is_bonus ? "B" : "N", it.code || "", it.ticket_no || "",
    it.grade || "", it.name || "", it.img || ""].join("~")).join("|");
}
let batchCache = null;     // { key, blob }
async function prepareBatchCard(items) {
  const list = items || [];
  if (!list.length) return null;
  const key = batchKey(list);
  if (batchCache && batchCache.key === key) return batchCache.blob;
  try {
    const blob = await renderBatchCard(list);
    if (blob) batchCache = { key, blob };
    return blob;
  } catch (e) { return null; }
}
function batchBadgeBox(ctx, x, y, text) {
  const has = /[가-힣]/.test(text);
  ctx.font = '800 21px ' + CARD_FONT;
  const tw = ctx.measureText(text).width;
  const pw = tw + (has ? 18 : 26), ph = 38;
  cvRound(ctx, x, y, pw, ph, 10); ctx.fill();
  ctx.fillStyle = "#ffffff";
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(text, x + pw / 2, y + ph / 2 + 1);
  ctx.textBaseline = "alphabetic";
  return pw;
}

async function renderBatchCard(items) {
  const list = items.slice(0, 60);
  const W = 1080;
  const cols = list.length >= 7 ? 3 : 2;
  const padX = 56, gap = 22;
  const cardW = Math.floor((W - padX * 2 - gap * (cols - 1)) / cols);
  const imgH = Math.round(cardW * 0.86);
  const cardH = imgH + 100;
  const rows = Math.ceil(list.length / cols);
  const hasLast = list.some(it => it.is_last || it.is_bonus);

  const count = new Map();
  list.forEach(it => { const k = batchGradeKey(it); count.set(k, (count.get(k) || 0) + 1); });
  const chipKeys = Array.from(count.keys()).sort((a, b) => batchRank(a) - batchRank(b));
  const chipText = chipKeys.map(k => `${batchGradeLabel(k)} ${count.get(k)}`).join("  ·  ");

  const headTop = 60;
  const chipY = headTop + 268;
  const chipW = W - padX * 2;

  /* 임시 캔버스로 요약 줄 높이를 먼저 잰다 */
  const probe = document.createElement("canvas").getContext("2d");
  probe.font = '800 27px ' + CARD_FONT;
  const chipLines = cvWrap(probe, chipText, chipW, 2);
  const chipH = chipLines.length * 38;
  const gridTop = chipY + chipH + 34;
  const H = Math.round(gridTop + rows * cardH + (rows - 1) * gap + 150);

  const cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const ctx = cv.getContext("2d");
  try { if (document.fonts && document.fonts.load) await document.fonts.load('26px Meta'); } catch (e) {}
  try { if (document.fonts && document.fonts.ready) await document.fonts.ready; } catch (e) {}

  /* 배경 */
  const bg = ctx.createLinearGradient(0, 0, W, H);
  if (hasLast) { bg.addColorStop(0, "#fffdf6"); bg.addColorStop(.5, "#f8fafd"); bg.addColorStop(1, "#eef2fa"); }
  else { bg.addColorStop(0, "#faf7ff"); bg.addColorStop(.55, "#f4efff"); bg.addColorStop(1, "#e9def8"); }
  ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
  const halo = ctx.createRadialGradient(W / 2, 210, 30, W / 2, 210, 620);
  halo.addColorStop(0, hasLast ? "rgba(255,214,120,.42)" : "rgba(160,120,255,.22)");
  halo.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = halo; ctx.fillRect(0, 0, W, H);

  const cx = W / 2;
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";

  /* 상단 악센트 */
  ctx.fillStyle = hasLast ? "#c99a2e" : "#6d28d9";
  cvRound(ctx, cx - 46, headTop, 92, 9, 5); ctx.fill();

  /* 포코코드 */
  ctx.fillStyle = "#6f7d90";
  ctx.font = '26px Meta, ' + CARD_FONT;
  cvSpaced(ctx, "포코코드", cx, headTop + 58, 12);
  ctx.textAlign = "center";

  /* 제목 */
  ctx.font = '900 40px ' + CARD_FONT;
  ctx.fillStyle = "#0e1524";
  ctx.fillText("이번에 뽑은 상품", cx, headTop + 124);

  /* 시리즈 · 총 N개 */
  const series = [];
  list.forEach(it => {
    const k = `${it.series_vol || ""}탄 ${it.series_short || ""}`.replace(/^탄\s*/, "").trim();
    if (k && series.indexOf(k) < 0) series.push(k);
  });
  const sub = (series.length === 1 ? series[0] + " · " : series.length ? "여러 시리즈 · " : "")
    + `총 ${list.length}개`;
  ctx.font = '800 30px ' + CARD_FONT;
  ctx.fillStyle = hasLast ? "#8a6416" : "#6d28d9";
  ctx.fillText(sub, cx, headTop + 176);

  /* 등급 요약 */
  ctx.font = '800 27px ' + CARD_FONT;
  ctx.fillStyle = "#4a5568";
  ctx.textAlign = "center";
  chipLines.forEach((ln, i) => ctx.fillText(ln, cx, chipY + 30 + i * 38));

  /* 카드 그리드 */
  const imgs = await Promise.all(list.map(it => loadImg(it.img)));
  list.forEach((it, i) => {
    const r = Math.floor(i / cols), c = i % cols;
    const x = padX + c * (cardW + gap);
    const y = gridTop + r * (cardH + gap);

    ctx.save();
    ctx.shadowColor = "rgba(18,30,60,.10)"; ctx.shadowBlur = 18; ctx.shadowOffsetY = 6;
    ctx.fillStyle = it.is_last || it.is_bonus ? "#fffdf7" : "#ffffff";
    cvRound(ctx, x, y, cardW, cardH, 22); ctx.fill();
    ctx.restore();
    ctx.strokeStyle = it.is_last || it.is_bonus ? "#ecd9a8" : "#e6ecf7"; ctx.lineWidth = 2;
    cvRound(ctx, x, y, cardW, cardH, 22); ctx.stroke();

    /* 이미지 패널 */
    const p = { x: x + 12, y: y + 12, w: cardW - 24, h: imgH - 24 };
    ctx.fillStyle = "#f6f9fe";
    cvRound(ctx, p.x, p.y, p.w, p.h, 16); ctx.fill();
    const im = imgs[i];
    if (im && im.width) {
      const box = { x: p.x + 12, y: p.y + 12, w: p.w - 24, h: p.h - 24 };
      const s = Math.min(box.w / im.width, box.h / im.height);
      ctx.drawImage(im, box.x + (box.w - im.width * s) / 2, box.y + (box.h - im.height * s) / 2,
        im.width * s, im.height * s);
    } else {
      ctx.fillStyle = "#c8d2e3"; ctx.font = '700 20px ' + CARD_FONT; ctx.textAlign = "center";
      ctx.fillText("이미지 준비 중", p.x + p.w / 2, p.y + p.h / 2);
    }

    /* 등급 배지 */
    const g = String(it.grade || "");
    let bgc = "rgba(51,65,85,.92)";
    if (it.is_last || g === "last") bgc = "rgba(58,42,8,.93)";
    else if (isSpGrade(g)) bgc = "rgba(74,55,184,.95)";
    else if (g === "A") bgc = "rgba(109,40,217,.95)";
    else if (g === "B") bgc = "rgba(11,125,93,.95)";
    ctx.fillStyle = bgc;
    ctx.textAlign = "left";
    batchBadgeBox(ctx, p.x + 10, p.y + 10, it.is_bonus ? "LAST+" : batchGradeLabel(g));

    /* 상품명 */
    ctx.textAlign = "left";
    ctx.fillStyle = "#0e1524";
    ctx.font = '800 25px ' + CARD_FONT;
    const nameLines = cvWrap(ctx, it.name, cardW - 32, 2);
    let ny = y + imgH + 2;
    nameLines.forEach(ln => { ctx.fillText(ln, x + 16, ny); ny += 31; });

    /* 티켓 번호 */
    ctx.font = '700 20px ' + CARD_FONT;
    ctx.fillStyle = "#8592a3";
    const no = it.is_bonus ? "LAST 보너스" : (it.ticket_no ? `TICKET No. ${it.ticket_no}` : "");
    ctx.fillText(no, x + 16, y + cardH - 16);
  });

  /* 푸터 */
  ctx.strokeStyle = "#e4e9f2"; ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(padX, H - 108); ctx.lineTo(W - padX, H - 108); ctx.stroke();
  ctx.textAlign = "center";
  ctx.font = '26px Meta, ' + CARD_FONT;
  ctx.fillStyle = "#8592a3";
  cvSpaced(ctx, "code.pokokuji.kr", cx, H - 56, 6);

  return await new Promise(r => {
    try { cv.toBlob(b => r(b), "image/png"); } catch (e) { r(null); }
  });
}

/* 결과 이미지와 같은 방식 — 터치 기기는 공유 시트, 그 밖에는 파일 다운로드 */
async function saveBatchImage() {
  const btn = $("#btnBatchImg"), tx = $("#btnBatchImgTx");
  if (!btn || btn.disabled || !batchState.items.length) return;
  const old = tx.textContent;
  btn.disabled = true;
  tx.textContent = "이미지 만드는 중…";
  try {
    let blob = batchCache && batchCache.key === batchKey(batchState.items) ? batchCache.blob : null;
    if (!blob) blob = await prepareBatchCard(batchState.items);
    if (!blob) throw new Error("no_blob");
    const fname = `pokocode-batch-${batchState.items.length}ea.png`;
    const file = new File([blob], fname, { type: "image/png" });
    const touch = (navigator.maxTouchPoints || 0) > 0
      && !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
    if (touch && navigator.share && navigator.canShare && navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: "포코코드 뽑은 상품" });
        return;
      } catch (e) {
        if (e && e.name === "AbortError") return;
      }
    }
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = fname;
    a.rel = "noopener";
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    toast("모아보기 이미지를 저장했어요");
  } catch (e) {
    toast("이미지를 저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.");
  } finally {
    btn.disabled = false;
    tx.textContent = old;
  }
}

async function doDraw() {
  if (state.busy) return;  const r = state.redeemed;
  if (!r) { toast("교환코드를 먼저 확인해 주세요"); return; }
  // 큐에서 아직 횟수가 남았고 기한이 지나지 않은 첫 코드로 뽑는다 (앞 코드부터 순서대로 소모)
  const active = usableCode();
  if ((Number(r.left) || 0) > 0 && !active) {
    toast("사용기한이 지나 코드가 중지되었어요. " + REFUND_SHORT);
    renderStage();
    return;
  }
  if ((Number(r.left) || 0) <= 0 || !active) { toast("이 코드는 모든 횟수를 사용했어요"); return; }
  if (!state.agree) { toast("코드 사용 안내에 동의해 주세요"); return; }
  if (!state.pick) { toast("티켓 번호를 먼저 골라 주세요"); return; }

  const n = state.pick;
  state.busy = true;
  renderStage();
  const cell = $(`#numgrid .n[data-n="${n}"]`);
  if (cell) { cell.classList.add("tearing"); }

  let res;
  try {
    res = await rpc("ck_draw", { p_code: active.code, p_ticket_no: n, p_session: state.session });
  } catch (e) {
    res = { __err: e };
  }

  if (!res || res.__err || !res.ok) {
    state.busy = false;
    if (cell) cell.classList.remove("tearing");
    const reason = res && res.reason;
    const map = {
      exhausted: "이 코드는 모든 횟수를 사용했어요.",
      sold_out: "이 시리즈는 준비된 수량이 모두 소진됐어요.",
      closed: "이 시리즈는 현재 운영이 종료되었어요.",
      not_found: "코드를 다시 확인해 주세요.",
      revoked: "사용이 중지된 코드예요.",
      ticket_taken: "방금 다른 분이 뜯은 번호예요. 다른 번호를 골라 주세요.",
      bad_ticket: "없는 티켓 번호예요. 다시 골라 주세요.",
      queued: "아직 내 차례가 아니에요. 순서가 되면 번호판이 열립니다.",
      queue: "라스트 10장 구간이라 대기열로 진행해요.",
      expired: "사용기한이 지나 코드가 중지되었어요. " + REFUND_SHORT
    };
    toast(res && res.__err ? errText(res.__err) : (map[reason] || "뽑기에 실패했어요. 다시 시도해 주세요."));
    if (reason === "exhausted") rememberUsedCodes([active.code]);   // 서버가 '횟수 다 씀'이라고 한 코드
    if (reason === "ticket_taken" || reason === "bad_ticket") state.pick = null;
    // 대기열 응답이 오면 화면을 바로 대기 상태로 맞춘다
    if (res && res.queue) {
      state.qSeen = true;
      setQueue(res.queue);
    }
    if (reason === "queue") await joinQueue();
    // 서버 상태로 화면을 다시 맞춥니다. (큐에 든 코드 전부 재확인)
    try {
      const fresh = [];
      for (const c of state.queue) {
        const again = await rpc("ck_redeem", { p_code: c.code, p_session: state.session });
        if (again && again.ok) {
          fresh.push({ ...c, tickets: Number(again.tickets) || 0, used: Number(again.used) || 0, left: Number(again.left) || 0, expires_at: again.expires_at || c.expires_at || null, series_remaining: Number(again.series_remaining) || 0, queue: again.queue || c.queue || null });
        } else if (again && again.reason === "expired") {
          /* 기한이 넘어간 코드 — 횟수를 그대로 두고 expires_at 을 확실히 넣어 만료 상태로 그린다 */
          fresh.push({ ...c, used: Number(again.used) || Number(c.used) || 0, left: Number(again.left) || 0, expires_at: again.expires_at || c.expires_at || new Date().toISOString(), series_remaining: 0 });
        }
      }
      if (fresh.length) {
        state.queue = fresh;
        state.redeemed = aggregateQueue(fresh) || state.redeemed;
        if (seriesOf(fresh[0].series_id)) seriesOf(fresh[0].series_id).remaining = Number(fresh[0].series_remaining) || 0;
        /* 서버 기준으로 남은 횟수가 0이 된 코드만 '사용 완료'로 기록 (v1.0.2) */
        fresh.filter(c => (Number(c.left) || 0) <= 0).forEach(c => rememberUsedCodes([c.code]));
      }
    } catch (e) { /* ignore */ }
    await Promise.all([loadMap(state.sid), ensureLineup(state.sid), loadSeries()]);
    renderAll();
    return;
  }

  // 성공
  state.busy = false;
  state.pick = null;
  /* 이번 배치 기록 — 마지막 회차 뒤 「이번에 뽑은 N개 모아보기」에 쓴다 (v1.0.3) */
  if (!Array.isArray(state.sessionBatchDraws)) state.sessionBatchDraws = [];
  const drawRec = {
    grade: res.grade, name: res.prize_name || res.name || "", img: res.img || "",
    ticket_no: res.ticket_no || null, code: res.code || active.code,
    series_id: res.series_id, series_vol: res.series_vol, series_short: res.series_short,
    is_last: res.grade === "last", is_bonus: false
  };
  state.sessionBatchDraws.push(drawRec);
  if (res.bonus) {
    state.sessionBatchDraws.push({
      grade: "last", name: res.bonus.name || "", img: res.bonus.img || "",
      ticket_no: null, code: drawRec.code,
      series_id: res.series_id, series_vol: res.series_vol, series_short: res.series_short,
      is_last: true, is_bonus: true
    });
  }
  if (state.maps[state.sid]) {
    state.maps[state.sid].taken.add(Number(res.ticket_no));
    state.maps[state.sid].today = (state.maps[state.sid].today || 0) + 1;
  }
  // 뽑은 코드의 남은 횟수를 큐에 반영하고, 화면용 합계를 다시 계산
  active.left = Number(res.left) || 0;
  active.used = Math.max((Number(active.tickets) || 0) - active.left, 0);
  active.series_remaining = Number(res.series_remaining) || 0;
  state.queue.forEach(c => { c.series_remaining = active.series_remaining; });
  state.redeemed = aggregateQueue(state.queue) || r;
  /* 이 코드로 마지막 뽑기를 끝냈으면 그때만 '사용 완료'로 기록한다 (v1.0.2)
     — 같은 안내문을 다시 붙여넣을 때 이미 다 쓴 코드를 걸러내기 위한 기록이다. */
  if (active.left <= 0) rememberUsedCodes([active.code]);
  const s = seriesOf(res.series_id);
  if (s) s.remaining = Number(res.series_remaining) || 0;

  // 대기열: 내 차례 2분 새로 시작 / 다 뜯었으면 자리 비우기
  if (res.queue) { setQueue(res.queue); }
  else if (!res.queue && state.qinfo) { state.qinfo = null; state.qDeadline = 0; }
  if ((Number(state.redeemed.left) || 0) <= 0) leaveQueue();

  renderAll();
  sfx("tear");
  await playReveal(res);
  showResult(res);

  // 뒤에서 최신 상태 동기화 (다른 손님의 뽑기·재고 반영)
  Promise.all([loadMap(state.sid), ensureLineup(res.series_id), loadRecent(res.series_id), loadSeries()])
    .then(() => { renderAll(); renderTicker(); refreshResStock(); })
    .catch(() => {});
}

/* ---------------- legal ---------------- */
const LEGAL = {
  guide: {
    title: "이용 안내",
    body: `
      <p>포코코드는 네이버 스마트스토어에서 구매한 <b>교환코드 전용 페이지</b>입니다. 이 페이지에서는 결제가 이루어지지 않으며, 결제·배송·환불은 모두 스마트스토어 주문에서 처리됩니다.</p>
      <p>· 결제는 <b>네이버 스마트스토어에서만</b> 진행돼요. 다른 링크로 결제를 요구받으시면 사기이니 주의해 주세요.</p>

      <h3>이용 전 필독 안내</h3>
      <ol>
        <li>포코코드는 남은 구성 수량 비율(확률)에 따라 실물 굿즈가 배정되는 <b>랜덤 상품</b>입니다.</li>
        <li>단 <b>1장</b>만 확인해도 <b>최상위 구성(LAST·A상)</b>이 나올 수 있지만, 반대로 <b>10장</b>을 확인하더라도 <b>모두 하위 구성</b>이 나올 수 있습니다.</li>
        <li>교환코드 사용은 고객님의 자발적인 선택에 따라 진행되며, <b>수량과 관계없이 상위 구성 배정은 보장되지 않습니다.</b> 단순히 원하는 상품이 나오지 않았다는 이유로는 교환·환불이 어렵습니다. (상품 하자·오배송 등 법정 환불 사유 제외)</li>
        <li>이용 전 반드시 각 시리즈의 전체 구성과 남은 수량을 충분히 확인하신 뒤 신중하게 이용해 주세요.</li>
        <li>잔여 <b>10장 이하</b> 구간은 <b>2분 대기열</b>로 진행되며, <b>라스트상(LAST)</b>은 스마트스토어 구매 순서가 아니라 <b>사이트에서 실제 마지막 티켓을 완료한 고객</b>에게 증정됩니다.</li>
        <li><b>동시 접속</b> 시 <b>먼저 완료한 분</b>께 해당 번호가 배정되며, <b>이미 완료된 번호</b>는 선택이 불가합니다.</li>
        <li>교환코드는 <b>받은 시점부터 72시간</b> 안에 사용해 주세요. <b>판매 가능 수량이 10장 이하</b>일 때 발송되는 코드는 <b>24시간</b>이며, <b>기한이 지나면 코드가 중지되고 미사용 회차가 환불</b>됩니다.</li>
      </ol>
      <p>· 구매는 스마트스토어에서, 뽑기는 여기서 해요. (만 19세 이상 이용 가능)</p>

      <h3>1. 주문부터 수령까지</h3>
      <ol>
        <li>스마트스토어에서 원하는 수량(장)을 결제합니다.</li>
        <li>주문 확인 후 <b>교환코드</b>를 톡톡 또는 문자로 보내드립니다. 코드의 티켓 수만큼 뜯을 수 있습니다.</li>
        <li>이 페이지에 교환코드를 입력하고, 남은 번호 중 원하는 티켓을 골라 뜯습니다. 회원가입은 없습니다.</li>
        <li>확정된 상품은 국내 보유분 기준 <b>1~3영업일 내</b>, 일본 직수입 품목은 <b>최대 3주(통관 포함)</b> 안에 주문하신 배송지로 보내드립니다.</li>
      </ol>
      <p>· 본 서비스의 교환권은 <b>운영정책상 만 19세 이상</b>만 구매·이용할 수 있습니다.</p>
      <p><b>결과 다시 보기</b> — 이미 뽑은 결과는 홈 상단 <b>「내 뽑기」</b> 메뉴에서 언제든 다시 확인할 수 있습니다. <b>코드를 다시 입력하면 내 결과를 볼 수 있으니 코드를 꼭 보관해 주세요.</b> 결과 이미지도 그 자리에서 다시 저장할 수 있습니다.</p>
      <p><b>코드 사용기한</b> — 코드는 받은 시점부터 <b>72시간</b> 안에 사용해 주세요. <b>판매 가능 수량</b>(남은 상품 수량에서 미사용 코드 예약분을 뺀 수)이 <b>10장 이하</b>일 때 발송되는 코드는 <b>24시간</b>입니다. 결제할 때 11장 이상이었더라도 코드 발송 시점에 따라 24시간이 적용될 수 있습니다. <b>${REFUND_SHORT}</b></p>

      <h3>2. 주문과 교환코드 연결</h3>
      <p>교환코드는 <b>주문을 확인한 뒤 그 주문에 맞춰 발급</b>됩니다. 코드를 받으셨다면 이미 주문과 연결된 상태이므로, 페이지에는 <b>코드만 입력</b>하시면 됩니다. 주문번호·수령인·연락처를 따로 입력하지 않습니다.</p>
      <p>코드가 확인되지 않거나 다른 시리즈로 나오면, <b>네이버 스마트스토어 톡톡</b>으로 주문번호와 함께 알려 주세요. 운영자가 주문 내역과 대조해 바로 처리해 드립니다.</p>
      <p><b>${ISSUE_UNIT_TXT}</b> 전용 링크도 코드 1개당 1개이며, 여러 개를 구매하신 경우 <b>+ 코드 추가</b> 버튼으로 최대 10개까지 한 번에 입력해 연속으로 뜯으실 수 있습니다. 코드는 타인에게 양도하거나 재판매할 수 없습니다.</p>
      <p><b>잔여 티켓이 10장 이하</b>가 되면 그 시리즈는 순번 대기열로 진행됩니다. 11장 이상일 때는 대기 없이 바로 뽑을 수 있습니다.<br>
      · 코드를 확인한 순서대로 줄을 서고, <b>차례가 된 사람만</b> 번호판이 열립니다. 한 차례에 <b>2분</b> 안에 티켓을 골라 주세요.<br>
      · <b>교환코드 1개당 대기열 1자리</b>입니다. 같은 코드로 다른 기기·탭에서 동시에 줄을 설 수 없습니다.<br>
      · <b>동시 접속 시 먼저 완료한 분께 해당 번호가 배정</b>되며, <b>이미 완료된 번호는 선택이 불가</b>합니다.<br>
      · 대기 화면이 <b>5분 넘게 응답하지 않으면</b>(탭을 닫은 경우 등) 자리가 만료됩니다.<br>
      · <b>대기 중에는 교환코드가 소비되지 않습니다.</b> 2분이 지나 차례가 넘어가도 코드는 그대로 남아 다시 줄을 서면 맨 뒤에서 시작합니다.</p>
      <p><b>라스트상(LAST) 기준</b> — 스마트스토어 구매 순서나 코드 수령 순서가 아니라, <b>포코코드 사이트에서 실제 마지막 티켓을 완료한 고객</b>에게 증정됩니다.</p>

      <h3>3. 배송비 · 배송</h3>
      <p>· 오픈 이벤트 기간(~12월 27일)에는 <b>15,000원 이상 구매 시 무료배송</b>이며, 12월 28일부터는 스마트스토어 주문 화면 기준으로 <b>기본 4,000원</b>·<b>50,000원 이상 구매 시 무료</b>로 돌아갑니다.<br>
      · 제주·도서산간은 <b>3,000원이 추가</b>됩니다.<br>
      · 결제 화면에 표시되는 금액이 최종 배송비입니다.<br>
      · 한 주문에서 여러 장을 뽑아도 <b>합배송</b>으로 한 번만 발송되며, 주문이 다르면 따로 포장됩니다.</p>
      <p>배송지는 <b>스마트스토어 주문서에 입력한 수령인·배송지</b>가 기준입니다. 선물하기로 주문하신 경우에도 주문서의 수령인에게 발송됩니다. 주소 변경은 출고 전까지 스마트스토어 톡톡으로 알려 주세요.</p>
      <p>확정된 상품은 <b>국내 보유분 기준 영업일 1~3일 내</b>, <b>일본 직수입 품목 최대 3주(통관 포함)</b> 안에 출고됩니다. 직수입 품목은 현지 출고와 통관 일정에 따라 3주까지 걸릴 수 있으며, 입고가 빠르면 그보다 먼저 출고됩니다. 주말·공휴일과 택배사 사정에 따라 하루 이틀 늦어질 수 있습니다.</p>
      <p><b>오배송·파손 확인 자료</b> — 오배송·파손 확인을 위해 <b>택배 상자 개봉 전부터 촬영한 영상</b>을 함께 보내주시면 빠른 확인에 도움이 됩니다. 영상이 없는 경우에도 상품과 포장 상태를 확인할 수 있는 <b>사진 등 관련 자료</b>로 접수할 수 있습니다. 받은 뒤 스마트스토어 톡톡으로 알려 주시면 확인 후 교환·환불해 드립니다.</p>

      <h3>4. 취소 · 환불</h3>
      <p>· <b>미사용 교환코드</b>는 사용 전까지 스마트스토어 주문에서 취소할 수 있습니다.<br>
      · 일부만 사용한 경우 사용하지 않은 티켓 수량만큼 취소할 수 있습니다.<br>
      · <b>티켓을 열어 상품의 종류·등급이 확정된 뒤에는 단순 변심에 따른 취소·환불이 제한됩니다.</b><br>
      · 다만 <b>상품 하자·오배송·표시·광고와 다른 경우</b>는 관련 법령(공급받은 날부터 <b>3개월 이내</b> 또는 그 사실을 안 날·알 수 있었던 날부터 <b>30일 이내</b>)에 따라 정상적인 교환·환불이 가능합니다. 스마트스토어 톡톡으로 알려 주시면 확인 후 처리해 드립니다.</p>
      <p><b>티켓이 먼저 소진된 경우</b> — 판매 마지막 구간에서 구매와 코드 입력 사이 시차로 실제 티켓이 먼저 소진되면, <b>사용하지 못한 코드는 스마트스토어를 통해 환불 처리</b>됩니다. 모든 구성이 소진되어 판이 종료된 후 사용되지 않은 코드는 <b>판매 채널을 통해 전액 환불</b> 처리됩니다.</p>
      <p><b>사용기한이 지난 경우</b> — ${REFUND_SHORT} <b>전부 미사용</b>이면 ${REFUND_FULL} <b>일부만 사용</b>한 경우 ${REFUND_PART} 이미 배송비를 낸 주문이거나, 환불 후 남은 금액이 무료배송 기준(50,000원) 미만이 되는 경우 배송비 4,000원을 환불에서 제외합니다. 환불은 운영자가 스마트스토어 주문에서 직접 처리합니다.</p>

      <h3>5. 문의</h3>
      <p>네이버 스마트스토어 톡톡 또는 전자우편 <b>pokokuji.kr@gmail.com</b>으로 문의해 주세요. 주문 관련 문의는 주문번호를 함께 알려 주시면 더 빠르게 확인할 수 있습니다.</p>
      <p class="legal-foot">시행일 2026년 12월 14일</p>`
  },
  faq: {
    title: "자주 묻는 질문",
    body: `
      <h3>Q. 라스트상(LAST)은 누가 받나요?</h3>
      <p>스마트스토어 구매 순서나 코드 수령 순서가 아니라, <b>포코코드 사이트에서 실제 마지막 티켓을 완료한 고객</b>에게 증정됩니다.</p>

      <h3>Q. 티켓이 먼저 소진되면 어떻게 되나요?</h3>
      <p>판매 마지막 구간에서 구매와 코드 입력 사이 시차로 실제 티켓이 먼저 소진되면, <b>사용하지 못한 코드는 스마트스토어를 통해 환불 처리</b>됩니다. 주문 내역에서 취소·환불을 요청하시거나 스마트스토어 톡톡으로 알려 주세요.</p>
      <p>또한 모든 구성이 소진되어 판이 종료된 후 사용되지 않은 코드는 <b>판매 채널을 통해 전액 환불</b> 처리됩니다.</p>

      <h3>Q. 뽑은 결과를 다시 볼 수 있나요?</h3>
      <p>네. 홈 상단 <b>「내 뽑기」</b> 메뉴를 누르면 이 기기에서 뽑은 결과를 바로 보여 드리고, 다른 기기에서 뽑았거나 기록이 지워졌다면 <b>사용한 코드를 입력</b>해 다시 확인할 수 있습니다. <b>코드를 다시 입력하면 언제든 내 결과를 볼 수 있으니 코드를 꼭 보관해 주세요.</b> 결과 화면에서 이미지를 다시 저장할 수도 있습니다.</p>

      <h3>Q. 코드 사용기한은 얼마나 되나요?</h3>
      <p>코드는 <b>받은 시점부터 72시간</b> 안에 사용해 주세요. 시리즈의 <b>판매 가능 수량</b>(남은 상품 수량에서 미사용 코드 예약분을 뺀 수)이 <b>10장 이하</b>일 때 발송되는 코드는 <b>24시간</b>입니다. 결제할 때 11장 이상이었더라도 <b>코드 발송 시점</b>의 판매 가능 수량에 따라 24시간이 적용될 수 있습니다.</p>
      <p>기한이 지나면 코드는 <b>중지</b>되고 미사용 회차가 환불됩니다. <b>전부 미사용</b>이면 배송비를 포함한 결제금액 전액이, <b>일부만 사용</b>한 경우 이미 확정된 상품은 정상 출고되어 <b>배송비 4,000원은 유지</b>되고 미사용 회차 금액만 환불됩니다. 이미 배송비를 낸 주문이거나 환불 후 남은 금액이 무료배송 기준(50,000원) 미만이 되는 경우 배송비 4,000원을 환불에서 제외합니다.</p>

      <h3>Q. 여러 명이 동시에 뽑으면 번호는 어떻게 되나요?</h3>
      <p>동시 접속 시 <b>먼저 완료한 분</b>께 해당 번호가 배정되며, <b>이미 완료된 번호</b>는 선택이 불가합니다. 같은 번호를 두 번 뽑을 수는 없습니다.</p>

      <h3>Q. 오배송·파손이면 어떻게 하나요?</h3>
      <p>오배송·파손 확인을 위해 <b>택배 상자 개봉 전부터 촬영한 영상</b>을 함께 보내주시면 빠른 확인에 도움이 됩니다. 영상이 없는 경우에도 상품과 포장 상태를 확인할 수 있는 <b>사진 등 관련 자료</b>로 접수할 수 있습니다. 스마트스토어 톡톡으로 알려 주시면 확인 후 교환·환불해 드립니다.</p>

      <h3>Q. 회원가입이나 개인정보 입력이 필요한가요?</h3>
      <p>아니요. 본 사이트는 <b>교환코드 확인에만</b> 사용되며, 이름·연락처·주소를 직접 입력받지 않아요. 결제는 <b>네이버 스마트스토어에서만</b> 진행되고, 다른 링크로 결제를 요구받으시면 사기이니 주의해 주세요.</p>

      <h3>Q. 교환코드와 제 주문은 어떻게 연결되나요?</h3>
      <p>주문을 확인한 뒤 <b>교환코드</b>를 톡톡 또는 문자로 보내드립니다. 코드를 받았다면 이미 주문과 연결된 상태라, 이 페이지에는 <b>코드만 입력</b>하면 됩니다. 주문번호나 수령인을 따로 입력하지 않습니다.</p>
      <p><b>${ISSUE_UNIT_TXT}</b></p>

      <h3>Q. 배송비는 얼마인가요?</h3>
      <p>오픈 이벤트 기간(~12월 27일)에는 <b>15,000원 이상 구매 시 무료배송</b>이며, 12월 28일부터는 스마트스토어 주문 화면 기준으로 <b>기본 4,000원</b>·<b>50,000원 이상 구매 시 무료</b>로 돌아갑니다. 제주·도서산간은 3,000원이 추가됩니다. 한 주문에서 여러 장을 뽑아도 <b>합배송</b>으로 한 번만 발송됩니다.</p>

      <h3>Q. 배송지는 어디로 오나요?</h3>
      <p>스마트스토어 주문서에 입력한 <b>수령인·배송지</b>로 보내드립니다. 확정된 상품은 <b>국내 보유분 기준 영업일 1~3일 내</b>, <b>일본 직수입 품목 최대 3주(통관 포함)</b> 안에 출고됩니다.</p>

      <h3>Q. 취소·환불은 어떻게 하나요?</h3>
      <p>코드를 쓰기 전에는 스마트스토어 주문에서 취소할 수 있습니다. 티켓을 열어 상품이 확정된 뒤에는 단순 변심 취소·환불이 제한됩니다. 단, 상품 하자·오배송·표시·광고와 다른 경우는 관련 법령(공급받은 날부터 3개월 이내 또는 그 사실을 안 날·알 수 있었던 날부터 30일 이내)에 따라 교환·환불이 가능합니다.</p>

      <h3>Q. 원하는 상품이 안 나오면 환불되나요?</h3>
      <p>포코코드는 남은 구성 수량 비율(확률)에 따라 실물 굿즈가 배정되는 <b>랜덤 상품</b>입니다. 1장만 확인해도 최상위 구성이 나올 수 있고, 10장을 확인해도 모두 하위 구성이 나올 수 있습니다. <b>수량과 관계없이 상위 구성 배정은 보장되지 않으며</b>, 원하는 상품이 나오지 않았다는 이유만으로는 교환·환불이 어렵습니다.</p>

      <h3>Q. 만 19세 미만도 이용할 수 있나요?</h3>
      <p><b>운영정책상 만 19세 이상</b>만 구매·이용할 수 있습니다.</p>

      <p class="legal-foot">더 자세한 내용은 <b>이용안내</b>·<b>이용약관</b>에서 확인해 주세요. 문의는 네이버 스마트스토어 톡톡 또는 전자우편 pokokuji.kr@gmail.com으로 주세요.</p>`
  },
  terms: {
    title: "이용약관",
    body: `
      <h3>제1조 (목적)</h3>
      <p>본 약관은 포코코드(사업자 상호 초연, 이하 "운영자")가 네이버 스마트스토어에서 판매하는 실물 굿즈 교환권(이하 "교환권")에 부여된 교환코드를 본 교환코드 전용 페이지(이하 "페이지")에서 사용하는 조건을 정합니다.</p>

      <h3>제2조 (서비스의 성격)</h3>
      <p>① 이 페이지는 결제 기능이 없습니다. 교환권의 결제·배송·취소·환불은 모두 네이버 스마트스토어 주문 내역에서 처리됩니다.</p>
      <p>② 회원가입은 없습니다. 스마트스토어에서 받은 교환코드를 입력하면 해당 코드에 배정된 횟수만큼 티켓이 열립니다. 여러 개를 구매하신 경우 <b>+ 코드 추가</b> 버튼으로 최대 10개까지 한 번에 입력해 연속으로 뜯으실 수 있습니다.</p>
      <p>③ 티켓 1장에는 실제 실물 상품이 배정되어 있으며, 꽝(미당첨)은 없습니다. 번호는 중복 선택을 막기 위한 자리 번호이며, 상품은 남은 구성 수량 비율에 따라 서버에서 배정됩니다.</p>
      <p>④ 교환코드는 주문 확인 후 네이버 톡톡 또는 문자로 발송됩니다. <b>${ISSUE_UNIT_TXT}</b></p>
      <p>⑤ <b>운영정책상 만 19세 이상만 구매·이용할 수 있습니다.</b> 만 19세 미만이 법정대리인의 동의 없이 결제한 경우 본인 또는 법정대리인이 그 계약을 취소할 수 있습니다.</p>

      <h3>제3조 (교환코드의 사용과 확정)</h3>
      <p>① 교환코드는 코드에 표시된 시리즈에서만 사용할 수 있으며, 코드에 적힌 횟수를 모두 사용하면 종료됩니다.</p>
      <p>② <b>미사용 교환코드는 사용 전까지</b> 스마트스토어 주문에서 취소할 수 있습니다. 일부만 사용한 경우 사용하지 않은 티켓 수량만큼 취소할 수 있습니다. <b>티켓을 열어 상품의 종류·등급이 확정된 뒤에는 단순 변심에 따른 취소·환불이 제한됩니다.</b></p>
      <p>③ <b>상품 하자·오배송·표시·광고와 다른 경우</b>는 관련 법령(「전자상거래 등에서의 소비자보호에 관한 법률」 제17조 제3항 — 공급받은 날부터 <b>3개월 이내</b> 또는 그 사실을 안 날·알 수 있었던 날부터 <b>30일 이내</b>)에 따라 정상적인 교환·환불이 가능합니다. 스마트스토어 톡톡으로 알려 주시면 확인 후 처리해 드립니다.</p>
      <p>④ 시리즈의 준비 수량이 모두 소진되면 남은 코드는 사용할 수 없으며, 이 경우 사용하지 않은 티켓 수량만큼 스마트스토어 주문에서 환불해 드립니다.</p>
      <p>⑤ <b>교환코드의 사용기한</b>은 발급 시점부터 <b>72시간</b>입니다. 발급 시점의 <b>판매 가능 수량</b>(남은 상품 수량에서 미사용 코드 예약분과 이번 발급 수량을 뺀 수)이 <b>10장 이하</b>이면 <b>24시간</b>이 적용되며, 결제 시점이 아니라 <b>코드 발송 시점</b>을 기준으로 합니다. ${REFUND_SHORT} <b>전부 미사용</b>이면 ${REFUND_FULL} <b>일부만 사용</b>한 경우 ${REFUND_PART} 이미 배송비를 낸 주문이거나, 환불 후 남은 금액이 무료배송 기준(50,000원) 미만이 되는 경우 배송비 4,000원을 환불에서 제외합니다.</p>

      <h3>제4조 (마지막 10장 대기열)</h3>
      <p>① 한 시리즈의 잔여 티켓이 <b>10장 이하</b>가 되면 운영자는 해당 시리즈에 순번 대기열을 적용합니다. 잔여 티켓이 11장 이상일 때는 대기열 없이 바로 티켓을 선택할 수 있습니다.</p>
      <p>② 대기열은 교환코드를 확인한 순서대로 배정되며, <b>차례가 된 이용자에게만</b> 번호판이 열립니다. 한 차례의 선택 시간은 <b>2분</b>입니다.</p>
      <p>③ <b>교환코드 1개당 대기열 1자리</b>가 배정됩니다. 같은 교환코드로 여러 기기·브라우저에서 동시에 대기열에 참여할 수 없습니다.</p>
      <p>④ 대기 화면이 <b>5분 이상 응답하지 않으면</b>(브라우저 종료 등) 해당 대기 자리는 만료될 수 있습니다.</p>
      <p>⑤ <b>대기 중에는 교환코드가 소비되지 않습니다.</b> 선택 시간(2분)이 지나 차례가 다음 이용자에게 넘어가도 교환코드는 그대로 유지되며, 다시 대기열에 참여하면 맨 뒤 순번부터 시작합니다.</p>
      <p>⑥ 사용기한이 임박한 때에 대기열에 참여한 경우, 이미 부여된 1순위의 <b>2분</b> 선택 시간은 사용기한과 관계없이 보장됩니다.</p>

      <h3>제5조 (라스트원상)</h3>
      <p>한 박스의 마지막 티켓을 연 분께 라스트원상 1점을 추가로 발송합니다. 지급 기준은 <b>스마트스토어 결제 순서가 아니라 페이지에서의 실제 티켓 사용 순서</b>입니다.</p>

      <h3>제6조 (배송)</h3>
      <p>① 확정된 상품은 <b>국내 보유분 기준 영업일 1~3일 내</b>, <b>일본 직수입 품목 최대 3주(통관 포함)</b> 안에 주문하신 배송지로 발송됩니다. 직수입 품목은 현지 출고·통관 일정에 따라 달라질 수 있습니다.</p>
      <p>② 배송비는 스마트스토어 주문 화면에 표시된 금액이 최종이며, 기본 4,000원·50,000원 이상 구매 시 무료·제주·도서산간 3,000원 추가가 적용됩니다. (오픈 이벤트 기간(~12월 27일)에는 15,000원 이상 구매 시 무료배송이 적용됩니다.)</p>
      <p>③ 배송지는 <b>스마트스토어 주문서에 입력한 수령인·배송지</b>를 기준으로 합니다. 주소 변경은 출고 전까지 스마트스토어 톡톡으로 요청해 주세요.</p>
      <p>④ 한 주문의 상품은 합배송되며, 주문이 다른 상품은 각각 발송됩니다.</p>

      <h3>제7조 (금지행위)</h3>
      <p>타인의 교환코드 사용, 코드의 무단 복제·재판매, 자동화 프로그램을 이용한 비정상적 접근을 금지하며, 적발 시 해당 코드의 사용을 중지할 수 있습니다.</p>

      <h3>제8조 (문의·분쟁)</h3>
      <p>서비스 이용에 관한 문의는 네이버 스마트스토어 톡톡 또는 전자우편(pokokuji.kr@gmail.com)으로 연락해 주세요. 분쟁은 관계 법령 및 소비자분쟁해결기준에 따릅니다.</p>

      <h3>사업자 정보</h3>
      <p class="corp-mini">상호 초연 · 스토어 포코코드 · 대표 조미연 · 사업자등록번호 396-21-01389<br>
      통신판매업 신고 제2026-서울마포-1412호<br>
      서울특별시 마포구 마포대로 73, 에스케이허브그린 17층<br>
      네이버 스마트스토어 톡톡 · 전자우편 pokokuji.kr@gmail.com</p>
      <p class="legal-foot">시행일 2026년 12월 14일</p>`
  },
  privacy: {
    title: "개인정보처리방침",
    body: `
      <p>포코코드(사업자 상호 초연, 이하 "운영자")는 교환코드 전용 페이지(이하 "페이지")에서 비회원으로 교환코드를 사용하는 과정에서 아래와 같이 최소한의 정보만 처리합니다.</p>

      <h3>1. 처리하는 개인정보 항목</h3>
      <p>· 교환코드, 교환코드 사용 일시·횟수·티켓 번호, 당첨 상품 정보<br>
      · 네이버 스마트스토어 주문번호, 구매자 닉네임(배송·문의 대응을 위해 운영자가 입력하는 메모)</p>
      <p>페이지는 결제 정보(카드번호 등)를 받지 않으며, 이름·연락처·주소를 직접 입력받지 않습니다. 배송지는 스마트스토어 주문 정보로만 확인합니다.</p>

      <h3>2. 처리 목적</h3>
      <p>교환코드 확인, 상품 배정 및 중복 사용 방지, 당첨 상품 발송, 주문 문의 대응.</p>

      <h3>3. 보유 및 이용 기간</h3>
      <p>교환코드 사용 기록과 발송 기록은 처리 목적 달성 후에도 전자상거래법에 따른 거래 기록 보존 기간(계약·청약철회 기록 5년, 대금결제 기록 5년, 소비자 불만·분쟁처리 기록 3년) 동안 보관하며, 그 이후에는 지체 없이 파기합니다.</p>

      <h3>4. 제3자 제공</h3>
      <p>운영자는 개인정보를 제3자에게 제공하지 않습니다. 다만 배송을 위해 택배사에 수령인 정보가 전달되는 경우가 있으며, 이는 스마트스토어 주문 처리 범위 안에서 이루어집니다.</p>

      <h3>5. 처리 위탁 및 보관 장소</h3>
      <p>· 데이터 보관: Supabase Inc. (서울 리전 · 대한민국)<br>
      · 페이지 호스팅: GitHub Pages (GitHub Inc. · 미국)<br>
      호스팅 사업자는 페이지 파일만 제공하며, 교환코드 데이터는 서울 리전 데이터베이스에 저장됩니다.</p>

      <h3>6. 정보주체의 권리</h3>
      <p>교환코드 사용 기록의 열람·정정·삭제를 원하시면 네이버 스마트스토어 톡톡 또는 전자우편(pokokuji.kr@gmail.com)으로 요청해 주세요. 요청 시 본인 확인 후 지체 없이 처리합니다.</p>

      <h3>7. 공개되는 정보</h3>
      <p>실시간 당첨 피드에는 <b>티켓 번호·당첨 등급·상품명·시각</b>만 표시되며, 교환코드·주문번호·닉네임은 표시되지 않습니다.</p>

      <h3>8. 쿠키 등 자동 수집</h3>
      <p>페이지는 로그인·광고·추적 쿠키를 사용하지 않습니다. 동의 여부 등 화면 설정값만 이용자의 브라우저(로컬 저장소)에 저장되며 서버로 전송되지 않습니다.</p>

      <h3>9. 아동의 개인정보</h3>
      <p>운영자는 만 14세 미만 아동의 개인정보를 수집하지 않습니다. 교환권은 운영정책상 만 19세 이상만 구매할 수 있습니다.</p>

      <h3>10. 개인정보 보호책임자</h3>
      <p>조미연 · 네이버 스마트스토어 톡톡 · 전자우편 pokokuji.kr@gmail.com · 네이버 스마트스토어 톡톡</p>
      <p class="legal-foot">공고일 2026년 12월 14일 · 시행일 2026년 12월 14일</p>`
  },
  business: {
    title: "사업자 정보",
    body: `
      <p>포코코드는 네이버 스마트스토어 <b>포코코드</b>의 교환코드 전용 페이지입니다. 결제는 스마트스토어에서만 이루어지며, 이 페이지에는 결제 기능이 없습니다.</p>
      <dl class="biz">
        <div><dt>스토어</dt><dd>포코코드 (네이버 스마트스토어)</dd></div>
        <div><dt>사업자 상호</dt><dd>초연</dd></div>
        <div><dt>대표자</dt><dd>조미연</dd></div>
        <div><dt>사업자등록번호</dt><dd>396-21-01389</dd></div>
        <div><dt>통신판매업</dt><dd>제2026-서울마포-1412호</dd></div>
        <div><dt>사업장 주소</dt><dd>서울특별시 마포구 마포대로 73, 에스케이허브그린&nbsp;17층</dd></div>
        <div><dt>고객센터</dt><dd>네이버 스마트스토어 톡톡</dd></div>
        <div><dt>전자우편</dt><dd><a href="mailto:pokokuji.kr@gmail.com">pokokuji.kr@gmail.com</a></dd></div>
      </dl>
      <p>사업자 정보는 스마트스토어 판매자 정보와 동일하게 표시하고 있습니다. 정보가 다르거나 문의가 있으시면 스마트스토어 톡톡 또는 전자우편으로 알려 주세요.</p>
      <p class="legal-foot">최종 확인 2026년 12월 14일</p>`
  }
};

/* 법적 고지 — 큰 항목(h3)마다 접기/펼치기 아코디언 카드 */
const ACC_CHEV = '<svg class="acc-ch" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>';

function accTitle(raw) {
  const t = String(raw || "").replace(/\s+/g, " ").trim();
  let m;
  if ((m = t.match(/^(\d+)\.\s*(.+)$/))) return { num: m[1], text: m[2] };
  if ((m = t.match(/^제(\d+)조\s*[（(]([^)）]+)[)）]\s*(.*)$/))) return { num: m[1] + "조", text: m[2] + (m[3] ? " " + m[3] : "") };
  if ((m = t.match(/^제(\d+)조\s*(.+)$/))) return { num: m[1] + "조", text: m[2] };
  if ((m = t.match(/^Q\.\s*(.+)$/))) return { num: "Q", text: m[1] };
  return { num: "", text: t };
}

function setAcc(item, open) {
  item.dataset.open = open ? "1" : "0";
  const h = item.querySelector(".acc-h");
  if (h) h.setAttribute("aria-expanded", open ? "true" : "false");
}

function renderLegalAccordion(html) {
  const src = document.createElement("div");
  src.innerHTML = html;
  const intro = [], foot = [], secs = [];
  let cur = null;
  [...src.childNodes].forEach(n => {
    if (n.nodeType === 1 && n.tagName === "H3") { cur = { title: n.textContent, nodes: [] }; secs.push(cur); return; }
    if (n.nodeType === 1 && n.classList.contains("legal-foot")) { foot.push(n); return; }
    if (n.nodeType === 3 && !n.textContent.trim()) return;
    (cur ? cur.nodes : intro).push(n);
  });
  const frag = document.createDocumentFragment();
  if (intro.length) {
    const lead = document.createElement("div");
    lead.className = "acc-lead";
    intro.forEach(n => lead.appendChild(n));
    frag.appendChild(lead);
  }
  secs.forEach((s, i) => {
    const item = document.createElement("section");
    item.className = "acc";
    item.dataset.open = i === 0 ? "1" : "0";
    const pid = "accp" + i;
    const h = document.createElement("button");
    h.type = "button";
    h.className = "acc-h";
    h.setAttribute("aria-expanded", i === 0 ? "true" : "false");
    h.setAttribute("aria-controls", pid);
    const meta = accTitle(s.title);
    if (meta.num) {
      const chip = document.createElement("i");
      chip.className = "acc-n";
      chip.textContent = meta.num;
      h.appendChild(chip);
    }
    const tt = document.createElement("span");
    tt.className = "acc-t";
    tt.textContent = meta.text;
    h.appendChild(tt);
    h.insertAdjacentHTML("beforeend", ACC_CHEV);
    const p = document.createElement("div");
    p.className = "acc-p";
    p.id = pid;
    const inner = document.createElement("div");
    inner.className = "acc-in";
    const content = document.createElement("div");
    content.className = "acc-c";
    s.nodes.forEach(n => content.appendChild(n));
    inner.appendChild(content);
    p.appendChild(inner);
    item.append(h, p);
    h.addEventListener("click", () => setAcc(item, item.dataset.open !== "1"));
    frag.appendChild(item);
  });
  if (foot.length) {
    const f = document.createElement("div");
    f.className = "acc-foot";
    foot.forEach(n => f.appendChild(n));
    frag.appendChild(f);
  }
  return frag;
}

function openLegal(kind) {
  const d = LEGAL[kind];
  if (!d) return;
  $("#legalTitle").textContent = d.title;
  const body = $("#legalBody");
  body.innerHTML = "";
  body.appendChild(renderLegalAccordion(d.body));
  openModal($("#legalModal"));
  body.scrollTop = 0;
  const sheet = $("#legalModal .legal-sheet");
  if (sheet) sheet.scrollTop = 0;
}
function closeLegal() {
  closeModal($("#legalModal"));
  /* '자세히 보기'로 이용안내를 보고 닫으면, 미뤄 둔 코드 입력창을 이어서 연다 */
  if (afterNotice) flushAfterNotice();
}

/* ---------------- admin ---------------- */
const ADMIN_KEY = "kujicode.admin.pin";
let adminPin = null;
let adminTab = "draws";
let admSid = null, drawFilter = "all", codeQuery = "";
const ADM_MULTI_COUNTS = [1, 3, 5, 10];     // 코드 1개에 담는 횟수 (DB 허용값)
const ADM_QTY_COUNTS = [1, 2, 3, 5, 10];    // 1장 = 1코드로 한 번에 발급할 장수
const ADM_QTY_MAX = 50;
let admMode = "one";                        // one: 1장 = 1코드 · multi: 코드 1개에 여러 회
let admCount = 3;                           // multi 모드 횟수
let admQty = 1;                             // one 모드 장수
let lastIssued = null;                      // { mode, codes[], sid, tickets, buyer, order, expiresAt, hours }
let adminBusy = false;
let admSeriesInfo = [];                     // ck_admin_stats 의 series — 발급 가능 수량 안내용
/* 주문 · 자동발송 탭 (2026-12-17 · 7단계) */
let orderFilter = "all", orderQuery = "";
let orderData = { rows: [], counts: {} };
let orderSettings = {}, orderMaps = [];
let ordBusy = false;

function adminPinLoad() { try { return sessionStorage.getItem(ADMIN_KEY) || null; } catch (e) { return null; } }
function adminPinSave(p) { try { sessionStorage.setItem(ADMIN_KEY, p); } catch (e) {} }
function adminPinClear() { try { sessionStorage.removeItem(ADMIN_KEY); } catch (e) {} }

/* PIN 실패 제한 버킷 키 — 이 브라우저 세션을 구분하는 무작위 값(비밀 아님).
   서버는 이 값(없으면 IP) 별로 실패 횟수를 세어, 남의 오타로 관리자 전체가 잠기지 않게 한다. */
const ADMIN_CID_KEY = "kujicode.admin.cid";
function adminClientId() {
  try {
    let v = sessionStorage.getItem(ADMIN_CID_KEY);
    if (!v) {
      v = (window.crypto && crypto.randomUUID) ? crypto.randomUUID()
        : "c" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
      sessionStorage.setItem(ADMIN_CID_KEY, v);
    }
    return v;
  } catch (e) {
    return "c" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
  }
}

async function adminCall(fn, args) {
  /* p_client 는 PIN·코드·개인정보가 아닌 세션 식별자만 보낸다 (로그에도 남기지 않는다) */
  const res = await rpc(fn, { p_pin: adminPin, p_client: adminClientId(), ...args });
  if (res && res.ok === false && res.reason === "bad_pin") {
    adminPinClear();
    adminPin = null;
    throw new Error("bad_pin");
  }
  return res;
}

async function bootAdmin() {
  showScreen("admin");
  $("#adminPanel").hidden = true;

  const pin = adminPinLoad();
  if (pin) {
    adminPin = pin;
    const ok = await tryEnter();
    if (!ok) $("#adminGate").hidden = false;
  }

  const enter = async () => {
    const v = $("#adminPw").value.trim();
    if (!v) { toast("비밀번호를 입력해 주세요"); return; }
    adminPin = v;
    const ok = await tryEnter();
    if (!ok) { toast("비밀번호가 맞지 않아요"); $("#adminPw").select(); }
  };
  $("#btnGate").addEventListener("click", enter);
  $("#adminPw").addEventListener("keydown", e => { if (e.key === "Enter") enter(); });

  $("#btnIssue").addEventListener("click", issueCode);
  $("#admMode").addEventListener("click", e => {
    const b = e.target.closest(".mode");
    if (!b) return;
    admMode = b.dataset.mode;
    renderAdmPickers();
  });
  $("#admQty").addEventListener("input", e => {
    const raw = e.target.value.replace(/[^0-9]/g, "").slice(0, 2);
    e.target.value = raw;
    const n = Number(raw);
    admQty = n >= 1 ? Math.min(ADM_QTY_MAX, n) : 1;
    $$("#admCount .pick").forEach(b => b.classList.toggle("on", Number(b.dataset.n) === (n >= 1 ? admQty : -1)));
    $("#btnIssue").textContent = issuePlanText();
  });
  $("#admQty").addEventListener("blur", () => {
    if (!$("#admQty").value) { admQty = 1; renderAdmPickers(); }
  });
  $("#btnCopyCode").addEventListener("click", () => {
    if (!lastIssued) return;
    const codes = lastIssued.codes || [];
    if (lastIssued.mode === "one" && codes.length > 1) copyText(codes.join("\n"), `코드 ${codes.length}개를 복사했어요`);
    else copyText(codes[0] || "", "코드를 복사했어요");
  });
  $("#btnCopyUrls").addEventListener("click", () => {
    if (!lastIssued) return;
    const n = (lastIssued.codes || []).length;
    copyText(urlListText(lastIssued), n > 1 ? `URL 링크 ${n}개를 복사했어요` : "URL 링크를 복사했어요");
  });
  $("#btnCopyMsg").addEventListener("click", () => {
    if (!lastIssued) return;
    const n = (lastIssued.codes || []).length;
    copyText(msgText(lastIssued), n > 1 ? `톡톡 문구(링크 ${n}개)를 복사했어요` : "톡톡 문구를 복사했어요");
  });

  $("#drawFilters").addEventListener("click", e => {
    const b = e.target.closest(".filter");
    if (!b) return;
    drawFilter = b.dataset.f;
    renderDraws();
  });
  $("#adminTabs").addEventListener("click", e => {
    const b = e.target.closest(".atab");
    if (!b) return;
    adminTab = b.dataset.tab;
    $$("#adminTabs .atab").forEach(x => x.classList.toggle("on", x.dataset.tab === adminTab));
    $("#panelDraws").hidden = adminTab !== "draws";
    $("#panelCodes").hidden = adminTab !== "codes";
    $("#panelExpiry").hidden = adminTab !== "expiry";
    $("#panelOrders").hidden = adminTab !== "orders";
    if (adminTab === "codes") loadCodes();
    if (adminTab === "expiry") { loadExpiry(); renderStats(); }
    if (adminTab === "orders") loadOrders();
  });
  $("#btnCodeSearch").addEventListener("click", () => { codeQuery = $("#codeQ").value.trim(); loadCodes(); });
  $("#codeQ").addEventListener("keydown", e => { if (e.key === "Enter") { codeQuery = $("#codeQ").value.trim(); loadCodes(); } });
  $("#drawList").addEventListener("click", onDrawListClick);
  $("#panelExpiry").addEventListener("click", onExpiryClick);
  /* 주문 · 자동발송 탭 (추가 전용 — 기존 탭 동작과 무관) */
  if ($("#panelOrders")) {
    $("#orderFilters").addEventListener("click", e => {
      const b = e.target.closest(".filter");
      if (!b) return;
      orderFilter = b.dataset.f;
      loadOrders();
    });
    $("#btnOrderSearch").addEventListener("click", () => { orderQuery = $("#orderQ").value.trim(); loadOrders(); });
    $("#orderQ").addEventListener("keydown", e => { if (e.key === "Enter") { orderQuery = $("#orderQ").value.trim(); loadOrders(); } });
    $("#orderList").addEventListener("click", onOrderListClick);
    $("#ordAutoBox").addEventListener("click", onOrderAutoClick);
    $("#btnSaveOrderSettings").addEventListener("click", saveOrderSettings);
    $("#btnSaveOrderMap").addEventListener("click", saveOrderMap);
    $("#ordMapList").addEventListener("click", onOrderMapListClick);
  }
}

async function tryEnter() {
  try {
    const res = await rpc("ck_admin_login", { p_pin: adminPin });
    if (!res || !res.ok) return false;
    adminPinSave(adminPin);
    $("#adminGate").hidden = true;
    $("#adminPanel").hidden = false;
    await loadSeries();
    if (!admSid && state.series.length) admSid = state.series[0].id;
    renderAdmin();
    return true;
  } catch (e) {
    toast(errText(e));
    return false;
  }
}

async function renderAdmin() {
  await Promise.all([renderStats(), renderAdmPickers(), renderDraws()]);
  if (adminTab === "codes") loadCodes();
  if (adminTab === "expiry") loadExpiry();
  if (adminTab === "orders") loadOrders();
}

async function renderStats() {
  try {
    const s = await adminCall("ck_admin_stats", {});
    admSeriesInfo = Array.isArray(s.series) ? s.series : [];
    const soon = Number(s.expiring_soon) || 0;
    const pend = Number(s.expired_pending) || 0;
    $("#admStats").innerHTML = `
      <div class="stat"><b>${s.issued_week}</b><span>이번 주 발급</span></div>
      <div class="stat hot"><b>${s.draws_today}</b><span>오늘 당첨</span></div>
      <div class="stat"><b>${s.ship_pending}</b><span>발송 전</span></div>
      <div class="stat${soon ? " warn" : ""}"><b>${soon}</b><span>곧 만료</span></div>
      <div class="stat${pend ? " urgent" : ""}"><b>${pend}</b><span>만료·환불 대기</span></div>`;
    const ct = $("#expiryCt");
    if (ct) { ct.textContent = pend ? String(pend) : ""; ct.hidden = !pend; }
    renderAdmAvail();
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
  }
}

/* 선택한 시리즈의 발급 가능 잔여 수량 — 남은 티켓에서 미사용 코드 예약분을 뺀 값 */
function renderAdmAvail() {
  const el = $("#admAvail");
  if (!el) return;
  const info = admSeriesInfo.find(x => x.id === admSid);
  if (!info) { el.hidden = true; el.innerHTML = ""; return; }
  el.hidden = false;
  el.innerHTML = `<b>발급 가능 ${fmt(info.available)}장</b>`
    + `<span>남은 티켓 ${fmt(info.remaining)} · 미사용 코드 예약 ${fmt(info.reserved)}</span>`;
  el.classList.toggle("none", Number(info.available) <= 0);
}

function renderAdmPickers() {
  $("#admSeries").innerHTML = state.series.map(s => `
    <button class="pick${s.id === admSid ? " on" : ""}" data-sid="${esc(s.id)}" type="button">
      <img src="${esc(s.cover)}" alt=""><span><i>${s.vol}탄</i>${esc(s.short)}</span>
    </button>`).join("") || `<div class="empty">시리즈를 불러오지 못했어요.</div>`;
  $$("#admSeries .pick").forEach(b => b.addEventListener("click", () => { admSid = b.dataset.sid; renderAdmPickers(); }));

  const one = admMode === "one";
  $$("#admMode .mode").forEach(b => {
    const on = b.dataset.mode === admMode;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  });

  $("#admCountLabel").textContent = one ? "장수" : "횟수";
  const nums = one ? ADM_QTY_COUNTS : ADM_MULTI_COUNTS;
  const cur = one ? admQty : admCount;
  $("#admCount").innerHTML = nums.map(n => `
    <button class="pick odd${n === cur ? " on" : ""}" data-n="${n}" type="button"><b>${n}</b>${one ? "장" : "회"}</button>`).join("");
  $$("#admCount .pick").forEach(b => b.addEventListener("click", () => {
    const n = Number(b.dataset.n);
    if (one) { admQty = n; $("#admQty").value = ""; }
    else admCount = n;
    renderAdmPickers();
  }));

  $("#admQtyRow").hidden = !one;
  const qtyEl = $("#admQty");
  if (document.activeElement !== qtyEl) qtyEl.value = one && !nums.includes(admQty) ? String(admQty) : "";

  $("#btnIssue").textContent = issuePlanText();

  renderAdmAvail();
  if (lastIssued) renderIssued();
}

function issuePlanText() {
  if (admMode === "one") return admQty > 1 ? `${admQty}장 → 코드 ${admQty}개 발급` : "1장 교환코드 발급";
  return `교환코드 발급 · ${admCount}회`;
}

async function renderDraws() {
  try {
    const res = await adminCall("ck_admin_draws", { p_filter: drawFilter });
    const rows = res.rows || [];
    const pending = rows.filter(r => r.ship_status !== "shipped").length;
    $("#drawCount").textContent = drawFilter === "all" ? `${pending}건 발송 전` : `${rows.length}건`;
    $$("#drawFilters .filter").forEach(b => b.classList.toggle("on", b.dataset.f === drawFilter));

    if (!rows.length) {
      $("#drawList").innerHTML = `<div class="empty">해당하는 당첨 내역이 없습니다.</div>`;
      return;
    }
    $("#drawList").innerHTML = rows.map(d => {
      const label = d.grade === "last" ? "LAST" : d.grade;
      const shipped = d.ship_status === "shipped";
      return `<div class="drawitem" data-id="${d.id}">
        <img class="lthumb" src="${esc(d.prize_img || "assets/pk-card-back.webp")}" alt="" loading="lazy">
        <div class="d-mid">
          <div class="d-top">
            <span class="gbadge${d.grade === "last" ? " last" : ""}">${esc(label)}</span>
            <b>${esc(d.prize_name)}</b>
          </div>
          <div class="d-sub"><span><code>${esc(d.code)}</code> · No.${d.ticket_no || "—"} · ${esc(d.buyer_name || "메모 없음")}</span><span>${esc(d.shop_order_no || "주문번호 없음")} · ${timeLabel(d.drawn_at)}</span></div>
        </div>
        <button class="shipbtn${shipped ? " done" : ""}" data-ship="${d.id}" data-to="${shipped ? "false" : "true"}" type="button">${shipped ? "발송 완료" : "발송 전"}</button>
      </div>`;
    }).join("");
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else $("#drawList").innerHTML = `<div class="empty">${esc(errText(e))}</div>`;
  }
}

async function onDrawListClick(e) {
  const b = e.target.closest(".shipbtn");
  if (!b) return;
  if (adminBusy) return;
  adminBusy = true;
  const ship = b.dataset.to === "true";
  b.disabled = true;
  try {
    await adminCall("ck_admin_set_ship", { p_draw: b.dataset.ship, p_shipped: ship });
    toast(ship ? "발송 완료로 바꿨어요" : "발송 전으로 되돌렸어요");
    await renderDraws();
    renderStats();
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else toast(errText(e));
    b.disabled = false;
  } finally {
    adminBusy = false;
  }
}

async function issueCode() {
  if (!admSid) { toast("시리즈를 선택해 주세요"); return; }
  const btn = $("#btnIssue");
  if (btn.disabled) return;

  const one = admMode === "one";
  const qty = one ? Math.max(1, Math.min(ADM_QTY_MAX, admQty)) : 1;
  const tickets = one ? 1 : admCount;
  const buyer = $("#admBuyer").value.trim();
  const order = $("#admOrder").value.trim();

  /* 발급 전에 화면에서 한 번 더 막는다 (서버도 ck_admin_issue 에서 같은 기준으로 검사한다) */
  const info = admSeriesInfo.find(x => x.id === admSid);
  const need = qty * tickets;
  if (info && need > Number(info.available)) {
    toast(`발급 가능 수량을 넘었어요 · 지금 ${fmt(info.available)}장까지 발급할 수 있어요`);
    return;
  }

  btn.disabled = true;
  btn.textContent = "발급 중…";
  try {
    const res = await adminCall("ck_admin_issue", {
      p_series: admSid, p_tickets: tickets, p_buyer: buyer, p_order: order, p_count: qty
    });
    if (!res || !res.ok) {
      if (res && res.reason === "over_capacity") {
        throw new Error(`over_capacity:${res.available}`);
      }
      throw new Error("issue_failed");
    }
    const codes = Array.isArray(res.codes) ? res.codes : [res.code];
    lastIssued = { mode: one ? "one" : "multi", codes, sid: admSid, tickets, buyer, order,
                   expiresAt: res.expires_at || null, hours: Number(res.expires_hours) || 0 };
    $("#admBuyer").value = "";
    $("#admOrder").value = "";
    renderIssued();
    $("#issued").scrollIntoView({ behavior: "smooth", block: "nearest" });
    toast(codes.length > 1
      ? `1장짜리 코드 ${codes.length}개를 발급했어요 · 사용기한 ${lastIssued.hours}시간`
      : `교환코드를 발급했어요 · 사용기한 ${lastIssued.hours}시간`);
    renderStats();
  } catch (e) {
    if (String(e.message) === "bad_pin") { onBadPin(); }
    else if (String(e.message).startsWith("over_capacity:")) {
      const left = String(e.message).split(":")[1];
      toast(`발급 가능 수량을 넘었어요 · 지금 ${fmt(left)}장까지 발급할 수 있어요`);
      renderStats();
    } else {
      toast(errText(e));
    }
  } finally {
    btn.disabled = false;
    btn.textContent = issuePlanText();
  }
}

function urlFor(code) { return CONFIG.appUrl + "#code=" + encodeURIComponent(code); }

function urlListText(rec) {
  const codes = rec.codes || [];
  if (codes.length === 1) return urlFor(codes[0]);
  return codes.map((c, i) => `${i + 1}. ${urlFor(c)}`).join("\n");
}

function msgText(rec) {
  const s = seriesOf(rec.sid);
  const vol = s ? s.vol : "";
  const short = s ? s.short : "";
  const codes = rec.codes || [];
  /* 사용기한 — 발급 응답의 expires_at 을 KST 날짜·시각으로 그대로 넣는다 */
  const exp = rec.expiresAt
    ? `\n사용기한  ${fmtExpiry(rec.expiresAt)}까지` + (rec.hours ? ` (${rec.hours}시간${rec.hours === 24 ? " · 판매 가능 수량 10장 이하 구간" : ""})` : "")
    : "";
  const foot = `\n\n번호를 골라 티켓을 뜯으면 당첨 상품이 바로 확정되고,\n뽑은 상품은 국내 보유분은 ${CONFIG.shipDays} 내, 일본 직수입 품목은 최대 3주(통관 포함) 안에 출고됩니다.`;

  if (rec.mode === "one") {
    const many = codes.length > 1;
    const head = `[${CONFIG.operator}] 교환코드${many ? " " + codes.length + "개" : ""}가 도착했어요\n\n`
      + `${vol}탄 ${short} · 1장 = 1코드${many ? ` (${codes.length}개)` : ""}` + exp
      + `\n${ISSUE_UNIT_TXT}`
      + `\n\n아래 주소를 열면 코드가 자동으로 입력됩니다.\n\n`
      + (many ? urlListText(rec) : "▶ " + urlFor(codes[0] || ""))
      /* 여러 장일 때는 안내문 전체를 붙여넣어 한 번에 뽑는 길을 같이 적어 준다 */
      + (many ? `\n\n💡 한 번에 뽑고 싶으시다면 이 메시지 전체를 복사한 뒤 ${CONFIG.appUrl.replace(/\/$/, "")} 에서 [코드 입력하기] → [전체 메시지 붙여넣기]를 눌러 주세요.` : "");
    return head + foot;
  }

  const code = codes[0] || "";
  return `[${CONFIG.operator}] 교환코드가 도착했어요\n\n${vol}탄 ${short} · ${rec.tickets}회\n코드  ${code}` + exp
    + `\n\n아래 주소를 열면 코드가 자동으로 입력됩니다.\n▶ ${urlFor(code)}` + foot;
}

function renderIssued() {
  const el = $("#issued");
  if (!lastIssued) { el.hidden = true; return; }
  el.hidden = false;

  const s = seriesOf(lastIssued.sid);
  const codes = lastIssued.codes || [];
  const one = lastIssued.mode === "one";
  const many = one && codes.length > 1;

  $("#issuedTitle").textContent = many ? `발급 완료 · ${codes.length}장` : "발급 완료";
  $("#issuedMeta").textContent = (s ? `${s.vol}탄 ${s.short} · ` : "") + (one ? "1장 = 1코드" : `${lastIssued.tickets}회`)
    + (lastIssued.expiresAt ? ` · 사용기한 ${fmtExpiry(lastIssued.expiresAt)} (${lastIssued.hours}시간)` : "");

  const codeEl = $("#issuedCode");
  codeEl.hidden = many;
  codeEl.textContent = codes[0] || "—";

  const list = $("#issuedList");
  list.hidden = !many;
  if (many) {
    list.innerHTML = codes.map((c, i) => `
      <div class="issued-row">
        <span class="ix">${i + 1}</span>
        <code>${esc(c)}</code>
        <button class="mini-btn" data-copyurl="${esc(c)}" type="button">복사</button>
      </div>`).join("");
    $$("#issuedList [data-copyurl]").forEach(b => b.addEventListener("click", () => copyText(urlFor(b.dataset.copyurl), "링크를 복사했어요")));
  }

  $("#btnCopyUrlsTx").textContent = codes.length > 1 ? `URL 링크 ${codes.length}개 한 번에 복사` : "URL 링크 복사";
  $("#btnCopyCodeTx").textContent = many ? "코드만 복사" : "코드 복사";
  $("#issuedMsg").textContent = msgText(lastIssued);
}

async function loadCodes() {
  const wrap = $("#codeList");
  wrap.innerHTML = `<div class="empty">불러오는 중…</div>`;
  try {
    const res = await adminCall("ck_admin_codes", { p_q: codeQuery || null });
    const rows = res.rows || [];
    if (!rows.length) {
      wrap.innerHTML = `<div class="empty">${codeQuery ? "검색 결과가 없습니다." : "발급된 코드가 없습니다."}</div>`;
      return;
    }
    wrap.innerHTML = rows.map(c => {
      const done = c.used >= c.tickets;
      const exp = c.expires_at
        ? `<span class="expchip${c.expired ? " over" : ""}">${c.expired ? "만료" : "~" + fmtExpiry(c.expires_at)}</span>`
        : "";
      return `<div class="drawitem codeitem">
        <div class="d-mid">
          <div class="d-top"><code class="ccode">${esc(c.code)}</code><b class="cuse${done ? " done" : ""}">${c.used}/${c.tickets}회</b>${exp}</div>
          <div class="d-sub"><span>${c.series_vol}탄 ${esc(c.series_short)} · ${esc(c.buyer_name || "메모 없음")}</span><span>${esc(c.shop_order_no || "주문번호 없음")} · ${timeLabel(c.created_at)}</span></div>
        </div>
        <div class="rowbtns">
          <button class="mini-btn tiny" data-copy="${esc(c.code)}" type="button">코드</button>
          <button class="mini-btn tiny" data-copyurl="${esc(c.code)}" type="button">URL</button>
        </div>
      </div>`;
    }).join("");
    $$("#codeList [data-copy]").forEach(b => b.addEventListener("click", () => copyText(b.dataset.copy, "코드를 복사했어요")));
    $$("#codeList [data-copyurl]").forEach(b => b.addEventListener("click", () => copyText(urlFor(b.dataset.copyurl), "URL 링크를 복사했어요")));
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else wrap.innerHTML = `<div class="empty">${esc(errText(e))}</div>`;
  }
}

/* ---------------- 관리자 — 곧 만료 / 만료·환불 대기 ---------------- */
async function loadExpiry() {
  const soonEl = $("#soonList"), pendEl = $("#pendList"), refEl = $("#refundList");
  if (!soonEl || !pendEl || !refEl) return;
  [soonEl, pendEl, refEl].forEach(el => { el.innerHTML = `<div class="empty">불러오는 중…</div>`; });
  try {
    const res = await adminCall("ck_admin_expiring", {});
    const soon = res.soon || [];
    const pend = res.expired_pending || [];
    const refd = res.refunded || [];
    $("#soonCt").textContent = `${soon.length}건`;
    $("#pendCt").textContent = `${pend.length}건`;
    $("#refundCt").textContent = `${refd.length}건`;
    const ct = $("#expiryCt");
    if (ct) { ct.textContent = pend.length ? String(pend.length) : ""; ct.hidden = !pend.length; }
    soonEl.innerHTML = soon.length
      ? soon.map(c => expiryRow(c, "soon")).join("")
      : `<div class="empty">24시간 안에 만료되는 코드가 없어요.</div>`;
    pendEl.innerHTML = pend.length
      ? pend.map(c => expiryRow(c, "pending")).join("")
      : `<div class="empty">만료·환불 대기 코드가 없어요.</div>`;
    refEl.innerHTML = refd.length
      ? refd.map(c => expiryRow(c, "refunded")).join("")
      : `<div class="empty">환불 완료로 체크한 코드가 없어요.</div>`;

    /* 네이버(스마트스토어) 재고로 되돌릴 수량 — 환불 대상 회차의 합 */
    const stockEl = $("#admStock");
    if (stockEl) {
      const pendN = pend.reduce((a, c) => a + (Number(c.refundable_count) || 0), 0);
      stockEl.hidden = !pend.length;
      stockEl.innerHTML = pend.length
        ? `<b>네이버 재고 +${fmt(pendN)}</b> 복구 대상<span>환불 대상 ${fmt(pendN)}회 · 코드 ${pend.length}건</span>`
        : "";
    }
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else [soonEl, pendEl, refEl].forEach(el => { el.innerHTML = `<div class="empty">${esc(errText(e))}</div>`; });
  }
}

function expiryRow(c, kind) {
  const left = Number(c.refundable_count) || 0;
  const when = c.expires_at ? fmtExpiry(c.expires_at) : "—";
  const sub = kind === "soon"
    ? `사용기한 ${when} · ${remainText(c.expires_at)}`
    : (kind === "refunded"
        ? `사용기한 ${when} · 환불 완료 ${c.refund_done_at ? timeLabel(c.refund_done_at) : ""}`
        : `사용기한 ${when} · 기한 지남`);
  const badge = kind === "soon"
    ? `<span class="expbadge">환불 대상 ${left}회</span>`
    : `<span class="expbadge stock">환불 대상 ${left}회 → 네이버 재고 +${left} 복구</span>`;
  const btn = kind === "soon"
    ? ""
    : (kind === "refunded"
        ? `<button class="shipbtn done" data-refund="${esc(c.code)}" data-to="false" type="button" title="관리 상태만 되돌리기(실제 환불과 무관)">표시 취소</button>`
        : `<button class="shipbtn refund" data-refund="${esc(c.code)}" data-to="true" type="button" title="스마트스토어에서 실제 환불을 마친 뒤 누르세요. 관리 상태만 바뀝니다.">스마트스토어 환불 처리 완료 표시</button>`);
  return `<div class="drawitem expiry-item">
    <div class="d-mid">
      <div class="d-top"><code class="ccode">${esc(c.code)}</code><b class="cuse">${c.used}/${c.tickets}회</b></div>
      <div class="d-sub"><span>${c.series_vol}탄 ${esc(c.series_short)} · ${esc(c.buyer_name || "메모 없음")}</span><span>${esc(c.shop_order_no || "주문번호 없음")} · ${sub}</span></div>
    </div>
    <div class="exp-foot">${badge}${btn}</div>
  </div>`;
}

async function onExpiryClick(e) {
  const b = e.target.closest("[data-refund]");
  if (!b || adminBusy) return;
  const done = b.dataset.to === "true";
  /* 실제 환불은 스마트스토어에서 해야 한다 — 이 버튼은 관리 상태만 바꾼다 */
  if (done) {
    const ok = window.confirm(
      "스마트스토어에서 실제 환불을 마치셨나요?\n\n"
      + "이 버튼은 실제 환불이 아닌 관리 상태만 '환불 처리 완료'로 바꿉니다."
    );
    if (!ok) return;
  }
  adminBusy = true;
  b.disabled = true;
  try {
    const res = await adminCall("ck_admin_set_refund", { p_code: b.dataset.refund, p_done: done });
    if (!res || !res.ok) throw new Error((res && res.reason) || "refund_failed");
    toast(done ? "스마트스토어 환불 처리 완료로 표시했어요" : "환불 처리 완료 표시를 취소했어요");
    await loadExpiry();
    renderStats();
  } catch (err) {
    if (String(err.message) === "bad_pin") onBadPin();
    else toast(errText(err));
    b.disabled = false;
  } finally {
    adminBusy = false;
  }
}

/* ---------------- 관리자 — 주문 · 자동발송 (2026-12-17 · 7단계) ---------------- */
const ORDER_STATUS_LABEL = {
  pending_issue: "발급 전", issued: "발급됨", send_pending: "승인 대기",
  sent: "발송 완료", send_failed: "발송 실패", cancelled: "취소", needs_review: "검토 필요"
};
const ORDER_REASON_LABEL = {
  no_mapping: "상품 매핑 없음", over_capacity: "재고 부족", bad_combo: "조합 불가",
  bad_quantity: "수량 없음", too_many_codes: "코드 50장 초과", issue_failed: "발급 오류",
  used_code_cancel: "사용된 코드가 있는 취소", partial_claim: "부분 취소",
  no_phone: "수신번호 없음"
};
const ORDER_RESEND_ERR = {
  no_phone: "수신번호가 없어 재발송할 수 없어요",
  no_codes: "발급된 코드가 없어요",
  cancelled: "취소된 주문은 재발송할 수 없어요",
  revoked: "무효화된 코드는 재발송할 수 없어요",
  not_found: "주문을 찾지 못했어요"
};

function ordIsOn() { return String(orderSettings.auto_send_enabled || "").toLowerCase() === "true"; }

async function loadOrders() {
  const wrap = $("#orderList");
  if (!wrap) return;
  if (!orderData.rows.length) wrap.innerHTML = `<div class="empty">불러오는 중…</div>`;
  try {
    const [res, st, mp] = await Promise.all([
      adminCall("ck_admin_orders", { p_filter: orderFilter, p_q: orderQuery || null }),
      adminCall("ck_admin_order_settings", {}),
      adminCall("ck_admin_product_map", { p_action: "list" })
    ]);
    if (res && res.ok === false) {
      wrap.innerHTML = `<div class="empty">${esc("주문 목록을 불러오지 못했어요 (" + (res.reason || "error") + ")")}</div>`;
      return;
    }
    orderData = { rows: (res && res.rows) || [], counts: (res && res.counts) || {} };
    orderSettings = (st && st.settings) || {};
    orderMaps = (mp && mp.rows) || [];
    renderOrderStatus();
    renderOrderFilters();
    renderOrderList();
    renderOrderSettings();
    renderOrderMap();
    const ct = $("#ordersCt");
    if (ct) {
      const n = (Number(orderData.counts.needs_review) || 0) + (Number(orderData.counts.send_failed) || 0);
      ct.textContent = n ? String(n) : "";
      ct.hidden = !n;
    }
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else wrap.innerHTML = `<div class="empty">${esc(errText(e))}</div>`;
  }
}

function renderOrderStatus() {
  const on = ordIsOn();
  const mode = String(orderSettings.webhook_mode || "shadow").toLowerCase() || "shadow";
  const badge = $("#ordAutoBadge");
  if (badge) {
    badge.textContent = on ? "자동발송 ON" : "자동발송 OFF";
    badge.className = "ord-auto-badge" + (on ? " on" : "");
  }
  const wm = $("#ordWebhookMode");
  if (wm) wm.textContent = mode;
  const wbtn = $("#btnWebhookMode");
  if (wbtn) wbtn.textContent = mode === "live" ? "shadow 로 전환" : "live 로 전환";
  const toggle = $("#btnAutoToggle");
  if (toggle) toggle.textContent = on ? "자동발송 끄기" : "자동발송 켜기";
  const list = String(orderSettings.auto_send_series || "").split(",").map(s => s.trim()).filter(Boolean);
  const chips = [`<button class="ord-chip${list.length ? "" : " on"}" data-ordact="series" data-sid="" type="button">전체</button>`]
    .concat(state.series.map(s => `<button class="ord-chip${list.includes(s.id) ? " on" : ""}" data-ordact="series" data-sid="${esc(s.id)}" type="button">${s.vol}탄 ${esc(s.short)}</button>`));
  const box = $("#ordSeriesChips");
  if (box) box.innerHTML = chips.join("");
}

function orderStatusLabel(s) { return ORDER_STATUS_LABEL[s] || s || "—"; }

function renderOrderFilters() {
  $$("#orderFilters .filter").forEach(b => b.classList.toggle("on", b.dataset.f === orderFilter));
  const c = orderData.counts || {};
  const btn = $(`#orderFilters .filter[data-f="${orderFilter}"]`);
  const label = btn ? btn.textContent : orderFilter;
  const cnt = Number(c[orderFilter]) || 0;
  const oc = $("#orderCount");
  if (oc) oc.textContent = `${label} ${fmt(cnt)}건 · 표시 ${orderData.rows.length}건`;
}

function renderOrderList() {
  const wrap = $("#orderList");
  if (!wrap) return;
  const rows = orderData.rows || [];
  if (!rows.length) {
    wrap.innerHTML = `<div class="empty">${orderQuery || orderFilter !== "all" ? "조건에 맞는 주문이 없습니다." : "아직 수신된 주문이 없습니다. 웹훅이 들어오면 여기에 표시됩니다."}</div>`;
    return;
  }
  wrap.innerHTML = rows.map(o => {
    const st = o.fulfillment_status || "pending_issue";
    const s = seriesOf(o.series_id);
    const seriesTxt = s ? `${s.vol}탄 ${esc(s.short)}` : (o.series_id ? esc(o.series_id) : "시리즈 미정");
    const codes = Array.isArray(o.codes) ? o.codes : [];
    const logs = Array.isArray(o.logs) ? o.logs : [];
    const codeHtml = codes.length
      ? `<div class="ord-line">${codes.map(c => `<code>${esc(c.code)}</code><span>${c.used}/${c.tickets}회${c.revoked ? " · 무효" : ""}</span>`).join(" ")}`
        + (codes[0] && codes[0].expires_at ? `<span>기한 ${esc(fmtExpiry(codes[0].expires_at))}</span>` : "") + `</div>`
      : "";
    const logHtml = (logs.length || o.outbox_status)
      ? `<div class="ord-line">`
        + (o.outbox_status ? `<span class="ord-log">아웃박스 ${esc(o.outbox_kind || "")} · ${esc(o.outbox_status)}${Number(o.outbox_attempts) ? ` · 시도 ${o.outbox_attempts}회` : ""}${o.outbox_next_retry_at && o.outbox_status === "pending" ? ` · 다음 ${esc(timeLabel(o.outbox_next_retry_at))}` : ""}</span>` : "")
        + logs.slice(0, 3).map(l => `<span class="ord-log">${esc(l.dedupe_key === "auto" ? "자동" : l.dedupe_key)} ${esc(l.status)} · 시도 ${l.attempt_count || 0}회${l.error_code ? ` · ${esc(l.error_code)}` : ""}${l.error_message ? ` · ${esc(String(l.error_message).slice(0, 80))}` : ""} · ${esc(timeLabel(l.updated_at || l.created_at))}</span>`).join("")
        + `</div>`
      : "";
    const errHtml = (o.needs_review_reason || o.last_error)
      ? `<div class="ord-line"><span class="ord-err">${esc(ORDER_REASON_LABEL[o.needs_review_reason] || o.needs_review_reason || "오류")}${o.last_error ? " · " + esc(String(o.last_error).slice(0, 140)) : ""}</span></div>`
      : "";
    const meta = [
      `주문 ${esc(o.product_order_id)}` + (o.order_id ? ` · 주문번호 ${esc(o.order_id)}` : ""),
      o.phone_masked ? `전화 ${esc(o.phone_masked)}` : (o.phone_purged ? "전화 파기됨" : "전화 없음"),
      esc(timeLabel(o.created_at))
    ].join(" · ");
    const btns = [];
    if (o.can_resend) btns.push(`<button class="mini-btn tiny" data-resend="${esc(o.product_order_id)}" type="button">재발송</button>`);
    if (codes.length) btns.push(`<button class="mini-btn tiny" data-copyordermsg="${esc(o.product_order_id)}" type="button">톡톡 문구</button>`);
    return `<div class="drawitem ord-item">
      <div class="d-mid">
        <div class="d-top">
          <span class="ordstat ${esc(st)}">${esc(orderStatusLabel(st))}</span>
          <b>${seriesTxt}</b>
          <span class="ordqty">${o.quantity == null ? "—" : esc(o.quantity) + "개"} · 총 ${esc(o.total_draws || 0)}회</span>
        </div>
        <div class="d-sub"><span>${meta}</span></div>
        ${codeHtml}${logHtml}${errHtml}
      </div>
      ${btns.length ? `<div class="rowbtns">${btns.join("")}</div>` : ""}
    </div>`;
  }).join("");
}

function orderMsgRecord(o) {
  const all = Array.isArray(o.codes) ? o.codes : [];
  const live = all.filter(c => !c.revoked);
  const codes = live.map(c => c.code);
  const first = live[0] || all[0] || {};
  let hours = 0;
  if (o.issued_at && first.expires_at) {
    const h = Math.round((new Date(first.expires_at).getTime() - new Date(o.issued_at).getTime()) / 3600000);
    if (h > 0 && h <= 168) hours = h;
  }
  return { mode: "one", codes, sid: o.series_id, tickets: 1, expiresAt: first.expires_at || null, hours };
}

async function onOrderListClick(e) {
  const rb = e.target.closest("[data-resend]");
  if (rb) {
    if (ordBusy) return;
    const pid = rb.dataset.resend;
    const o = (orderData.rows || []).find(x => x.product_order_id === pid);
    const ok = window.confirm("같은 코드를 다시 발송합니다. 새 코드는 만들지 않습니다.\n\n주문 " + pid + (o && o.phone_masked ? "\n수신번호 " + o.phone_masked : "") + "\n\n재발송할까요?");
    if (!ok) return;
    ordBusy = true;
    rb.disabled = true;
    try {
      const res = await adminCall("ck_admin_queue_resend", { p_product_order_id: pid });
      if (!res || !res.ok) {
        toast(ORDER_RESEND_ERR[(res && res.reason) || ""] || "재발송을 예약하지 못했어요");
        return;
      }
      toast(res.already_queued ? "이미 재발송 대기 중이에요 · 최대 1분 안에 발송" : "재발송을 예약했어요 · 최대 1분 안에 발송됩니다");
      await loadOrders();
    } catch (err) {
      if (String(err.message) === "bad_pin") onBadPin();
      else toast(errText(err));
    } finally {
      ordBusy = false;
      if (rb.isConnected) rb.disabled = false;
    }
    return;
  }
  const cb = e.target.closest("[data-copyordermsg]");
  if (cb) {
    const o = (orderData.rows || []).find(x => x.product_order_id === cb.dataset.copyordermsg);
    if (!o) return;
    const rec = orderMsgRecord(o);
    if (!rec.codes.length) { toast("복사할 코드가 없어요"); return; }
    copyText(msgText(rec), `톡톡 문구${rec.codes.length > 1 ? " (링크 " + rec.codes.length + "개)" : ""}를 복사했어요`);
  }
}

async function onOrderAutoClick(e) {
  const b = e.target.closest("[data-ordact]");
  if (!b || ordBusy) return;
  const act = b.dataset.ordact;
  if (act === "toggle") {
    const on = ordIsOn();
    if (!on) {
      const ok = window.confirm("자동발송을 켭니다.\n\n실제 주문의 결제완료 웹훅이 오면 네이버 스마트알림이 자동으로 발송됩니다.\n① 웹훅 모드가 live 인지 ② 톡톡 ID·템플릿 ID ③ 테스트 수신번호로 발송 확인 — 이 세 가지를 확인하셨습니까?");
      if (!ok) return;
    }
    await setOrderSetting("auto_send_enabled", on ? "false" : "true");
  } else if (act === "webhook") {
    const next = String(orderSettings.webhook_mode || "shadow").toLowerCase() === "live" ? "shadow" : "live";
    if (next === "live") {
      const ok = window.confirm("웹훅 모드를 live 로 바꿉니다.\n\n실제 결제완료 주문이 들어오면 코드가 자동 발급됩니다(자동발송이 켜져 있으면 발송까지).\n그림자 모드로 채널상품번호·상태값을 확인하셨습니까?");
      if (!ok) return;
    }
    await setOrderSetting("webhook_mode", next);
  } else if (act === "series") {
    await setOrderSetting("auto_send_series", b.dataset.sid || "");
  }
}

async function setOrderSetting(key, value) {
  if (ordBusy) return;
  ordBusy = true;
  try {
    const res = await adminCall("ck_admin_set_auto_send", { p_key: key, p_value: value });
    if (!res || !res.ok) {
      toast("설정을 저장하지 못했어요 (" + String((res && res.reason) || "error") + ")");
      return;
    }
    toast("설정을 저장했어요");
    await loadOrders();
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else toast(errText(e));
  } finally { ordBusy = false; }
}

function renderOrderSettings() {
  const set = (sel, v) => {
    const el = $(sel);
    if (el && document.activeElement !== el) el.value = v == null ? "" : String(v);
  };
  set("#ordTalkId", orderSettings.smart_alert_talk_id || "");
  set("#ordTemplateId", orderSettings.smart_alert_template_id || "");
  set("#ordSender", orderSettings.sender_number || "");
  set("#ordRetryMax", orderSettings.send_retry_max || "");
  set("#ordRetention", orderSettings.phone_retention_days || "");
}

async function saveOrderSettings() {
  if (ordBusy) return;
  const fields = [
    ["smart_alert_talk_id", $("#ordTalkId").value.trim()],
    ["smart_alert_template_id", $("#ordTemplateId").value.trim()],
    ["sender_number", $("#ordSender").value.trim()],
    ["send_retry_max", $("#ordRetryMax").value.trim()],
    ["phone_retention_days", $("#ordRetention").value.trim()]
  ];
  const changed = fields.filter(([k, v]) => String(orderSettings[k] == null ? "" : orderSettings[k]) !== v);
  if (!changed.length) { toast("바뀐 설정이 없어요"); return; }
  ordBusy = true;
  try {
    for (const [k, v] of changed) {
      const res = await adminCall("ck_admin_set_auto_send", { p_key: k, p_value: v });
      if (!res || !res.ok) {
        toast("설정을 저장하지 못했어요 (" + String((res && res.reason) || "error") + ") — " + k);
        await loadOrders();
        return;
      }
    }
    toast("자동발송 설정을 저장했어요");
    await loadOrders();
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else toast(errText(e));
  } finally { ordBusy = false; }
}

function renderOrderMap() {
  const grid = $("#ordMapGrid");
  if (grid) {
    const base = orderMaps.filter(m => !m.option_id);
    grid.innerHTML = state.series.map(s => {
      const cur = base.find(m => m.series_id === s.id);
      return `<div class="ord-map-row" data-map-row="${esc(s.id)}">
        <span class="ord-map-name">${s.vol}탄 ${esc(s.short)}</span>
        <div class="ord-input"><input data-map-input="${esc(s.id)}" type="text" inputmode="numeric" autocomplete="off" placeholder="채널상품번호" value="${esc(cur ? cur.channel_product_id : "")}"></div>
      </div>`;
    }).join("");
  }
  const list = $("#ordMapList");
  if (list) {
    list.innerHTML = orderMaps.length
      ? orderMaps.map(m => `
        <div class="drawitem ord-map-item">
          <div class="d-mid">
            <div class="d-top"><b>${m.series_vol}탄 ${esc(m.series_short || m.series_id)}</b><span class="ordqty">1개당 ${esc(m.draws_per_unit)}회</span>${m.active ? "" : `<span class="ordstat cancelled">꺼짐</span>`}</div>
            <div class="d-sub"><span>상품번호 <code>${esc(m.channel_product_id)}</code>${m.option_id ? ` · 옵션 <code>${esc(m.option_id)}</code>` : ""}</span><span>${esc(timeLabel(m.updated_at || m.created_at))}</span></div>
          </div>
          <button class="mini-btn tiny" data-mapdel="${esc(m.channel_product_id)}" data-mapopt="${esc(m.option_id || "")}" type="button">삭제</button>
        </div>`).join("")
      : `<div class="empty">등록된 상품 매핑이 없습니다. 위 4개 입력칸에 채널상품번호를 넣고 저장하세요.</div>`;
  }
}

async function saveOrderMap() {
  if (ordBusy) return;
  const inputs = $$("#ordMapGrid [data-map-input]");
  if (!inputs.length) return;
  const base = orderMaps.filter(m => !m.option_id);
  const ops = [];
  inputs.forEach(inp => {
    const sid = inp.dataset.mapInput;
    const val = inp.value.trim();
    const cur = base.find(m => m.series_id === sid);
    if (val) {
      if (!cur || cur.channel_product_id !== val) {
        ops.push({ action: "upsert", channel_product_id: val, option_id: null, series: sid, draws: (cur && cur.draws_per_unit) || 1, active: true });
      }
    } else if (cur) {
      ops.push({ action: "delete", channel_product_id: cur.channel_product_id, option_id: cur.option_id || null });
    }
  });
  if (!ops.length) { toast("바뀐 매핑이 없어요"); return; }
  ordBusy = true;
  try {
    for (const op of ops) {
      const res = await adminCall("ck_admin_product_map", {
        p_action: op.action, p_channel_product_id: op.channel_product_id, p_option_id: op.option_id,
        p_series: op.series || null, p_draws: op.draws || 1, p_active: op.active !== false
      });
      if (!res || !res.ok) {
        toast("매핑을 저장하지 못했어요 (" + String((res && res.reason) || "error") + ")");
        await loadOrders();
        return;
      }
    }
    toast("상품 매핑을 저장했어요");
    await loadOrders();
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else toast(errText(e));
  } finally { ordBusy = false; }
}

async function onOrderMapListClick(e) {
  const b = e.target.closest("[data-mapdel]");
  if (!b || ordBusy) return;
  const ch = b.dataset.mapdel, opt = b.dataset.mapopt || null;
  if (!window.confirm(`상품 매핑을 삭제할까요?\n\n상품번호 ${ch}${opt ? " · 옵션 " + opt : ""}\n(이미 발급된 주문·코드는 그대로 남습니다)`)) return;
  ordBusy = true;
  b.disabled = true;
  try {
    const res = await adminCall("ck_admin_product_map", { p_action: "delete", p_channel_product_id: ch, p_option_id: opt });
    if (!res || !res.ok) { toast("매핑을 삭제하지 못했어요"); return; }
    toast("상품 매핑을 삭제했어요");
    await loadOrders();
  } catch (err) {
    if (String(err.message) === "bad_pin") onBadPin();
    else toast(errText(err));
  } finally {
    ordBusy = false;
    if (b.isConnected) b.disabled = false;
  }
}

function onBadPin() {
  adminPin = null;
  adminPinClear();
  $("#adminPanel").hidden = true;
  $("#adminGate").hidden = false;
  $("#adminPw").value = "";
  toast("다시 로그인해 주세요");
}

async function copyText(text, okMsg) {
  try {
    await navigator.clipboard.writeText(text);
    toast(okMsg);
  } catch (e) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast(okMsg); } catch (e2) { toast("복사에 실패했어요"); }
    ta.remove();
  }
}

/* ---------------- customer boot ---------------- */
/* 홈 화면의 '교환코드가 있으신가요?' — 페이지를 내려 인라인으로 입력받지 않고,
   상세 화면과 같은 코드 입력 모달을 화면 중앙에 바로 띄운다 */
function openHomeCodeModal() {
  openCodeModal();
  setTimeout(() => { try { $("#codeInput").focus({ preventScroll: true }); } catch (e) {} }, 220);
}

async function bootCustomer() {
  /* 코드 링크(#code=) 진입 여부는 화면을 그리기 전에 먼저 읽는다 —
     랜딩 필독 모달을 건너뛰고, 상세 하단 바 위계를 코드 주 버튼으로 바꿘다. */
  const deepCode = readCodeParam();
  state.fromCode = !!deepCode;
  /* 동의 체크는 이제 저장하지 않는다 — 새로 열거나 새 코드를 넣을 때마다 직접 동의한다.
     (예전에 저장된 값이 남아 있으면 지워서 항상 미체크로 시작) */
  try { localStorage.removeItem("kujicode.agree.v2"); } catch (e) {}
  setAgree(false);
  state.session = sessionId();

  /* [필수] 체크박스 2개 — 둘 다 체크해야 state.agree 가 참이 된다 */
  const agree1El = $("#agreeChk"), agree2El = $("#agreeChk2");
  const onAgreeChange = () => {
    const was = state.agree;
    state.agree1 = !!(agree1El && agree1El.checked);
    state.agree2 = !!(agree2El && agree2El.checked);
    state.agree = state.agree1 && state.agree2;
    /* 동의 시각을 서버(ck_traffic)에 남긴다 — 같은 체크가 켜진 순간마다 한 번 */
    if (!was && state.agree) track("agree", state.sid);
    renderStage();
    if (!was && state.agree && state.redeemed) toast("티켓 번호를 고를 수 있어요");
  };
  if (agree1El) agree1El.addEventListener("change", onAgreeChange);
  if (agree2El) agree2El.addEventListener("change", onAgreeChange);

  const input = $("#codeInput");
  // 다중 코드 입력칸 — 입력·삭제·엔터를 한 곳에서 위임 처리
  $("#codeFields").addEventListener("input", e => {
    const inp = e.target.closest("input");
    if (!inp) return;
    inp.value = normalize(inp.value);
    try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch (err) {}
    clearCodeErr();
    if (state.redeemed) resetRedeem();
    if (inp.id === "codeInput") toggleRowClear();
    renderVerifyBtn();   /* 유효한 형식(POKO-XXXX-XXXX)이 들어오면 시작 버튼 활성화 */
  });
  $("#codeFields").addEventListener("keydown", e => {
    if (e.key === "Enter" && e.target.closest("input")) { e.preventDefault(); verifyCode(false); }
  });
  $("#codeFields").addEventListener("click", e => {
    const rm = e.target.closest(".rm");
    if (rm) removeCodeRow(rm.closest(".field"));
  });
  /* 입력칸에 직접 붙여넣기 — 메시지 전체나 여러 코드가 들어와도
     정규식으로 코드만 골라 최대 10칸까지 나누어 채운다 */
  $("#codeFields").addEventListener("paste", e => {
    const inp = e.target.closest("input");
    if (!inp) return;
    clearCodeErr();
    const dt = e.clipboardData || window.clipboardData;
    const text = dt ? dt.getData("text") : "";
    const found = extractCodes(text);
    if (!found.length) return;                 // 코드가 없으면 기본 붙여넣기 그대로
    e.preventDefault();
    if (found.length === 1) {
      /* 코드 하나만 있으면 붙여넣은 그 칸에 그대로 넣는다 */
      inp.value = found[0];
      if (state.redeemed) resetRedeem();
      if (inp.id === "codeInput") toggleRowClear();
      try { inp.setSelectionRange(inp.value.length, inp.value.length); } catch (err) {}
      renderVerifyBtn();
      return;
    }
    /* 여러 개(또는 안내문 인용)면 기존 칸을 살리고 이어서 채운다 */
    if (state.redeemed) resetRedeem();
    applyPastedCodes(found);
    renderVerifyBtn();
  });
  $("#btnAddCode").addEventListener("click", addCodeRow);
  /* 사용 완료 티켓의 [다음 코드 입력하고 뽑기] */
  const nextCodeBtn = $("#btnNextCode");
  if (nextCodeBtn) nextCodeBtn.addEventListener("click", () => {
    resetRedeem();
    resetCodeInputs();
    openCodeModal();
  });
  /* 상단 「내 뽑기」 — 저장된 결과 → 서버 기록 → 코드 입력(조회) */
  const myBtn = $("#btnMyDraw");
  if (myBtn) myBtn.addEventListener("click", openMyDraw);
  const pasteBtn = $("#btnPasteMsg");
  if (pasteBtn) pasteBtn.addEventListener("click", pasteFromClipboard);
  syncAddBtn();
  toggleRowClear();
  /* 스마트스토어에 다녀온 탭이면 입력하던 코드를 되살린다 */
  if (!readCodeParam()) restoreDraftCodes();
  /* 지우기(X) — 1번 칸뿐 아니라 추가한 2~10번 칸과 내부 상태까지 처음으로 되돌린다 */
  $("#codeClear").addEventListener("click", () => {
    resetCodeInputs();
    resetRedeem();
    renderVerifyBtn();
    input.focus();
  });
  $("#btnVerify").addEventListener("click", () => {
    if (codesConfirmed()) {          // 이미 확인된 코드 → 번호판으로 안내
      if (!$("#codeModal").hidden) closeCodeModal();
      renderAll();
      setTimeout(scrollToBoard, 80);
      return;
    }
    verifyCode(false);
  });

  /* ---------------- 홈 교환코드 바로가기 → 코드 입력 모달 ---------------- */
  const hOpen = $("#btnHomeCode");
  if (hOpen) hOpen.addEventListener("click", openHomeCodeModal);

  /* 구매동선 3차 — 히어로 '시리즈 선택하러 가기' 버튼 삭제. 같은 자리의 오픈 이벤트 배너 → 이벤트 상세 모달 */
  const evBanner = $("#eventBanner");
  if (evBanner) evBanner.addEventListener("click", openEventModal);
  if ($("#eventClose")) $("#eventClose").addEventListener("click", closeEventModal);
  if ($("#eventLater")) $("#eventLater").addEventListener("click", closeEventModal);
  if ($("#eventCta")) $("#eventCta").addEventListener("click", () => {
    closeEventModal();
    setTimeout(onHeroScroll, 180);   /* 모달이 닫히는 애니메이션 뒤에 시리즈 선택으로 부드럽게 */
  });
  if ($("#eventModal")) $("#eventModal").addEventListener("click", e => {
    if (e.target.id === "eventModal") closeEventModal();
  });
  /* 코드 입력 모달 하단 링크 — 결제·배송 문구 · 코드 없음 구매 링크 */
  $$("#codeStoreLink, #metaStore").forEach(a => a.addEventListener("click", () => {
    const cur = state.view === "detail" ? seriesOf(state.sid) : null;
    track("buy_click", cur ? cur.id : ((state.series.find(isEntrySeries) || {}).id || null));
  }));

  // 경품 카드 탭 → PRIZE INFO 상세 모달
  bindPrizeCards();
  $("#pzClose").addEventListener("click", closePrize);
  $("#prizeModal").addEventListener("click", e => { if (e.target.id === "prizeModal") closePrize(); });
  $("#pzPrev").addEventListener("click", () => setPzIdx(pz.idx - 1));
  $("#pzNext").addEventListener("click", () => setPzIdx(pz.idx + 1));
  $("#pzDots").addEventListener("click", e => {
    const d = e.target.closest("i[data-k]");
    if (d) setPzIdx(Number(d.dataset.k));
  });
  let pzSx = null, pzSy = null;
  $("#pzGal").addEventListener("touchstart", e => {
    const t = e.touches[0]; pzSx = t.clientX; pzSy = t.clientY;
  }, { passive: true });
  $("#pzGal").addEventListener("touchend", e => {
    if (pzSx == null) return;
    const t = e.changedTouches[0];
    const dx = t.clientX - pzSx, dy = t.clientY - pzSy;
    pzSx = pzSy = null;
    if (Math.abs(dx) > 34 && Math.abs(dx) > Math.abs(dy) * 1.3) setPzIdx(pz.idx + (dx < 0 ? 1 : -1));
  }, { passive: true });

  $("#numgrid").addEventListener("click", e => {
    const b = e.target.closest(".n");
    if (!b || b.classList.contains("taken")) return;
    pickNumber(Number(b.dataset.n));
  });
  $("#btnDraw").addEventListener("click", doDraw);
  $("#btnQJoin").addEventListener("click", joinQueue);
  $("#btnPickGo").addEventListener("click", pickBarGo);
  window.addEventListener("scroll", queuePickBar, { passive: true });
  window.addEventListener("resize", queuePickBar, { passive: true });
  if (window.visualViewport) window.visualViewport.addEventListener("resize", queuePickBar);

  // 결과 모달
  $("#resClose").addEventListener("click", closeResult);
  $("#btnHome").addEventListener("click", closeResult);
  $("#btnSaveImg").addEventListener("click", () => saveResultImage(state.lastResult || null));

  // 이번에 뽑은 N개 모아보기 (v1.0.3)
  const batchBtnEl = $("#btnBatch");
  if (batchBtnEl) batchBtnEl.addEventListener("click", () => {
    openBatchModal(state.sessionBatchDraws || [], { title: "이번에 뽑은 상품 한눈에 보기" });
  });
  $("#batchClose").addEventListener("click", closeBatchModal);
  $("#btnBatchClose").addEventListener("click", closeBatchModal);
  $("#batchModal").addEventListener("click", e => { if (e.target.id === "batchModal") closeBatchModal(); });
  $("#btnBatchImg").addEventListener("click", saveBatchImage);
  $("#batchLookup").addEventListener("click", () => {
    closeBatchModal();
    openCodeModal({ mode: "lookup" });
  });
  $("#histBatch").addEventListener("click", () => {
    if (!histSrc) return;
    openBatchModal(histSrc.items, { title: "뽑은 상품 한눈에 보기", lookup: true });
  });

  // 번호판 헤더 — 아무 번호나 골라줘
  const luckyBtn = $("#btnLucky");
  if (luckyBtn) luckyBtn.addEventListener("click", luckyPick);

  // 사용 완료 코드 — 내 당첨 결과 다시 보기
  $("#histClose").addEventListener("click", () => closeModal($("#histModal")));
  $("#histModal").addEventListener("click", e => { if (e.target.id === "histModal") closeModal($("#histModal")); });
  $("#histNewCode").addEventListener("click", () => {
    closeModal($("#histModal"));
    resetRedeem();
    resetCodeInputs();
    openCodeModal();
  });
  $("#btnAgain").addEventListener("click", () => {
    const left = state.redeemed ? Number(state.redeemed.left) || 0 : 0;
    closeResult();
    if (left > 0) {
      renderAll();
      setTimeout(() => scrollToEl($("#stage")), 80);
    }
  });
  /* 남은 횟수가 0일 때 — 다른 시리즈로 바로 안내 */
  const seriesBtn = $("#btnSeries");
  if (seriesBtn) seriesBtn.addEventListener("click", () => {
    closeResult();
    goHome({ push: true });
  });
  // 상세 화면 → 홈(시리즈 목록) 복귀
  $("#btnBackHome").addEventListener("click", () => {
    /* 돌아갈 홈 기준점이 히스토리에 확인될 때만 history.back() —
       없으면(딥링크 직행 등) 화면을 홈으로 직접 바꿔 사이트 밖으로 나가지 않는다 */
    if (canGoBackInSite()) history.back();
    else goHome({ push: false });
  });
  $("#resultModal").addEventListener("click", e => { if (e.target.id === "resultModal") closeResult(); });

  // 봉인 안내
  const openSeal = () => openModal($("#sealModal"));
  $("#btnSeal").addEventListener("click", openSeal);
  $("#btnSealDetail").addEventListener("click", openSeal);
  $("#pillSeal").addEventListener("click", openSeal);
  $("#pillSeal").addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") openSeal(); });
  $("#sealClose").addEventListener("click", () => closeModal($("#sealModal")));
  $("#sealModal").addEventListener("click", e => { if (e.target.id === "sealModal") closeModal($("#sealModal")); });

  /* v1.1.12 — 상단 2칸 버튼: 조작불가(해시 검증) / 정품검수(검수·공정성 안내) */
  const fairHome = $("#btnFairHome");
  if (fairHome) fairHome.addEventListener("click", () => openFairModal("home"));
  const fairDet = $("#btnFairHashDet");
  if (fairDet) fairDet.addEventListener("click", () => openFairModal("detail"));
  const fairX = $("#fairClose");
  if (fairX) fairX.addEventListener("click", closeFair);
  const fairEl = $("#fairModal");
  if (fairEl) fairEl.addEventListener("click", e => { if (e.target.id === "fairModal") closeFair(); });

  // 약관
  $$("[data-legal]").forEach(a => a.addEventListener("click", e => {
    e.preventDefault();
    openLegal(a.dataset.legal);
  }));
  $("#legalClose").addEventListener("click", closeLegal);
  $("#legalModal").addEventListener("click", e => { if (e.target.id === "legalModal") closeLegal(); });

  // 첫 진입 필독 안내 — 확인·자세히 보기 모두 localStorage에 영구 기록(다시 안 뜜)
  $("#noticeOk").addEventListener("click", () => closeNotice(true));
  $("#noticeMore").addEventListener("click", () => { closeNotice(true, true); openLegal("guide"); });

  // 홈 화면에 추가 — 배너(standalone이면 숨김) · 기종별 안내 모달
  if ($("#installBanner")) {
    installSync();
    $("#installBanner").addEventListener("click", onInstallTap);
    $("#installClose").addEventListener("click", () => closeModal($("#installModal")));
    $("#installOk").addEventListener("click", () => closeModal($("#installModal")));
    $("#installModal").addEventListener("click", e => { if (e.target.id === "installModal") closeModal($("#installModal")); });
    /* 안드로이드 크롬: 설치 팝업을 받아 두었다가 배너 탭에 바로 띄운다 */
    window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); installEvt = e; });
    /* 실제로 설치되면 배너를 내리고 한 번 알려 준다 */
    window.addEventListener("appinstalled", () => { installEvt = null; installSync(); toast("홈 화면에 추가되었어요"); });
  }

  // 교환코드 입력 모달 · 상세 하단 고정 바
  $("#btnOpenCode").addEventListener("click", openCodeModal);
  $("#btnStore").addEventListener("click", onStoreBuy);
  $("#codeClose").addEventListener("click", closeCodeModal);
  $("#codeModal").addEventListener("click", e => { if (e.target.id === "codeModal") closeCodeModal(); });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") {
      if (!$("#prizeModal").hidden) {
        if (e.key === "ArrowLeft") setPzIdx(pz.idx - 1);
        if (e.key === "ArrowRight") setPzIdx(pz.idx + 1);
      }
      return;
    }
    if (!$("#prizeModal").hidden) closePrize();
    else if (!$("#fairModal").hidden) closeFair();
    else if (!$("#eventModal").hidden) closeEventModal();
    else if (!$("#batchModal").hidden) closeBatchModal();
    else if (!$("#histModal").hidden) closeModal($("#histModal"));
    else if (!$("#installModal").hidden) closeModal($("#installModal"));
    else if (!$("#codeModal").hidden) closeCodeModal();
    else if (!$("#legalModal").hidden) closeLegal();
    else if (!$("#sealModal").hidden) closeModal($("#sealModal"));
    else if (!$("#resultModal").hidden) closeResult();
  });

  renderSeries();
  showScreen("home");

  await loadSeries();
  /* v1.1.12 — 이 기기에 남은 옛 기록을 서버 기준으로 정리(실패하면 아무것도 지우지 않는다) */
  pruneLocalRecords().catch(() => {});
  if (state.sid) {
    await Promise.all([ensureLineup(state.sid), loadMap(state.sid), loadRecent(state.sid)]);
  }
  /* 홈 첫 화면 데이터(시리즈·라인업·번호판)를 채운 뒤 그린다 */
  renderAll();
  renderTicker();

  // 다른 손님의 뽑기·재고를 주기적으로 반영 — 수치만 바꿔 넣고 이미지는 다시 받지 않는다
  setInterval(async () => {
    if (document.visibilityState !== "visible" || state.busy) return;
    if (state.view === "detail" && !$("#scDetail").hidden || state.view === "home" && !$("#scHome").hidden) {
      const sid = state.sid;
      await Promise.all([
        loadSeries({ silent: true }),
        loadMap(sid),
        loadRecent(sid),
        state.view === "detail" ? ensureLineup(sid) : null,
        state.view === "detail" ? loadAlloc(sid) : null
      ]);
      renderLive();
      renderTicker();
    }
  }, 30000);

  // REDEEM TICKET 스테이지가 열려 있으면 5초마다 번호판을 가볍게 다시 읽어
  // 다른 구매자가 방금 뜯은 번호를 화면에 바로 X(뜯김)로 반영
  setInterval(() => {
    if (document.visibilityState !== "visible" || state.busy) return;
    if ($("#stage").hidden || !state.redeemed) return;
    refreshBoard();
  }, 5000);

  // 라스트 10장 대기열: 3.5초마다 내 순서를 확인 (내 차례가 되면 즉시 번호판 오픈)
  setInterval(() => {
    if (document.visibilityState !== "visible" || state.busy) return;
    if (!state.qinfo || !state.qinfo.active) return;
    if ($("#stage").hidden || !state.redeemed) return;
    refreshQueue();
  }, 3500);

  // 1순위 2분 카운트다운
  setInterval(tickTurn, 250);

  // 사용기한 남은 시간 (1초)
  setInterval(tickExpiry, 1000);

  // 탭을 닫거나 다른 곳으로 갈 때, 남은 티켓이 없으면 자리를 비워 다음 사람을 올린다
  window.addEventListener("pagehide", () => {
    if (state.qinfo && state.redeemed && (Number(state.redeemed.left) || 0) <= 0) leaveQueue();
  });

  // 브라우저·모바일 뒤로가기: 상세 → 홈
  window.addEventListener("popstate", () => {
    const sid = new URLSearchParams(location.search).get("series");
    if (sid && seriesOf(sid) && history.state && history.state.view === "detail") openSeries(sid, { push: false });
    else if (state.view === "detail") goHome({ push: false });
  });

  // 히스토리 기준점은 항상 홈으로 두고, 시리즈 딥링크만 상세로 진입
  try { if ("scrollRestoration" in history) history.scrollRestoration = "manual"; } catch (e) {}
  /* 코드는 주소에서 먼저 읽고 바로 지운다 — 이후 히스토리·주소창·화면 캡처에 남지 않는다 */
  stripCodeFromUrl();
  try { history.replaceState({ view: "home" }, "", navUrl(null)); } catch (e) {}
  const deepSid = params.get("series");
  if (deepSid && seriesOf(deepSid)) openSeries(deepSid, { push: true });

  /* 첫 진입 1회 방문 기록 (딥링크로 상세에 들어왔으면 그 탄을 함께 남긴다) */
  trackPageview();

  if (deepCode) {
    // 필독 안내가 떠 있으면 닫은 뒤에 코드 확인이 이어지도록 미룬다
    runAfterNotice(() => {
      input.value = deepCode;
      $("#codeClear").hidden = false;
      // 교환코드 칸은 시리즈 상세 화면에 있으므로, 딥링크로 들어오면 확인 결과(성공·실패)를
      // 눈으로 볼 수 있게 먼저 상세 화면으로 들어간 뒤 코드를 확인한다
      setTimeout(async () => {
        if (state.sid) await openSeries(state.sid, { push: false });
        const ok = await verifyCode(true);
        if (ok) {
          toast("코드가 확인되었습니다");
        } else {
          /* 만료·형식 오류 등은 화면 아래 티켓 영역에 안 보이므로 입력 모달에 그대로 띄운다
             (딥링크 유입은 필독 안내를 거치지 않고 코드 입력 모달만 바로 연다.
              방금 verifyCode()가 세팅한 오류 문구를 모달이 지우지 않도록 keepMsg) */
          openCodeModal({ keepMsg: true }, true);
          setTimeout(() => { try { $("#codeMsg").scrollIntoView({ block: "center" }); } catch (e) {} }, 250);
        }
      }, 120);
    });
  }
}

function closeResult() {
  closeModal($("#resultModal"));
  renderAll();
}

function boot() {
  if (params.get("admin") === "1") {
    bootAdmin();
  } else {
    bootCustomer();
  }
}

/* 홈 화면 추가(설치형 웹앱): 서비스 워커 등록 — 캐시 없이 통과만 한다 */
if ("serviceWorker" in navigator && location.protocol === "https:") {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  });
}

document.addEventListener("DOMContentLoaded", boot);
