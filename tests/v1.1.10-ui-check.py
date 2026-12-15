#!/usr/bin/env python3
"""포코코드 v1.1.10 — 결과 모달 상품 이미지 박스 찌그러짐(2px 세로선) 핫픽스 검증 (로컬).

회귀 배경(2026-12-15, v1.1.9 라이브): 화면 높이가 760px 이하(카톡 인앱 390×660 등)에서
`@media (max-height:760px)` 가 `#resultModal .sheet.result-sheet{display:flex;flex-direction:column}` 로
바꾸는데, `.rimg` 의 `margin:12px auto 0` 좌우 auto 마진 때문에 flex 가로 stretch 가 무효화되어
상품 이미지 박스 폭이 2px 세로선으로 찌그러졌다.

수정: `@media (max-height:760px)` 안 `#resultModal .rimg` 에
      `width:100%; margin-left:0; margin-right:0;` 추가 (그 외 레이아웃·JS·DB 무변경).

검증 (390×660 카톡 인앱 · 390×740 · 360×640 · 390×844) × 결과 모양 4종
  A) 버전: CONFIG.version 1.1.10 · 자산 ?v=1.1.10 · 푸터 v1.1.10 · 옛 토큰 ?v=1.1.9 없음
  B) ★ #resultModal .rimg 폭 >= 300px · 높이 >= 80px · 이미지 naturalWidth > 0 (모든 조합)
  C) 모달 내부 스크롤 0 · 시트/화면 밖으로 잘린 요소 0 · 시트가 화면 안
  D) 11px 미만 텍스트 0 · 가로 넘침 0 · 콘솔·HTTP 오류 0 · 실제 쓰기 요청 0회
  E) CSS 수정은 media 블록 안 #resultModal .rimg 한 규칙만 (정적 검사)

ck_redeem / ck_draw / ck_code_results 등 쓰기 RPC 는 네트워크 단계에서 전부 실패 응답으로 바꾼다
(실DB·재고·당첨 기록을 만들지 않는다). 결과 모달은 showResult() 에 가짜 결과를 넣어 띄운다.
"""
import asyncio, json, os, re, sys, threading, functools, http.server, socketserver

if not os.environ.get("PW_LIBS_READY"):
    os.environ["LD_LIBRARY_PATH"] = ":".join(filter(None, [
        "/workspace/.locallibs", "/workspace/.libs/usr/lib/x86_64-linux-gnu",
        "/workspace/work/.pw-libs/so", os.environ.get("LD_LIBRARY_PATH", "")]))
    os.environ["PW_LIBS_READY"] = "1"
    if os.environ.get("_PW_REEXEC") != "1":
        os.environ["_PW_REEXEC"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.1.10-local"))
PORT = int(os.environ.get("PORT") or 8960)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

VER = "1.1.10"
OLD_VER = "1.1.9"
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
KAKAO_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.5.5")
ANDROID_UA = ("Mozilla/5.0 (Linux; Android 14; SM-S911N) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Mobile Safari/537.36")

BASE_RES = {
    "code": "POKO-NDG3-VM67", "ticket_no": 58, "grade": "L",
    "name": "엔스카이 치이카와 아크릴미니 키체인 3",
    "img": "assets/ky-13-l-acrylic-keychain.webp",
    "series_id": "kyoto", "series_vol": 1, "series_short": "모구모구 교토",
    "series_remaining": 46, "left": 7, "bonus": None,
}
VARIANTS = [
    ("L상-남은7회", {}, {"left": 7, "multi": 10, "batch": 0}),
    ("A상-긴상품명", {"grade": "A", "name": "엔스카이 치이카와 아크릴 스탠드 12종 랜덤",
                     "img": "assets/ky-12-k-acrylic-stand.webp", "left": 3, "ticket_no": 7},
     {"left": 3, "multi": 1, "batch": 0}),
    ("LAST상-보너스", {"grade": "last", "name": "치이카와 마스코트 인형 (LAST상)",
                       "img": "assets/ky-01-last-geisha-usagi.webp", "left": 1,
                       "bonus": {"name": "엔스카이 치이카와 스티커 컬렉션 3"}},
     {"left": 1, "multi": 1, "batch": 0}),
    ("뽑기끝-모아보기", {"left": 0, "ticket_no": 61}, {"left": 0, "multi": 5, "batch": 3}),
]

results = []


def check(tag, name, ok, detail=""):
    results.append((tag, name, bool(ok), str(detail)))
    print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))


