/* ============================================================
   KUJI CODE — 교환코드 전용 뽑기 (스튜디오 초연 / 네이버 스마트스토어)
   · 데이터: Supabase (ck_ 격리 테이블 · RPC 전용) — 포코쿠지와 DB 분리
   · 결제 없음. 결제·환불·배송은 네이버 스마트스토어 주문에서만 처리.
   ============================================================ */

const CONFIG = {
  supabaseUrl: "https://upkwqbooknasjqdjmjhb.supabase.co",
  anonKey: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InVwa3dxYm9va25hc2pxZGptamhiIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTU3OTkzMTIsImV4cCI6MjExMTM3NTMxMn0.-pjM_D-mCs7JP88f2v-diApkl33GMHErG6l4JGPu0zQ",
  operator: "스튜디오 초연",
  appUrl: "https://whaldus960-del.github.io/kuji-code/",
  shipDays: "1~3영업일",
  drawSpeedHint: 92
};

const GRADE_COLOR = {
  last: "#ffcf3f", A: "#ff6aa8", B: "#c084fc", C: "#7aa2ff", D: "#4be0a0",
  E: "#ffb84d", F: "#ff8fb0", G: "#9aa6b8", H: "#c3e04a", I: "#54d6e0", J: "#8a8f9e"
};

/* ---------------- helpers ---------------- */
const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
const fmt = n => Number(n).toLocaleString("ko-KR");
const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pad2 = n => String(n).padStart(2, "0");

function normalize(raw) {
  const alnum = String(raw).toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12);
  const parts = [];
  for (let i = 0; i < alnum.length; i += 4) parts.push(alnum.slice(i, i + 4));
  return parts.join("-");
}
function timeLabel(ts) {
  const d = new Date(ts), n = new Date();
  const hh = pad2(d.getHours()), mm = pad2(d.getMinutes());
  if (d.toDateString() === n.toDateString()) return "오늘 " + hh + ":" + mm;
  return (d.getMonth() + 1) + "/" + d.getDate() + " " + hh + ":" + mm;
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
    if (e.name === "AbortError") throw new Error("시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.");
    throw e;
  } finally {
    clearTimeout(timer);
  }
}
function errText(e) {
  const m = String(e && e.message || "");
  if (/too_many_attempts/.test(m)) return "비밀번호를 여러 번 틀렸어요. 10분 뒤에 다시 시도해 주세요.";
  if (/Failed to fetch|NetworkError|Load failed/i.test(m)) return "연결이 잠시 불안정해요. 인터넷을 확인하고 다시 시도해 주세요.";
  return "처리 중 문제가 생겼어요. 잠시 후 다시 시도해 주세요.";
}

/* ---------------- state ---------------- */
let SERIES = [];            // [{id,vol,name,short,cover,price_krw,remaining,total}]
let LINEUP = {};            // sid -> [{grade,name,value_krw,img,total,remaining}]
let selectedSid = null;
let redeemed = null;        // ck_redeem 결과
let agreeOn = false;
let drawing = false, tearing = false, drag = null;
let loadingLineup = false;

const params = new URLSearchParams(location.search);
const seriesOf = sid => SERIES.find(s => s.id === sid);

/* ---------------- toast ---------------- */
let toastTimer = null;
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 2400);
}

/* ---------------- screens ---------------- */
function showScreen(name) {
  $("#scHome").hidden = name !== "home";
  $("#scResult").hidden = name !== "result";
  $("#scAdmin").hidden = name !== "admin";
  window.scrollTo(0, 0);
}

/* ---------------- home render ---------------- */
function renderSeries() {
  const wrap = $("#seriesList");
  if (!SERIES.length) {
    wrap.innerHTML = `<div class="series-skel"><i></i><i></i><i></i></div>`;
    return;
  }
  wrap.innerHTML = SERIES.map(s => {
    const on = s.id === selectedSid;
    const left = Number(s.remaining) || 0;
    return `<button class="scard${on ? " on" : ""}" data-sid="${s.id}" type="button" aria-pressed="${on}">
      <img class="cover" src="${esc(s.cover)}" alt="${esc(s.short)}" loading="lazy">
      <span class="vol">${s.vol}탄</span>
      <span class="picked"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>
      <span class="body">
        <span class="nm">${esc(s.short)}</span>
        <span class="st"><i></i>${left > 0 ? left + "매 남음" : "완판"}</span>
      </span>
    </button>`;
  }).join("");
  $$(".scard", wrap).forEach(b => b.addEventListener("click", () => selectSeries(b.dataset.sid)));
}

