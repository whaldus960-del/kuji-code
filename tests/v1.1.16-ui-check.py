#!/usr/bin/env python3
"""포코코드 v1.1.16 — 이벤트 모달 A안(공식 사진 썸네일) + 교차검수 3건 수정 검증.

확인 항목
 · 버전: CONFIG.version 1.1.16 · index.html/manifest 의 ?v= 전부 1.1.16 (1.1.15 잔재 0)
 · 이벤트 모달 A안: `.event-rows.with-th` 3줄 · 사진 2장 실제 로드 · B안(.ev-hero)/C안(.ev-ph) 규칙 없음
 · 390×844 / 360×640 — 모달 사진 2장 로드, 시트 스크롤 없음(571/519 근처), 가로 넘침 0, 11px 미만 0(해시 모달 제외)
 · 수정 1: #code= 딥링크 + ck_redeem not_found → 모달에 「등록되지 않은 코드예요」 문구 표시
 · 수정 2: 「입문추천」 배지 11px·18px, 카드 넘침 0
 · 수정 3: 360 배너 제목 `(소진 시 종료)` 한 덩어리(줄바꿈 없음)
 · 콘솔/HTTP 오류 0

읽기 전용: ck_track 은 로컬 200 으로 가로채 서버 전송 0, ck_redeem 은 not_found 응답만,
ck_draw·ck_queue_* 같은 쓰기 RPC 는 호출돼도 로컬에서 막는다(서버 전송 0).

  python3 tests/v1.1.16-ui-check.py
  SHOT_DIR=... PORT=8977 python3 tests/v1.1.16-ui-check.py
"""
import asyncio, os, re, sys, threading, http.server, socketserver

if not os.environ.get("PW_LIBS_READY"):
    os.environ["LD_LIBRARY_PATH"] = ":".join(filter(None, [
        "/workspace/.locallibs", "/workspace/.libs/usr/lib/x86_64-linux-gnu",
        "/workspace/work/.pw-libs/so", os.environ.get("LD_LIBRARY_PATH", "")]))
    os.environ["PW_LIBS_READY"] = "1"
    if os.environ.get("_PW_REEXEC") != "1":
        os.environ["_PW_REEXEC"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)

from playwright.async_api import async_playwright

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.1.16-live"))
PORT = int(os.environ.get("PORT") or 8977)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)

PASS, FAIL = [], []
WRITES, READS = [], []


def ok(name, cond, detail=""):
    (PASS if cond else FAIL).append(name + ((" — " + str(detail)) if detail and not cond else ""))
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), lambda *a, **k: Handler(*a, directory=ROOT, **k))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


async def rpc_route(rt):
    """"ck_track = 로컬 200(서버 0) · ck_redeem = not_found · 쓰기 RPC = 로컬 차단 · 나머지 읽기 RPC = 통과."""
    name = (re.search(r"/rest/v1/rpc/([a-z_]+)", rt.request.url) or [None, ""])[1]
    if name == "ck_track":
        WRITES.append(name)
        return await rt.fulfill(status=200, content_type="application/json", body="{}")
    if name == "ck_redeem":
        WRITES.append(name)
        return await rt.fulfill(status=200, content_type="application/json",
                                body='{"ok":false,"reason":"not_found"}')
    if name in ("ck_draw", "ck_queue_join", "ck_queue_leave", "ck_admin_any"):
        WRITES.append(name)
        return await rt.fulfill(status=200, content_type="application/json",
                                body='{"ok":false,"reason":"blocked_in_test"}')
    if name:
        READS.append(name)
    return await rt.continue_()


# 모달 계측: 시트 스크롤/높이, 가로 넘침, 11px 미만 텍스트
MEASURE = """() => {
  const sheet = document.querySelector('#eventModal .event-sheet');
  const rows = [...document.querySelectorAll('#eventModal .event-rows li')];
  const imgs = [...document.querySelectorAll('#eventModal .ev-th img')];
  const small = [];
  document.querySelectorAll('#eventModal *').forEach(el => {
    if (!el.childNodes.length) return;
    const txt = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).length;
    if (!txt) return;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    if (fs < 11) small.push((el.className || el.tagName) + ' ' + fs + 'px');
  });
  return {
    hidden: document.querySelector('#eventModal').hidden,
    sheetW: sheet ? Math.round(sheet.getBoundingClientRect().width * 10) / 10 : null,
    sheetH: sheet ? Math.round(sheet.getBoundingClientRect().height * 10) / 10 : null,
    scrollDiff: sheet ? sheet.scrollHeight - sheet.clientHeight : null,
    rowCount: rows.length,
    thCount: document.querySelectorAll('#eventModal .ev-th').length,
    colCount: document.querySelectorAll('#eventModal .ev-col').length,
    imgSrc: imgs.map(i => i.currentSrc.split('/').pop()),
    imgLoaded: imgs.map(i => i.complete && i.naturalWidth > 0),
    imgBox: imgs.map(i => { const r = i.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; }),
    rowOverflow: rows.map(r => r.scrollWidth - r.clientWidth),
    titleNbRects: (() => { const n = document.querySelector('#eventTitle .ev-nb'); return n ? n.getClientRects().length : null; })(),
    titleNbText: (() => { const n = document.querySelector('#eventTitle .ev-nb'); return n ? n.textContent : null; })(),
    titleOverflow: (() => { const t = document.querySelector('#eventTitle'); return t ? t.scrollWidth - t.clientWidth : null; })(),
    docOverflow: document.documentElement.scrollWidth - window.innerWidth,
    small: small
  };
}"""