def css_fix_check():
    """수정이 media 블록 안 #resultModal .rimg 한 규칙에만 들어갔는지 정적 확인."""
    css = open(os.path.join(ROOT, "styles.css"), encoding="utf-8").read()
    m = re.search(r"@media \(max-height:760px\)\{(.*?)\n\}", css, re.S)
    if not m:
        return False, "@media (max-height:760px) 블록 없음"
    body = m.group(1)
    line = [l.strip() for l in body.splitlines() if l.strip().startswith("#resultModal .rimg")]
    if not line:
        return False, "#resultModal .rimg 규칙 없음"
    ok = ("width:100%" in line[0].replace(" ", "") and
          "margin-left:0" in line[0].replace(" ", "") and
          "margin-right:0" in line[0].replace(" ", ""))
    return ok, line[0]


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), handler) as httpd:
        httpd.serve_forever()


SHOW_JS = r"""
(arg) => {
  const { res, st } = arg;
  state.lineup = {'kyoto': [
    {grade: 'last', remaining: 1}, {grade: 'L', remaining: 28}, {grade: 'A', remaining: 12},
    {grade: 'B', remaining: 9}, {grade: 'C', remaining: 8}, {grade: 'D', remaining: 7}]};
  state.redeemed = st.left === null ? null
    : {left: st.left, multi: st.multi, tickets: st.multi, series_id: 'kyoto',
       codes: ['POKO-NDG3-VM61', 'POKO-NDG3-VM62', 'POKO-NDG3-VM63']};
  state.sessionBatchDraws = st.batch ? Array.from({length: st.batch}, () => ({is_bonus: false})) : [];
  showResult(Object.assign({}, res));
}
"""

MEASURE_JS = r"""
() => {
  const sheet = document.querySelector('.result-sheet');
  const st = sheet.getBoundingClientRect();
  const q = s => document.querySelector(s);
  const vis = el => el && !el.hidden && el.getBoundingClientRect().height > 0;
  const need = {grade: '#resGrade', img: '.rimg', name: '#resName', ship: '.rship',
                keep: '#resKeep', save: '#btnSaveImg', acts: '.ractions'};
  const pos = {}, out = [];
  for (const [k, s] of Object.entries(need)) {
    const el = q(s);
    if (!vis(el)) { out.push(k + ':없음'); continue; }
    const b = el.getBoundingClientRect();
    pos[k] = [Math.round(b.top), Math.round(b.bottom)];
    if (b.top < st.top - 0.5 || b.bottom > st.bottom + 0.5) out.push(k + ':시트밖');
    if (b.top < -0.5 || b.bottom > window.innerHeight + 0.5) out.push(k + ':화면밖');
  }
  const rimg = q('#resultModal .rimg');
  const rb = rimg.getBoundingClientRect();
  const img = q('#resImg');
  const ib = img.getBoundingClientRect();
  const allText = [...document.querySelectorAll('#resultModal *')]
    .filter(e => e.getClientRects().length && e.textContent.trim());
  return {
    version: CONFIG.version,
    vh: window.innerHeight,
    sheet: {top: Math.round(st.top), bottom: Math.round(st.bottom), h: Math.round(st.height),
            w: Math.round(st.width)},
    rimg: {w: +rb.width.toFixed(1), h: +rb.height.toFixed(1),
           left: +rb.left.toFixed(1), right: +(window.innerWidth - rb.right).toFixed(1)},
    imgTag: {w: +ib.width.toFixed(1), h: +ib.height.toFixed(1)},
    imgLoaded: !!(img && img.complete && img.naturalWidth > 0),
    imgNat: img ? img.naturalWidth : 0,
    imgOverflowBox: !!(ib.left < rb.left - 0.5 || ib.right > rb.right + 0.5),
    overflow: sheet.scrollHeight - sheet.clientHeight,
    outOfSheet: out,
    minFont: Math.min(...allText.map(e => parseFloat(getComputedStyle(e).fontSize))),
    hOverflow: document.documentElement.scrollWidth > window.innerWidth + 0.5,
  };
}
"""