function renderLineup() {
  const s = seriesOf(selectedSid);
  const rows = LINEUP[selectedSid] || [];
  $("#stockLeft").textContent = s ? "잔여 " + (Number(s.remaining) || 0) + " / " + s.total + "매" : "—";
  if (!rows.length) {
    $("#lineup").innerHTML = `<div class="empty">라인업을 불러오는 중…</div>`;
    return;
  }
  $("#lineup").innerHTML = rows.map(g => {
    const rem = Number(g.remaining) || 0;
    const label = g.grade === "last" ? "LAST" : g.grade;
    const color = GRADE_COLOR[g.grade] || "#c8c2d2";
    return `<div class="lrow${rem > 0 ? "" : " out"}">
      <span class="gbadge${g.grade === "last" ? " last" : ""}" style="--gc:${color}">${esc(label)}</span>
      <img class="lthumb" src="${esc(g.img)}" alt="" loading="lazy">
      <div class="lname"><b>${esc(g.name)}</b><span>참고가 ${fmt(g.value_krw)}원</span></div>
      <span class="lrem${rem > 0 ? "" : " zero"}">${rem > 0 ? `<b>${rem}</b> / ${g.total}` : "완판"}</span>
    </div>`;
  }).join("");
}

function renderStage() {
  const stage = $("#stage");
  const s = seriesOf(selectedSid);
  const lockText = $("#stageLockText");
  if (!s) return;

  $("#tkTitle").textContent = s.short;
  $("#tkStubVol").textContent = s.vol + "탄";
  $("#tkBrand").textContent = "STUDIO CHOYEON";

  const stockLeft = Number(s.remaining) || 0;

  if (!redeemed) {
    stage.classList.add("locked");
    $("#stageCount").textContent = "코드 확인 전";
    $("#stageHint").textContent = "코드를 확인하면 티켓이 열립니다";
    $("#tkNo").textContent = "01 / 01";
    $("#tearFill").style.width = "0%";
    $("#agreeBox").hidden = true;
    if (lockText) lockText.textContent = "코드를 먼저 확인해 주세요";
    return;
  }

  const left = Number(redeemed.left) || 0;
  $("#tkNo").textContent = pad2(Math.min(redeemed.used + 1, redeemed.tickets)) + " / " + pad2(redeemed.tickets);

  if (left <= 0) {
    stage.classList.add("locked");
    $("#stageCount").textContent = "코드 사용 완료";
    $("#stageHint").textContent = "이 코드는 모든 횟수를 사용했어요";
    $("#tearFill").style.width = "0%";
    $("#agreeBox").hidden = true;
    if (lockText) lockText.textContent = "코드 사용이 완료되었습니다";
    return;
  }
  if (stockLeft <= 0) {
    stage.classList.add("locked");
    $("#stageCount").textContent = "시리즈 완판";
    $("#stageHint").textContent = "이 시리즈는 준비된 수량이 모두 소진됐어요";
    $("#tearFill").style.width = "0%";
    $("#agreeBox").hidden = true;
    if (lockText) lockText.textContent = "준비된 수량이 모두 소진되었습니다";
    return;
  }

  $("#agreeBox").hidden = false;
  $("#agreeChk").checked = agreeOn;

  if (!agreeOn) {
    stage.classList.add("locked");
    $("#stageCount").textContent = "남은 " + left + "회";
    $("#stageHint").textContent = "아래 안내에 동의하면 티켓이 열립니다";
    $("#tearFill").style.width = "0%";
    if (lockText) lockText.textContent = "동의 후 티켓을 뜯을 수 있어요";
    return;
  }

  stage.classList.remove("locked");
  $("#stageCount").textContent = "남은 " + left + "회";
  $("#stageHint").textContent = "티켓을 왼쪽으로 밀어 뜯어 주세요";
  if (lockText) lockText.textContent = "코드를 먼저 확인해 주세요";
  resetTear();
}

function renderVerified() {
  const msg = $("#codeMsg");
  if (!redeemed) { msg.hidden = true; return; }
  msg.hidden = false;
  const left = Number(redeemed.left) || 0;
  if (left > 0) {
    msg.className = "cc-msg ok";
    msg.innerHTML = ICON_OK + `<span><b>${redeemed.series_vol}탄 ${esc(redeemed.series_short)}</b> · ${redeemed.tickets}회 코드 확인 완료 — 남은 <b>${left}회</b></span>`;
  } else {
    msg.className = "cc-msg err";
    msg.innerHTML = ICON_ERR + `<span>이 코드는 <b>${redeemed.tickets}회를 모두 사용</b>했어요. 새 코드를 입력해 주세요.</span>`;
  }
}

function renderHome() {
  renderSeries();
  renderLineup();
  renderVerified();
  renderStage();
}