SMALL_PAGE = """() => {
  const out = [];
  document.querySelectorAll('body *').forEach(el => {
    if (el.closest('#fairModal')) return;   /* 해시 모달은 v1.1.13 잔여 — 이번 범위 밖 */
    if (el.closest('#eventModal')) return;  /* 이벤트 모달은 따로 잰다 */
    const txt = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).length;
    if (!txt) return;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    if (fs < 11) out.push((el.className || el.tagName) + ' ' + fs + 'px');
  });
  return out;
}"""

BANNER = """() => {
  const main = document.querySelector('#eventBanner .ev-main');
  const nb = document.querySelector('#eventBanner .ev-nb');
  const b = document.querySelector('#eventBanner');
  const r = b.getBoundingClientRect();
  return {
    text: main.textContent,
    nbText: nb ? nb.textContent : null,
    nbRects: nb ? nb.getClientRects().length : null,
    mainLines: Math.round(main.getBoundingClientRect().height / parseFloat(getComputedStyle(main).lineHeight)),
    ws: nb ? getComputedStyle(nb).whiteSpace : null,
    box: [Math.round(r.width), Math.round(r.height)],
    overflow: b.scrollWidth - b.clientWidth,
    docOverflow: document.documentElement.scrollWidth - window.innerWidth
  };
}"""

BADGE = """() => {
  const b = [...document.querySelectorAll('.scard .recbadge')][0];
  if (!b) return { none: true };
  const r = b.getBoundingClientRect();
  const stop = b.closest('.stop') || b.parentElement;
  const card = b.closest('.scard');
  return {
    text: b.textContent, fs: getComputedStyle(b).fontSize,
    box: [Math.round(r.width), Math.round(r.height)],
    stopOverflow: stop.scrollWidth - stop.clientWidth,
    cardOverflow: card ? card.scrollWidth - card.clientWidth : -1,
    label: (() => { const v = b.closest('.lft'); return v ? v.textContent : null; })(),
    docOverflow: document.documentElement.scrollWidth - window.innerWidth
  };
}"""


def new_ctx(p, vp):
    return p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])


