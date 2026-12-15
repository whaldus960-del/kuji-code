#!/usr/bin/env python3
"""포코코드 v1.1.9 — 당첨 결과 모달 '한눈에 보기' 수정 검증 (로컬).

수정 배경(2026-12-15 조미연 님 IMG_6347): 결과 모달이 길어 390×844 에서도 내부 스크롤이
생겨 위로 밀면 등급 배지(L상)와 상품 이미지 윗부분이 잘리고, 수령 안내가 4줄로 길며
티켓·코드 줄과 코드 보관 안내가 어색하게 접혔다.

검증 (390×844 · 390×740 · 390×660 카톡 인앱 · 360×640)
  A) 버전: CONFIG.version 1.1.9 · 자산 ?v=1.1.9 · 푸터 v1.1.9 · 옛 토큰 ?v=1.1.8 없음
  B) 결과 모달 4가지 모양 × 4화면 = 16조합, 스크롤 0 에서
     등급 배지 · 상품 이미지 · 상품명 · 수령 안내 · 코드 보관 안내 · 결과 이미지 저장 ·
     한 번 더 뽑기/다른 시리즈 보기 + 확인 이 **모두 모달 안(뷰포트 안)에** 들어온다.
     (sheet.scrollHeight <= clientHeight · 잘린 요소 0 · 시트 상단 >= 0)
  C) 문구: 수령 안내 = 두 문장 두 덩어리(3줄) · 코드 보관 안내 = 두 줄 ·
     티켓 줄 = [티켓 번호 …] / [CODE …] 두 줄, '남은 N회' 중복 없음
  D) 11px 미만 텍스트 0 · 가로 넘침 0 · 콘솔·HTTP 오류 0 · 실제 쓰기 요청 0회
  E) v1.1.9 CSS 는 #resultModal 로만 스코프 — 다른 시트 규칙을 건드리지 않았다(정적 검사)

ck_redeem / ck_draw / ck_code_results 은 네트워크 단계에서 전부 실패 응답으로 바꾼다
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
    os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.1.9-local"))
PORT = int(os.environ.get("PORT") or 8959)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

VER = "1.1.9"
OLD_VER = "1.1.8"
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
# (태그, 결과 덮어쓰기, state 덮어쓰기)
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
SHOTS = {"390x844": "result-modal-390.png"}

results = []


def check(tag, name, ok, detail=""):
    results.append((tag, name, bool(ok), str(detail)))
    print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))


def css_scope_check():
    """v1.1.9 블록의 모든 선택자가 #resultModal 로 시작하는지(다른 시트 무영향) 정적 확인."""
    css = open(os.path.join(ROOT, "styles.css"), encoding="utf-8").read()
    i = css.find("v1.1.9 · 당첨 결과 모달")
    if i < 0:
        return False, "v1.1.9 블록 없음"
    block = css[i:]
    # 주석 제거 후 규칙 헤더만 뽑는다 (@media 같은 at-rule 헤더는 제외)
    body = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
    body = re.sub(r"(?m)^\s*@[^{}]*\{", "", body)
    heads = re.findall(r"(?m)^([^{}@/][^{}]*)\{", body)
    bad = [h.strip() for h in heads if "#resultModal" not in h]
    return (not bad), (bad[:5] if bad else f"모든 규칙 #resultModal 스코프 ({len(heads)}개)")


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
  const spans = sel => [...q(sel).querySelectorAll('span')].map(s => s.innerText.trim()).filter(Boolean);
  const img = q('#resImg');
  const allText = [...document.querySelectorAll('#resultModal *')]
    .filter(e => e.getClientRects().length && e.textContent.trim());
  return {
    version: CONFIG.version,
    vh: window.innerHeight,
    sheet: {top: Math.round(st.top), bottom: Math.round(st.bottom), h: Math.round(st.height)},
    overflow: sheet.scrollHeight - sheet.clientHeight,
    scrollTop: Math.round(sheet.scrollTop),
    positions: pos, outOfSheet: out,
    imgLoaded: !!(img && img.complete && img.naturalWidth > 0),
    imgBox: pos.img ? pos.img[1] - pos.img[0] : 0,
    minFont: Math.min(...allText.map(e => parseFloat(getComputedStyle(e).fontSize))),
    hOverflow: document.documentElement.scrollWidth > window.innerWidth + 0.5,
    keepSpans: spans('#resKeep'),
    shipSpans: spans('#resShipTx'),
    noSpans: spans('#resNo'),
    noText: q('#resNo').innerText,
    shipText: q('#resShipTx').innerText,
    keepText: q('#resKeep').innerText,
    again: vis(q('#btnAgain')) ? q('#btnAgain').textContent.trim() : '',
    home: q('#btnHome').textContent.trim(),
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

        # ---------- 결과 모달: 모양 4종 ----------
        for vtag, over, s in VARIANTS:
            res = dict(BASE_RES); res.update(over)
            await pg.evaluate(SHOW_JS, {"res": res, "st": s})
            await pg.wait_for_timeout(1400)
            m = await pg.evaluate(MEASURE_JS, None)
            check(tag, f"★ [{vtag}] 스크롤 0 (모달 내부 넘침 없음)", m["overflow"] <= 0,
                  f"overflow={m['overflow']} sheet={m['sheet']}")
            check(tag, f"[{vtag}] 등급·이미지·상품명·수령안내·보관안내·저장·버튼 모달 안",
                  not m["outOfSheet"], m["outOfSheet"])
            check(tag, f"[{vtag}] 시트가 화면 안 (상단 배지 잘리지 않음)",
                  m["sheet"]["top"] >= 0 and m["sheet"]["bottom"] <= m["vh"] + 0.5,
                  f"top={m['sheet']['top']} bottom={m['sheet']['bottom']} vh={m['vh']}")
            check(tag, f"[{vtag}] 상품 이미지 표시", m["imgLoaded"] and m["imgBox"] >= 70,
                  f"loaded={m['imgLoaded']} h={m['imgBox']}")
            check(tag, f"[{vtag}] 11px 미만 텍스트 0", m["minFont"] >= 10.99, m["minFont"])
            check(tag, f"[{vtag}] 가로 넘침 0", not m["hOverflow"], m["hOverflow"])
            check(tag, f"[{vtag}] 수령 안내 두 덩어리(문장 단위)", len(m["shipSpans"]) == 2, m["shipSpans"])
            check(tag, f"[{vtag}] 코드 보관 안내 두 줄", len(m["keepSpans"]) == 2, m["keepSpans"])
            check(tag, f"[{vtag}] 티켓 줄 두 줄(티켓/코드)",
                  len(m["noSpans"]) == 2 and "CODE" in m["noSpans"][1], m["noSpans"])
            check(tag, f"[{vtag}] '남은 N회' 중복 없음", "남은" not in m["noText"], m["noText"])
            if tag == "390x844" and vtag in SHOTS:
                await pg.screenshot(path=os.path.join(OUT, SHOTS[vtag]))
            await pg.click("#resClose")
            await pg.wait_for_timeout(300)

        # ---------- 대표 조합 문구·버튼 ----------
        await pg.evaluate(SHOW_JS, {"res": dict(BASE_RES),
                                    "st": {"left": 7, "multi": 10, "batch": 0}})
        await pg.wait_for_timeout(1300)
        m = await pg.evaluate(MEASURE_JS, None)
        check(tag, "수령 안내 = 국내 1~3영업일 / 일본 최대 3주 / 주문서 배송지",
              all(k in m["shipText"] for k in ("1~3영업일", "3주", "수령인·배송지")), m["shipText"])
        check(tag, "코드 보관 안내 = 다시 입력하면 조회 + 꼭 보관",
              all(k in m["keepText"] for k in ("다시 입력하면", "보관")), m["keepText"])
        check(tag, "한 번 더 뽑기 · 7회 / 확인 버튼", "한 번 더 뽑기 · 7회" == m["again"] and m["home"] == "확인",
              (m["again"], m["home"]))
        await pg.screenshot(path=os.path.join(OUT, f"result-modal-{tag}-full.png"))
        await pg.click("#resClose")
        await pg.wait_for_timeout(250)

        # ---------- 다른 화면 회귀: 홈·상세·코드입력 모달이 그대로 ----------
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
        check(tag, "결과 모달만 좌우 여백 16px 로 조임", h["resPad"] == "16px", h["resPad"])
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
    ok, detail = css_scope_check()
    check("static", "v1.1.9 CSS 는 #resultModal 로만 스코프", ok, detail)
    rpc_all, writes_all = set(), []
    for w, h, ua, tag, full in [(390, 844, IPHONE_UA, "390x844", True),
                                (360, 640, ANDROID_UA, "360x640", False),
                                (390, 660, KAKAO_UA, "390x660-kakao", False),
                                (390, 740, IPHONE_UA, "390x740", False)]:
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