/* ---------------- data load ---------------- */
async function loadSeries() {
  try {
    const rows = await rpc("ck_series_list");
    SERIES = Array.isArray(rows) ? rows.map(r => ({ ...r, remaining: Number(r.remaining) || 0, total: Number(r.total) || 0 })) : [];
    if (!SERIES.length) {
      $("#seriesList").innerHTML = `<div class="empty">현재 열린 시리즈가 없습니다.</div>`;
      return;
    }
    if (!selectedSid || !seriesOf(selectedSid)) selectedSid = SERIES[0].id;
    renderSeries();
  } catch (e) {
    $("#seriesList").innerHTML = `<div class="empty">${esc(errText(e))}</div>`;
  }
}

async function loadLineup(sid) {
  if (!sid) return;
  loadingLineup = true;
  try {
    const rows = await rpc("ck_public_lineup", { p_series: sid });
    LINEUP[sid] = Array.isArray(rows) ? rows : [];
  } catch (e) {
    LINEUP[sid] = LINEUP[sid] || [];
  } finally {
    loadingLineup = false;
    if (sid === selectedSid) renderLineup();
  }
}

/* ---------------- series select / verify ---------------- */
async function selectSeries(sid) {
  if (!seriesOf(sid)) return;
  selectedSid = sid;
  if (redeemed && redeemed.series_id !== sid) {
    redeemed = null;
    $("#codeInput").value = "";
    $("#codeClear").hidden = true;
    $("#codeMsg").hidden = true;
    toast("시리즈를 바꿔 코드를 다시 확인해 주세요");
  }
  renderSeries();
  renderLineup();
  renderVerified();
  renderStage();
  if (!LINEUP[sid]) await loadLineup(sid);
}

const ICON_ERR = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/></svg>`;
const ICON_OK = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg>`;

function setMsg(type, html) {
  const el = $("#codeMsg");
  el.hidden = false;
  el.className = "cc-msg " + type;
  el.innerHTML = html;
}

async function verifyCode(auto) {
  const input = $("#codeInput");
  const btn = $("#btnVerify");
  const codeStr = normalize(input.value);
  input.value = codeStr;

  if (!codeStr) {
    setMsg("err", ICON_ERR + "<span>교환코드를 입력해 주세요.</span>");
    input.focus();
    return false;
  }
  if (!/^CHII-[A-Z0-9]{4}-[A-Z0-9]{4}$/.test(codeStr)) {
    setMsg("err", ICON_ERR + "<span>코드 형식이 올바르지 않아요. <b>CHII-XXXX-XXXX</b> 형태로 입력해 주세요.</span>");
    return false;
  }

  btn.disabled = true;
  btn.textContent = "확인 중…";
  try {
    const res = await rpc("ck_redeem", { p_code: codeStr });
    if (!res || !res.ok) {
      const r = res && res.reason;
      const map = {
        format: "코드 형식이 올바르지 않아요. <b>CHII-XXXX-XXXX</b> 형태로 입력해 주세요.",
        not_found: "등록되지 않은 코드예요. 톡톡·문자로 받은 코드를 다시 확인해 주세요.",
        revoked: "사용이 중지된 코드예요. 스마트스토어 톡톡으로 문의해 주세요.",
        closed: "이 시리즈는 현재 운영이 종료되었어요. 스마트스토어 톡톡으로 문의해 주세요."
      };
      setMsg("err", ICON_ERR + "<span>" + (map[r] || "코드를 확인하지 못했어요. 다시 시도해 주세요.") + "</span>");
      return false;
    }

    if (res.series_id !== selectedSid) {
      selectedSid = res.series_id;
      toast(res.series_vol + "탄 코드라 시리즈를 바꿨어요");
      if (!LINEUP[selectedSid]) await loadLineup(selectedSid);
    }
    if (seriesOf(selectedSid)) seriesOf(selectedSid).remaining = Number(res.series_remaining) || 0;

    redeemed = res;
    $("#codeClear").hidden = false;
    renderHome();
    if (!auto) $("#stage").scrollIntoView({ behavior: "smooth", block: "center" });
    return true;
  } catch (e) {
    setMsg("err", ICON_ERR + "<span>" + esc(errText(e)) + "</span>");
    return false;
  } finally {
    btn.disabled = false;
    btn.textContent = "코드 확인하고 뽑기 시작";
  }
}