async def run_page(browser, url, vp, tag, settle=1400):
    console_errors, http_errors = [], []
    ctx = await browser.new_context(viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=2,
                                    is_mobile=True, has_touch=True, timezone_id="Asia/Seoul",
                                    locale="ko-KR",
                                    user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                                                "Mobile/15E148 Safari/604.1"))
    page = await ctx.new_page()
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(str(e)))
    page.on("response", lambda r: http_errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    await ctx.route("**/rest/v1/rpc/*", rpc_route)
    await page.goto(url, wait_until="networkidle", timeout=60000)
    try:
        await page.wait_for_selector(".scard", timeout=15000)
    except Exception:
        pass
    await page.wait_for_timeout(settle)

    v = await page.evaluate("() => (typeof CONFIG !== 'undefined' ? CONFIG.version : 'none')")
    ok(f"{tag} 버전 CONFIG {v} == 1.1.16", v == "1.1.16", v)

    ban = await page.evaluate(BANNER)
    ok(f"{tag} 배너 문구 유지", ban["text"] == "🎁 선착순 30명 전원 증정 (소진 시 종료)", ban["text"])
    ok(f"{tag} `(소진 시 종료)` nowrap span", ban["nbText"] == "(소진 시 종료)" and ban["ws"] == "nowrap", ban["nbText"])
    ok(f"{tag} `(소진 시 종료)` 한 덩어리(1줄)", ban["nbRects"] == 1, ban["nbRects"])
    ok(f"{tag} 배너 가로 넘침 0", ban["overflow"] <= 1 and ban["docOverflow"] <= 1,
       f"{ban['overflow']}/{ban['docOverflow']}")
    print(f"   [{tag}] 배너 박스 {ban['box']} · 제목 {ban['mainLines']}줄")
    await page.screenshot(path=os.path.join(OUT, f"{tag}-01-home-top.png"))
    top = await page.evaluate("() => Math.max(0, document.querySelector('#eventBanner').getBoundingClientRect().top - 12)")
    await page.screenshot(path=os.path.join(OUT, f"{tag}-02-event-banner.png"),
                          clip={"x": 0, "y": top, "width": vp[0], "height": min(140, vp[1] - top)})

    badge = await page.evaluate(BADGE)
    ok(f"{tag} 입문추천 배지 11px", badge.get("fs") == "11px", badge)
    ok(f"{tag} 배지 높이 18px", badge.get("box", [0, 0])[1] == 18, badge.get("box"))
    ok(f"{tag} 배지·카드 가로 넘침 0",
       badge.get("stopOverflow", 99) <= 1 and badge.get("cardOverflow", 99) <= 1 and badge.get("docOverflow", 99) <= 1,
       badge)
    await page.evaluate("() => { const s=document.querySelector('#seriesSection'); if (s) window.scrollTo(0, s.getBoundingClientRect().top + window.scrollY - 70); }")
    await page.wait_for_timeout(500)
    await page.screenshot(path=os.path.join(OUT, f"{tag}-03-home-cards.png"))

    small_page = await page.evaluate(SMALL_PAGE)
    ok(f"{tag} 홈 11px 미만 0(해시 모달 제외)", len(small_page) == 0, small_page[:6])

    await page.evaluate("() => window.scrollTo(0,0)")
    await page.wait_for_timeout(250)
    await page.click("#eventBanner")
    await page.wait_for_selector("#eventModal:not([hidden])", timeout=8000)
    await page.wait_for_timeout(800)
    m = await page.evaluate(MEASURE)
    ok(f"{tag} 이벤트 모달 열림", m["hidden"] is False, m["hidden"])
    ok(f"{tag} 증정 3줄 · 썸네일 3칸 · 텍스트컬럼 3칸",
       m["rowCount"] == 3 and m["thCount"] == 3 and m["colCount"] == 3, m)
    ok(f"{tag} 사진 2장 실제 로드", m["imgLoaded"] == [True, True] and len(m["imgSrc"]) == 2,
       f"{m['imgSrc']} {m['imgLoaded']}")
    ok(f"{tag} 사진 src = 공식 썸네일",
       sorted(m["imgSrc"]) == ["badge-thumb-official.jpg", "lamp-thumb-official.jpg"], m["imgSrc"])
    ok(f"{tag} 증정 줄 가로 넘침 0", all(o <= 1 for o in m["rowOverflow"]), m["rowOverflow"])
    ok(f"{tag} 모달 가로 넘침 0", m["docOverflow"] <= 1, m["docOverflow"])
    ok(f"{tag} 모달 스크롤 없음(한 화면)", m["scrollDiff"] is not None and m["scrollDiff"] <= 1, m["scrollDiff"])
    ok(f"{tag} 모달 제목 `(소진 시 종료)` 한 덩어리",
       m["titleNbText"] == "(소진 시 종료)" and m["titleNbRects"] == 1 and m["titleOverflow"] <= 1,
       f"{m['titleNbText']} / {m['titleNbRects']} / {m['titleOverflow']}")
    ok(f"{tag} 모달 11px 미만 0", len(m["small"]) == 0, m["small"])
    print(f"   [{tag}] 시트 {m['sheetW']}x{m['sheetH']} · 사진 {m['imgBox']} · scrollDiff {m['scrollDiff']}")
    await page.screenshot(path=os.path.join(OUT, f"{tag}-04-event-modal.png"))
    sheet_top = await page.evaluate("() => Math.max(0, document.querySelector('#eventModal .event-sheet').getBoundingClientRect().top - 6)")
    await page.screenshot(path=os.path.join(OUT, f"{tag}-05-event-modal-sheet.png"),
                          clip={"x": 0, "y": sheet_top, "width": vp[0], "height": min(m["sheetH"] + 12, vp[1] - sheet_top)})
    await page.click("#eventClose")
    await page.wait_for_timeout(300)

    ok(f"{tag} 콘솔 오류 0", len(console_errors) == 0, console_errors[:3])
    real_http = [e for e in http_errors if "favicon" not in e]
    ok(f"{tag} HTTP 오류 0", len(real_http) == 0, real_http[:3])
    await ctx.close()
    return m, ban, badge


async def run_deeplink(browser, base_url, tag):
    """#code= 딥링크 + ck_redeem not_found → 모달에 오류 문구가 남는지."""
    console_errors = []
    ctx = await browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                    is_mobile=True, has_touch=True, timezone_id="Asia/Seoul",
                                    locale="ko-KR",
                                    user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                                                "Mobile/15E148 Safari/604.1"))
    page = await ctx.new_page()
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(str(e)))
    await ctx.route("**/rest/v1/rpc/*", rpc_route)
    await page.goto(base_url + "#code=POKO-TEST-1234", wait_until="networkidle", timeout=60000)
    try:
        await page.wait_for_selector("#codeModal:not([hidden])", timeout=20000)
    except Exception as e:
        ok(f"{tag} 딥링크 실패 모달 열림", False, str(e)[:140])
        await ctx.close()
        return
    await page.wait_for_timeout(1200)
    st = await page.evaluate("""() => {
      const m = document.querySelector('#codeMsg');
      return {
        modalOpen: !document.querySelector('#codeModal').hidden,
        msgHidden: m.hidden, msgClass: m.className,
        msgText: m.innerText.replace(/\\s+/g, ' ').trim(),
        input: document.querySelector('#codeInput').value,
        noticeOpen: !document.querySelector('#noticeModal').hidden
      };
    }""")
    ok(f"{tag} 딥링크 실패 시 코드 모달 열림", st["modalOpen"] and not st["noticeOpen"], st)
    ok(f"{tag} 딥링크 실패 오류 문구 표시",
       st["msgHidden"] is False and "등록되지 않은 코드예요" in st["msgText"], st)
    ok(f"{tag} 오류 문구가 err 스타일", "err" in st["msgClass"], st["msgClass"])
    ok(f"{tag} 입력한 코드 유지", st["input"] == "POKO-TEST-1234", st["input"])
    await page.screenshot(path=os.path.join(OUT, f"{tag}-09-fromcode-fail.png"))
    ok(f"{tag} 딥링크 콘솔 오류 0", len(console_errors) == 0, console_errors[:3])
    await ctx.close()