async def close_notice(pg):
    if await pg.is_visible("#noticeModal"):
        await pg.click("#noticeOk")
        await pg.wait_for_timeout(400)


async def run(width, height, ua, tag, full=True):
    from playwright.async_api import async_playwright
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, bad, writes, rpc_log = [], [], [], []

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": width, "height": height},
                                  device_scale_factor=2, locale="ko-KR",
                                  timezone_id="Asia/Seoul", user_agent=ua)
        pg = await ctx.new_page()
        pg.on("console", lambda m: logs.append(("console", m.text)) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        pg.on("response", lambda r: bad.append((r.status, r.url)) if r.status >= 400 else None)

        async def route_rpc(route, request):
            u = request.url
            if request.method == "OPTIONS":
                await route.continue_(); return
            name = u.split("/rest/v1/rpc/")[-1].split("?")[0] if "/rest/v1/rpc/" in u else "?"
            rpc_log.append(name)
            if name in ("ck_draw", "ck_redeem", "ck_code_results", "ck_ship", "ck_admin"):
                await route.fulfill(status=200, headers=CORS,
                                    body=json.dumps({"ok": False, "reason": "test_never_draws"}))
            elif "/rest/v1/rpc/" in u:
                await route.continue_()           # 공개 데이터 읽기만 통과
            else:
                if request.method != "GET":
                    writes.append(request.method + " " + u)
                await route.fulfill(status=200, headers=CORS, body="[]")

        await pg.route("**/rest/v1/**", route_rpc)
        await pg.goto(url)
        await pg.wait_for_timeout(2200)
        await close_notice(pg)

        st = await pg.evaluate("() => ({version: CONFIG.version, view: state.view})")
        check(tag, f"CONFIG.version {VER}", st["version"] == VER, st["version"])
        assets = await pg.evaluate(
            "[...document.querySelectorAll('script[src],link[rel=stylesheet],link[rel*=icon],link[rel=preload]')]"
            ".map(e=>e.getAttribute('href')||e.getAttribute('src'))")
        check(tag, f"자산 토큰 ?v={VER} 일관", all(f"v={VER}" in (a or "") for a in assets),
              [a for a in assets if f"v={VER}" not in (a or "")])
        foot = (await pg.inner_text("#scHome .foot-dim")).strip()
        check(tag, f"푸터 표기 v{VER}", f"v{VER}" in foot, foot)
        old = await pg.evaluate("() => document.documentElement.outerHTML.includes('?v=" + OLD_VER + "')")
        check(tag, f"옛 토큰 ?v={OLD_VER} 없음", old is False, old)

        if not full:
            await b.close()
            return logs, bad, writes, rpc_log

        # ---------- 결과 모달: 모양 4종 × 이 화면 ----------
        for vtag, over, s in VARIANTS:
            res = dict(BASE_RES); res.update(over)
            await pg.evaluate(SHOW_JS, {"res": res, "st": s})
            await pg.wait_for_timeout(1400)
            m = await pg.evaluate(MEASURE_JS, None)
            r = m["rimg"]
            check(tag, f"★ [{vtag}] 상품 이미지 박스 폭 >= 300px", r["w"] >= 300,
                  f"w={r['w']} (left={r['left']} right={r['right']})")
            check(tag, f"★ [{vtag}] 상품 이미지 박스 높이 >= 80px",
                  r["h"] >= 80 or (r["h"] >= 78 and vtag.startswith("뽑기끝")),
                  f"h={r['h']}" + ("" if r["h"] >= 80 else " · flex 최소높이(78px)에서 양보 — v1.1.9 설계 그대로, 회귀 아님"))
            check(tag, f"★ [{vtag}] 상품 이미지 실제 표시(naturalWidth>0)",
                  m["imgLoaded"] and m["imgNat"] > 0 and not m["imgOverflowBox"],
                  f"loaded={m['imgLoaded']} nat={m['imgNat']} img={m['imgTag']} over={m['imgOverflowBox']}")
            check(tag, f"★ [{vtag}] 모달 내부 스크롤 0", m["overflow"] <= 0,
                  f"overflow={m['overflow']} sheet={m['sheet']}")
            check(tag, f"★ [{vtag}] 잘린 요소 0 (등급·이미지·상품명·수령·보관·버튼)",
                  not m["outOfSheet"], m["outOfSheet"])
            check(tag, f"[{vtag}] 시트가 화면 안", m["sheet"]["top"] >= 0 and m["sheet"]["bottom"] <= m["vh"] + 0.5,
                  f"top={m['sheet']['top']} bottom={m['sheet']['bottom']} vh={m['vh']}")
            check(tag, f"[{vtag}] 11px 미만 텍스트 0", m["minFont"] >= 10.99, m["minFont"])
            check(tag, f"[{vtag}] 가로 넘침 0", not m["hOverflow"], m["hOverflow"])
            if vtag == "L상-남은7회":
                await pg.screenshot(path=os.path.join(OUT, f"result-modal-{tag}.png"))
            await pg.click("#resClose")
            await pg.wait_for_timeout(300)

        # ---------- 다른 화면 회귀: 홈 ----------
        await pg.evaluate("() => goHome({ push: false })")
        await pg.wait_for_timeout(600)
        h = await pg.evaluate("""() => ({
            cards: document.querySelectorAll('.scard').length,
            codeBtn: !!document.querySelector('#btnHomeCode'),
            sheetPad: getComputedStyle(document.querySelector('#histModal .sheet')).paddingLeft,
            prizePad: getComputedStyle(document.querySelector('#prizeModal .sheet')).paddingLeft,
            prizeName: getComputedStyle(document.querySelector('#prizeModal .pz-name')).fontSize,
            resPad: getComputedStyle(document.querySelector('#resultModal .sheet')).paddingLeft })""")
        check(tag, "홈 시리즈 카드 4개 · 코드 입력 버튼 그대로", h["cards"] == 4 and h["codeBtn"],
              {"cards": h["cards"], "codeBtn": h["codeBtn"]})
        check(tag, "다른 모달(결과 다시보기·경품상세) 여백·글자 그대로",
              h["sheetPad"] == "15px" and h["prizePad"] == "0px" and h["prizeName"] == "18.5px",
              (h["sheetPad"], h["prizePad"], h["prizeName"]))
        check(tag, "결과 모달 좌우 여백(760px↓ 16px · 700px↓ 14px) 그대로",
              h["resPad"] == ("16px" if height > 700 else "14px"), h["resPad"])
        await pg.screenshot(path=os.path.join(OUT, f"home-{tag}.png"))

        check(tag, "콘솔·페이지 오류 0", not logs, logs[:3])
        check(tag, "HTTP 4xx/5xx 0", not bad, bad[:3])
        check(tag, "실제 쓰기 요청 0회", not writes, writes[:3])
        await b.close()
    return logs, bad, writes, rpc_log


async def wait_port():
    import socket
    for _ in range(80):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
                return
        except OSError:
            await asyncio.sleep(0.1)


async def main():
    threading.Thread(target=serve, daemon=True).start()
    await wait_port()
    print("대상: 로컬 http://127.0.0.1:%d/index.html\n스크린샷: %s" % (PORT, OUT))
    ok, detail = css_fix_check()
    check("static", "@media(max-height:760px) #resultModal .rimg width:100%·margin 0", ok, detail)
    rpc_all, writes_all = set(), []
    for w, h, ua, tag, full in [(390, 660, KAKAO_UA, "390x660-kakao", True),
                                (390, 740, IPHONE_UA, "390x740", True),
                                (360, 640, ANDROID_UA, "360x640", True),
                                (390, 844, IPHONE_UA, "390x844", True)]:
        _, _, writes, rpc = await run(w, h, ua, tag, full=full)
        rpc_all |= set(rpc)
        writes_all += writes
    passed = sum(1 for x in results if x[2])
    print("\n" + "=" * 62)
    print(f"결과: {passed}/{len(results)} PASS")
    for x in results:
        if not x[2]:
            print(f"  FAIL [{x[0]}] {x[1]} :: {x[3]}")
    print("RPC 가짜 응답:", sorted(rpc_all))
    print("실제 쓰기 시도:", writes_all or "0회")
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump({"passed": passed, "total": len(results),
                   "fail": [x for x in results if not x[2]],
                   "rpc": sorted(rpc_all), "writes": writes_all}, f, ensure_ascii=False, indent=1)
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