/* ---------------- 티켓 뜯기 ---------------- */
function applyTear(p) {
  p = Math.max(0, Math.min(1, p));
  const body = $("#tkBody"), stub = $("#tkStub"), handle = $("#tkHandle");
  body.style.transform = `translateX(${(-p * 104).toFixed(1)}%)`;
  stub.style.transform = `rotate(${(-p * 2.4).toFixed(1)}deg) translateY(${(p * 3).toFixed(1)}px)`;
  handle.style.opacity = p > 0.9 ? "0" : "1";
  $("#tearFill").style.width = (p * 100).toFixed(0) + "%";
}
function resetTear() {
  tearing = false;
  const body = $("#tkBody"), stub = $("#tkStub"), handle = $("#tkHandle");
  body.style.transition = "transform .3s cubic-bezier(.2,1.3,.4,1)";
  body.style.transform = "translateX(0)";
  stub.style.transition = "transform .3s cubic-bezier(.2,1.4,.4,1)";
  stub.style.transform = "none";
  handle.style.transition = "opacity .2s ease";
  handle.style.opacity = "1";
  $("#tearFill").style.width = "0%";
  setTimeout(() => { body.style.transition = ""; stub.style.transition = ""; handle.style.transition = ""; }, 320);
}

function beginTear(e) {
  if (drawing || tearing) return;
  if ($("#stage").classList.contains("locked")) return;
  if (!redeemed) return;
  drag = {
    x: e.clientX, y: e.clientY, p: 0, moved: false,
    onStub: !!(e.target.closest && e.target.closest("#tkStub,#tkHandle"))
  };
  try { e.currentTarget.setPointerCapture(e.pointerId); } catch (err) {}
}
function moveTear(e) {
  if (!drag) return;
  const dx = drag.x - e.clientX;
  const dy = e.clientY - drag.y;
  if (Math.abs(dy) > 14 && Math.abs(dy) > Math.abs(dx)) { drag = null; resetTear(); return; }
  drag.moved = drag.moved || Math.abs(dx) > 4;
  drag.p = Math.max(0, Math.min(1, dx / CONFIG.drawSpeedHint));
  applyTear(drag.p);
}
function endTear() {
  if (!drag) return;
  const p = drag.p, moved = drag.moved, onStub = drag.onStub;
  drag = null;
  if (p >= 0.62) completeTear();
  else if (!moved && onStub) autoTear();
  else resetTear();
}
function autoTear() {
  if (tearing || drawing) return;
  if ($("#stage").classList.contains("locked")) return;
  tearing = true;
  const start = performance.now(), dur = 480;
  const step = t => {
    const p = Math.min(1, (t - start) / dur);
    applyTear(p);
    if (p < 1) requestAnimationFrame(step);
    else completeTear();
  };
  requestAnimationFrame(step);
}

async function completeTear() {
  if (drawing) return;
  if (!redeemed) { resetTear(); return; }
  drawing = true;
  tearing = true;
  const body = $("#tkBody"), stub = $("#tkStub"), handle = $("#tkHandle");
  body.style.transition = "transform .46s cubic-bezier(.5,0,.75,.25), opacity .46s ease";
  body.style.transform = "translateX(-112%)";
  stub.style.transition = "transform .46s ease, opacity .3s ease .18s";
  stub.style.transform = "rotate(5deg) translateY(6px)";
  stub.style.opacity = "0";
  handle.style.transition = "opacity .25s ease";
  handle.style.opacity = "0";
  $("#tearFill").style.width = "100%";
  $("#stageHint").textContent = "뜯는 중…";

  const [res] = await Promise.all([
    (async () => {
      try { return await rpc("ck_draw", { p_code: redeemed.code }); }
      catch (e) { return { __err: e }; }
    })(),
    new Promise(r => setTimeout(r, 520))
  ]);

  const resetTicket = () => {
    body.style.transition = ""; body.style.transform = "translateX(0)"; body.style.opacity = "";
    stub.style.transition = ""; stub.style.opacity = ""; stub.style.transform = "";
    handle.style.transition = ""; handle.style.opacity = "1";
    $("#tearFill").style.width = "0%";
    drawing = false;
    tearing = false;
  };

  if (!res || res.__err || !res.ok) {
    resetTicket();
    const r = res && res.reason;
    const map = {
      exhausted: "이 코드는 모든 횟수를 사용했어요.",
      sold_out: "이 시리즈는 준비된 수량이 모두 소진됐어요.",
      closed: "이 시리즈는 현재 운영이 종료되었어요.",
      not_found: "코드를 다시 확인해 주세요.",
      revoked: "사용이 중지된 코드예요."
    };
    toast(res && res.__err ? errText(res.__err) : (map[r] || "뽑기에 실패했어요. 다시 시도해 주세요."));
    // 서버 상태를 다시 읽어 화면을 맞춥니다.
    if (redeemed) {
      try {
        const again = await rpc("ck_redeem", { p_code: redeemed.code });
        if (again && again.ok) {
          redeemed = again;
          if (seriesOf(redeemed.series_id)) seriesOf(redeemed.series_id).remaining = Number(again.series_remaining) || 0;
        }
      } catch (e) { /* ignore */ }
    }
    await loadSeries();
    if (selectedSid) await loadLineup(selectedSid);
    renderHome();
    return;
  }

  // 성공: 로컬 상태 갱신
  redeemed.left = Number(res.left) || 0;
  redeemed.used = redeemed.tickets - redeemed.left;
  const s = seriesOf(res.series_id);
  if (s) s.remaining = Number(res.series_remaining) || 0;

  showResult(res);
  resetTicket();
  $("#stageHint").textContent = "티켓을 왼쪽으로 밀어 뜯어 주세요";
  loadSeries().then(() => renderHome());
  loadLineup(res.series_id);
}