async def main():
    httpd = serve()
    url = f"http://127.0.0.1:{PORT}/"

    idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    man = open(os.path.join(ROOT, "manifest.webmanifest"), encoding="utf-8").read()
    appjs = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
    css = open(os.path.join(ROOT, "styles.css"), encoding="utf-8").read()

    ok("S1 CONFIG.version 1.1.16", re.search(r'version:\s*"1\.1\.16"', appjs) is not None)
    ok("S2 index.html ?v=1.1.16 · 1.1.15 잔재 0",
       "?v=1.1.16" in idx and "?v=1.1.15" not in idx, re.findall(r"\?v=1\.1\.1[0-9]", idx)[:3])
    ok("S3 manifest ?v=1.1.16 · 1.1.15 잔재 0", "?v=1.1.16" in man and "?v=1.1.15" not in man)
    ok("S4 app.js·styles.css 1.1.15 잔재 0", "1.1.15" not in appjs and "1.1.15" not in css)
    ok("S5 이벤트 모달 = A안(with-th)", 'class="event-rows with-th"' in idx)
    ok("S6 공식 썸네일 파일 참조",
       "assets/event/lamp-thumb-official.jpg" in idx and "assets/event/badge-thumb-official.jpg" in idx)
    for f in ("lamp-thumb-official.jpg", "badge-thumb-official.jpg"):
        p = os.path.join(ROOT, "assets", "event", f)
        ok(f"S7 assets/event/{f} 존재", os.path.exists(p) and os.path.getsize(p) > 10000,
           os.path.getsize(p) if os.path.exists(p) else "missing")
    ok("S8 styles.css A안 규칙", ".event-rows.with-th" in css and ".ev-th{" in css and ".ev-col{" in css)
    ok("S9 B안(.ev-hero)/C안(.ev-ph) 규칙 없음", ".ev-hero" not in css and ".ev-ph" not in css)
    ok("S10 미리보기 CSS 링크 없음", "v1116-preview" not in idx)
    ok("S11 문구 유지(3줄)",
       "치이카와 미니 구름 무드등" in idx and "먼작귀 오마모리 랜덤 캔뱃지" in idx and "무료배송 (~12월 27일)" in idx)
    ok("S12 keepMsg 딥링크 수정", "openCodeModal({ keepMsg: true }, true)" in appjs and "opts.keepMsg" in appjs)
    ok("S13 recbadge 11px·18px",
       re.search(r"\.scard \.recbadge\{[^}]*height:18px", css) is not None
       and re.search(r"\.scard \.recbadge\{[^}]*font-size:11px", css) is not None)
    ok("S14 배너 ev-nb nowrap 규칙", ".ev-main .ev-nb{white-space:nowrap}" in css and "ev-nb" in idx)

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
        await run_page(b, url, (390, 844), "390x844")
        await run_page(b, url, (360, 640), "360x640")
        await run_deeplink(b, url, "390x844")
        await b.close()
    httpd.shutdown()

    print(f"\n쓰기 RPC(전부 로컬 가로챔, 서버 전송 0): {sorted(set(WRITES))}")
    print(f"읽기 RPC(서버 통과): {sorted(set(READS))}")
    print(f"\n== {len(PASS)}/{len(PASS)+len(FAIL)} PASS ==")
    if FAIL:
        print("FAIL:")
        for f in FAIL:
            print(" -", f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