/* ---------------- result ---------------- */
function showResult(res) {
  const isLast = res.grade === "last";
  const gradeEl = $("#resGrade");
  gradeEl.classList.toggle("small", isLast);
  gradeEl.innerHTML = (isLast ? "LAST" : esc(res.grade)) + "<span>상</span>";
  $("#resImg").src = res.img;
  $("#resImg").alt = res.name;
  $("#resName").textContent = res.name;
  $("#resMeta").textContent = `${res.series_vol}탄 ${res.series_short} · 참고가 ${fmt(res.value_krw)}원`;

  let bonusEl = $("#resBonus");
  if (!bonusEl) {
    bonusEl = document.createElement("div");
    bonusEl.id = "resBonus";
    bonusEl.className = "res-bonus";
    $(".res-info").appendChild(bonusEl);
  }
  if (res.bonus) {
    bonusEl.hidden = false;
    bonusEl.innerHTML = `<b>LAST상 추가 당첨</b><span>${esc(res.bonus.name)}</span>`;
  } else {
    bonusEl.hidden = true;
  }

  $("#resCode").textContent = "CODE " + res.code;
  const left = Number(res.left) || 0;
  const leftEl = $("#resLeft");
  leftEl.classList.toggle("done", left === 0);
  leftEl.innerHTML = left > 0 ? `남은 횟수 <b>${left}회</b>` : `코드 사용 완료`;

  const again = $("#btnAgain");
  const stockLeft = Number(res.series_remaining) || 0;
  if (left > 0 && stockLeft > 0) {
    again.hidden = false;
    again.textContent = `한 번 더 뽑기 · 남은 ${left}회`;
    $("#btnHome").textContent = "라인업 보기";
  } else {
    again.hidden = true;
    $("#btnHome").textContent = "확인";
  }

  spawnFx();
  showScreen("result");
}

function spawnFx() {
  const fx = $("#fx");
  fx.innerHTML = "";
  const colors = ["#ffcf3f", "#ff6a3d", "#ff5c9e", "#7aa2ff", "#4be0a0", "#ffffff"];
  for (let i = 0; i < 18; i++) {
    const el = document.createElement("i");
    el.style.left = 4 + Math.random() * 92 + "%";
    el.style.background = colors[i % colors.length];
    el.style.animationDelay = (Math.random() * .5).toFixed(2) + "s";
    el.style.setProperty("--dx", (Math.random() * 120 - 60).toFixed(0) + "px");
    el.style.setProperty("--rot", (Math.random() * 540 + 180).toFixed(0) + "deg");
    el.style.opacity = "0";
    fx.appendChild(el);
  }
}

/* ---------------- 약관 모달 ---------------- */
const LEGAL = {
  terms: {
    title: "이용약관",
    body: `
      <h3>제1조 (목적)</h3>
      <p>본 약관은 스튜디오 초연(이하 "운영자")이 네이버 스마트스토어에서 판매하는 실물 굿즈 교환권(이하 "교환권")에 부여된 교환코드를 본 교환코드 전용 페이지(이하 "페이지")에서 사용하는 조건을 정합니다.</p>

      <h3>제2조 (서비스의 성격)</h3>
      <p>① 이 페이지는 결제 기능이 없습니다. 교환권의 결제·배송·취소·환불은 모두 네이버 스마트스토어 주문 내역에서 처리됩니다.</p>
      <p>② 회원가입은 없습니다. 스마트스토어에서 받은 교환코드를 입력하면, 해당 코드에 배정된 횟수만큼 티켓이 열립니다.</p>
      <p>③ 티켓 1장에는 실제 실물 상품이 배정되어 있으며, 꽝(미당첨)은 없습니다. 상품의 종류·등급은 박스의 남은 수량을 가중치로 한 무작위 배정으로 결정됩니다.</p>

      <h3>제3조 (교환코드의 사용과 확정)</h3>
      <p>① 교환코드는 코드에 표시된 시리즈에서만 사용할 수 있으며, 코드에 적힌 횟수를 모두 사용하면 종료됩니다.</p>
      <p>② <b>티켓을 열어 상품의 종류·등급이 확정된 뒤에는 단순 변심에 따른 취소·환불이 제한됩니다</b>(전자상거래법 제17조 제2항). 확정 전(티켓을 열기 전)에는 스마트스토어 주문에서 취소할 수 있습니다.</p>
      <p>③ 상품 불량·오배송은 수령 후 확인 즉시 알려 주시면 동일 상품으로 교환하거나 환불해 드립니다.</p>
      <p>④ 시리즈의 준비 수량이 모두 소진되면 남은 코드는 사용할 수 없으며, 이 경우 미사용 코드 수량만큼 스마트스토어 주문에서 환불해 드립니다.</p>

      <h3>제4조 (라스트원상)</h3>
      <p>한 박스의 마지막 티켓을 연 분께 라스트원상 1점을 추가로 발송합니다. 지급 기준은 <b>스마트스토어 결제 순서가 아니라 페이지에서의 실제 티켓 사용 순서</b>입니다.</p>

      <h3>제5조 (배송)</h3>
      <p>확정된 상품은 코드 사용 완료 후 1~3영업일 내 주문하신 배송지로 발송됩니다. 한 주문의 코드를 모두 사용한 경우 합배송될 수 있습니다.</p>

      <h3>제6조 (금지행위)</h3>
      <p>타인의 교환코드 사용, 코드의 무단 복제·재판매, 자동화 프로그램을 이용한 비정상적 접근을 금지하며, 적발 시 해당 코드의 사용을 중지할 수 있습니다.</p>

      <h3>제7조 (문의·분쟁)</h3>
      <p>서비스 이용에 관한 문의는 네이버 스마트스토어 톡톡 또는 아래 고객센터로 연락해 주세요. 분쟁은 관계 법령 및 소비자분쟁해결기준에 따릅니다.</p>

      <h3>사업자 정보</h3>
      <p class="corp-mini">상호 스튜디오 초연(초연) · 대표 조미연 · 사업자등록번호 396-21-01389<br>
      통신판매업 신고 제2026-서울마포-1412호<br>
      서울특별시 마포구 마포대로 73, 에스케이허브그린 1714호<br>
      고객센터 02-716-7778 · 스마트스토어 톡톡</p>
      <p class="legal-foot">시행일 2026년 12월 9일</p>`
  },
  privacy: {
    title: "개인정보처리방침",
    body: `
      <p>스튜디오 초연(이하 "운영자")은 교환코드 전용 페이지(이하 "페이지")에서 비회원으로 교환코드를 사용하는 과정에서 아래와 같이 최소한의 정보만 처리합니다.</p>

      <h3>1. 처리하는 개인정보 항목</h3>
      <p>· 교환코드, 교환코드 사용 일시·횟수, 당첨 상품 정보<br>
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
      <p>교환코드 사용 기록의 열람·정정·삭제를 원하시면 네이버 스마트스토어 톡톡 또는 고객센터로 요청해 주세요. 요청 시 본인 확인 후 지체 없이 처리합니다.</p>

      <h3>7. 쿠키 등 자동 수집</h3>
      <p>페이지는 로그인·광고·추적 쿠키를 사용하지 않습니다. 동의 여부 등 화면 설정값만 이용자의 브라우저(로컬 저장소)에 저장되며 서버로 전송되지 않습니다.</p>

      <h3>8. 개인정보 보호책임자</h3>
      <p>조미연 · 고객센터 02-716-7778 · 네이버 스마트스토어 톡톡</p>
      <p class="legal-foot">공고일 2026년 12월 9일 · 시행일 2026년 12월 9일</p>`
  }
};

function openLegal(kind) {
  const d = LEGAL[kind];
  if (!d) return;
  $("#legalTitle").textContent = d.title;
  $("#legalBody").innerHTML = d.body;
  $("#legalModal").hidden = false;
  document.body.style.overflow = "hidden";
  $("#legalBody").scrollTop = 0;
}
function closeLegal() {
  $("#legalModal").hidden = true;
  document.body.style.overflow = "";
}

/* ---------------- admin ---------------- */
const ADMIN_KEY = "kujicode.admin.pin";
let adminPin = null;
let adminTab = "draws";
let admSid = null, admCount = 3, drawFilter = "all", codeQuery = "";
let lastIssued = null;
let adminBusy = false;

function adminPinLoad() {
  try { return sessionStorage.getItem(ADMIN_KEY) || null; } catch (e) { return null; }
}
function adminPinSave(p) { try { sessionStorage.setItem(ADMIN_KEY, p); } catch (e) {} }
function adminPinClear() { try { sessionStorage.removeItem(ADMIN_KEY); } catch (e) {} }

async function adminCall(fn, args) {
  const res = await rpc(fn, { p_pin: adminPin, ...args });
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
  $("#btnCopyCode").addEventListener("click", () => lastIssued && copyText(lastIssued.code, "코드를 복사했어요"));
  $("#btnCopyMsg").addEventListener("click", () => lastIssued && copyText(msgText(lastIssued), "톡톡 문구를 복사했어요"));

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
    if (adminTab === "codes") loadCodes();
  });
  $("#btnCodeSearch").addEventListener("click", () => { codeQuery = $("#codeQ").value.trim(); loadCodes(); });
  $("#codeQ").addEventListener("keydown", e => { if (e.key === "Enter") { codeQuery = $("#codeQ").value.trim(); loadCodes(); } });
  $("#drawList").addEventListener("click", onDrawListClick);
}

async function tryEnter() {
  try {
    const res = await rpc("ck_admin_login", { p_pin: adminPin });
    if (!res || !res.ok) return false;
    adminPinSave(adminPin);
    $("#adminGate").hidden = true;
    $("#adminPanel").hidden = false;
    await loadSeries();
    if (!admSid && SERIES.length) admSid = SERIES[0].id;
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
}

async function renderStats() {
  try {
    const s = await adminCall("ck_admin_stats", {});
    $("#admStats").innerHTML = `
      <div class="stat"><b>${s.issued_week}</b><span>이번 주 발급</span></div>
      <div class="stat hot"><b>${s.draws_today}</b><span>오늘 당첨</span></div>
      <div class="stat"><b>${s.ship_pending}</b><span>발송 전</span></div>`;
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
  }
}

function renderAdmPickers() {
  $("#admSeries").innerHTML = SERIES.map(s => `
    <button class="pick${s.id === admSid ? " on" : ""}" data-sid="${s.id}" type="button">
      <img src="${esc(s.cover)}" alt=""><span><i>${s.vol}탄</i>${esc(s.short)}</span>
    </button>`).join("") || `<div class="empty">시리즈를 불러오지 못했어요.</div>`;
  $$("#admSeries .pick").forEach(b => b.addEventListener("click", () => { admSid = b.dataset.sid; renderAdmPickers(); }));

  $("#admCount").innerHTML = [1, 3, 5, 10].map(n => `
    <button class="pick odd${n === admCount ? " on" : ""}" data-n="${n}" type="button"><b>${n}</b>회</button>`).join("");
  $$("#admCount .pick").forEach(b => b.addEventListener("click", () => { admCount = Number(b.dataset.n); renderAdmPickers(); }));

  if (lastIssued) renderIssued();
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
            <span class="gbadge${d.grade === "last" ? " last" : ""}" style="--gc:${GRADE_COLOR[d.grade] || "#c8c2d2"}">${esc(label)}</span>
            <b>${esc(d.prize_name)}</b>
          </div>
          <div class="d-sub"><span><code>${esc(d.code)}</code> · ${esc(d.buyer_name || "메모 없음")}</span><span>${esc(d.shop_order_no || "주문번호 없음")} · ${timeLabel(d.drawn_at)}</span></div>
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
  btn.disabled = true;
  btn.textContent = "발급 중…";
  const buyer = $("#admBuyer").value.trim();
  const order = $("#admOrder").value.trim();
  try {
    const res = await adminCall("ck_admin_issue", {
      p_series: admSid, p_tickets: admCount, p_buyer: buyer, p_order: order
    });
    if (!res || !res.ok) throw new Error("issue_failed");
    lastIssued = { code: res.code, sid: res.series_id, tickets: res.tickets, buyer, order };
    $("#admBuyer").value = "";
    $("#admOrder").value = "";
    renderIssued();
    $("#issued").scrollIntoView({ behavior: "smooth", block: "nearest" });
    toast("교환코드를 발급했어요");
    renderStats();
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else toast(errText(e));
  } finally {
    btn.disabled = false;
    btn.textContent = "교환코드 발급";
  }
}

function msgText(rec) {
  const s = seriesOf(rec.sid);
  const vol = s ? s.vol : "";
  const short = s ? s.short : "";
  return `[${CONFIG.operator}] 교환코드가 도착했어요

${vol}탄 ${short} · ${rec.tickets}회
코드  ${rec.code}

아래 주소를 열면 코드가 자동으로 입력됩니다.
▶ ${CONFIG.appUrl}?code=${rec.code}

뽑은 상품은 네이버 주문정보로 ${CONFIG.shipDays} 내 출고됩니다.`;
}

function renderIssued() {
  const el = $("#issued");
  if (!lastIssued) { el.hidden = true; return; }
  el.hidden = false;
  const s = seriesOf(lastIssued.sid);
  $("#issuedMeta").textContent = s ? `${s.vol}탄 ${s.short} · ${lastIssued.tickets}회` : `${lastIssued.tickets}회`;
  $("#issuedCode").textContent = lastIssued.code;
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
      return `<div class="drawitem codeitem">
        <div class="d-mid">
          <div class="d-top"><code class="ccode">${esc(c.code)}</code><b class="cuse${done ? " done" : ""}">${c.used}/${c.tickets}회</b></div>
          <div class="d-sub"><span>${c.series_vol}탄 ${esc(c.series_short)} · ${esc(c.buyer_name || "메모 없음")}</span><span>${esc(c.shop_order_no || "주문번호 없음")} · ${timeLabel(c.created_at)}</span></div>
        </div>
        <button class="mini-btn tiny" data-copy="${esc(c.code)}" type="button">복사</button>
      </div>`;
    }).join("");
    $$("#codeList [data-copy]").forEach(b => b.addEventListener("click", () => copyText(b.dataset.copy + `\n▶ ${CONFIG.appUrl}?code=` + b.dataset.copy, "코드와 링크를 복사했어요")));
  } catch (e) {
    if (String(e.message) === "bad_pin") onBadPin();
    else wrap.innerHTML = `<div class="empty">${esc(errText(e))}</div>`;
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
async function bootCustomer() {
  try { agreeOn = localStorage.getItem("kujicode.agree.v1") === "1"; } catch (e) { agreeOn = false; }

  $("#agreeChk").addEventListener("change", e => {
    agreeOn = e.target.checked;
    try { if (agreeOn) localStorage.setItem("kujicode.agree.v1", "1"); else localStorage.removeItem("kujicode.agree.v1"); } catch (err) {}
    renderStage();
    if (agreeOn) toast("티켓을 뜯을 수 있어요");
  });

  const input = $("#codeInput");
  input.addEventListener("input", () => {
    input.value = normalize(input.value);
    if (redeemed && redeemed.code !== input.value) {
      redeemed = null;
      renderStage();
      $("#codeMsg").hidden = true;
    }
    $("#codeClear").hidden = input.value.length === 0;
    try { input.setSelectionRange(input.value.length, input.value.length); } catch (e) {}
  });
  input.addEventListener("keydown", e => { if (e.key === "Enter") verifyCode(false); });
  $("#codeClear").addEventListener("click", () => {
    input.value = "";
    $("#codeClear").hidden = true;
    redeemed = null;
    renderStage();
    $("#codeMsg").hidden = true;
    input.focus();
  });
  $("#btnVerify").addEventListener("click", () => verifyCode(false));

  const wrap = $("#tearWrap");
  wrap.addEventListener("pointerdown", e => { beginTear(e); });
  wrap.addEventListener("pointermove", moveTear);
  window.addEventListener("pointerup", endTear);
  window.addEventListener("pointercancel", () => { drag = null; resetTear(); });

  $("#resClose").addEventListener("click", () => { renderHome(); showScreen("home"); });
  $("#btnHome").addEventListener("click", () => { renderHome(); showScreen("home"); });
  $("#btnAgain").addEventListener("click", () => {
    renderHome();
    showScreen("home");
    setTimeout(() => $("#stage").scrollIntoView({ behavior: "smooth", block: "center" }), 60);
  });

  // 약관 모달
  $$("[data-legal]").forEach(a => a.addEventListener("click", e => {
    e.preventDefault();
    openLegal(a.dataset.legal);
  }));
  $("#legalClose").addEventListener("click", closeLegal);
  $("#legalModal").addEventListener("click", e => { if (e.target.id === "legalModal") closeLegal(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#legalModal").hidden) closeLegal(); });

  renderSeries();
  renderLineup();
  showScreen("home");

  await loadSeries();
  if (selectedSid) await loadLineup(selectedSid);
  renderHome();

  const c = params.get("code");
  if (c) {
    input.value = normalize(c);
    $("#codeClear").hidden = false;
    setTimeout(async () => {
      const ok = await verifyCode(true);
      if (ok) toast("코드가 확인되었습니다");
    }, 120);
  }
}

function boot() {
  if (params.get("admin") === "1") {
    bootAdmin();
  } else {
    bootCustomer();
  }
}

document.addEventListener("DOMContentLoaded", boot);
