#!/usr/bin/env python3
"""포코코드 v1.1.2 — 첫 진입 '필독 안내' 창 형태 축소 + 링크 미리보기(OG) 로컬 검증 (실DB 무변경).

검증 (390×844 · 390×660 = 카톡 인앱 가용 높이 · 360×640)
  1) 팝업이 화면을 꽉 채우지 않는 '창' — 폭 min(90vw,360) · 높이 min(72dvh,520) · 사방 백드롭
  2) 상단 배지·제목과 1번 항목이 스크롤 없이 잘림 없이 보인다 (IMG_6302 문제)
  3) 하단 버튼(오늘 하루 보지 않기 · 확인)이 늘 화면 안에 고정
  4) 가운데 목록만 내부 스크롤 (스크롤해도 제목·버튼 위치 불변, 7번·만 19세까지 도달)
  5) 1~7번 핵심 문구 + 만 19세 누락 0 (환불·대기열·72시간·24시간·LAST·동시 접속)
  6) 목록 글자 13~14px, 13px 미만 0
  7) 버전 1.1.2 통일 · 가로 넘침 0 · 콘솔/HTTP 오류 0
  8) OG: og:image ?v=1.1.2 · title/og:title 에 '뽑기' 없음 · description 에 '뽑기'·'컬렉션' 없음
  9) 확인 → 닫힘 / 오늘 하루 보지 않기 → localStorage 기록

ck_* RPC는 네트워크 단계에서 가짜 응답으로 바꾼다 — 실DB·실재고 무변화.
"""
import asyncio, json, os, sys, http.server, socketserver, functools

if not os.environ.get("PW_LIBS_READY"):
    os.environ["LD_LIBRARY_PATH"] = ":".join(filter(None, [
        "/workspace/.locallibs", "/workspace/.libs/usr/lib/x86_64-linux-gnu",
        "/workspace/work/.pw-libs/so", os.environ.get("LD_LIBRARY_PATH", "")]))
    os.environ["PW_LIBS_READY"] = "1"
    if os.environ.get("_PW_REEXEC") != "1":
        os.environ["_PW_REEXEC"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(ROOT, "..", "..", "downloads", "pokocode-v1.1.2-preview"))
PORT = int(os.environ.get("PORT") or 8922)
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

SERIES = [
    {"id": "kyoto", "vol": 1, "name": "일본한정! 모구모구 교토", "short": "모구모구 교토",
     "cover": "assets/ky-cover.webp", "price_krw": 11900, "remaining": 99, "total": 99},
    {"id": "clinic", "vol": 2, "name": "아프지마! 치이카와 클리닉", "short": "치이카와 클리닉",
     "cover": "assets/cl-cover.webp", "price_krw": 10900, "remaining": 99, "total": 99},
    {"id": "ensky", "vol": 3, "name": "따끈따끈! 세븐일레븐 에니마이", "short": "세븐일레븐 에니마이",
     "cover": "assets/en-cover.webp", "price_krw": 12900, "remaining": 120, "total": 120},
    {"id": "usagi", "vol": 4, "name": "우사기천국! 레어 마스코트", "short": "레어 마스코트",
     "cover": "assets/us-cover.webp", "price_krw": 8500, "remaining": 100, "total": 199},
]


def rpc_body(fn, body):
    if fn == "ck_series_list":
        return SERIES
    if fn == "ck_public_lineup":
        return [{"grade": "last", "name": "아노코 진자시계", "img": "assets/ky-01-last-geisha-usagi.webp",
                 "remaining": 1, "total": 1},
                {"grade": "A", "name": "와후쿠 쿠리만쥬 인형", "img": "assets/ky-02-a-maiko-hachiware.webp",
                 "remaining": 1, "total": 1}]
    if fn == "ck_ticket_map":
        return {"total": 99, "taken": [], "today": 0}
    if fn == "ck_recent_draws":
        return []
    return {"ok": True}


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), handler) as httpd:
        httpd.serve_forever()


async def wait_port():
    import socket
    for _ in range(80):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
                return
        except OSError:
            await asyncio.sleep(0.1)


GEOM_JS = r"""
() => {
  const r = el => { const b = el.getBoundingClientRect();
    return {top: b.top, bottom: b.bottom, left: b.left, right: b.right,
            w: b.width, h: b.height}; };
  const sheet = document.querySelector('.notice-sheet');
  const modal = document.querySelector('#noticeModal');
  const h2 = document.querySelector('#noticeTitle');
  const badge = document.querySelector('.notice-sheet .nt-badge');
  const body = document.querySelector('.nt-body');
  const list = document.querySelector('.nt-list');
  const first = document.querySelector('.nt-list li');
  const ok = document.querySelector('#noticeOk');
  const skip = document.querySelector('#noticeSkip');
  const age = document.querySelector('.nt-age');
  const cs = getComputedStyle(sheet);
  const items = [...document.querySelectorAll('.nt-list li')].map(li => li.textContent.replace(/\s+/g, ' ').trim());
  return {
    vw: window.innerWidth, vh: window.innerHeight,
    open: !modal.hidden,
    sheet: r(sheet), h2: r(h2), badge: r(badge), body: r(body), list: r(list),
    first: r(first), ok: r(ok), skip: r(skip), age: r(age),
    pad: {top: parseFloat(cs.paddingTop), left: parseFloat(cs.paddingLeft)},
    bodyScroll: {sh: body.scrollHeight, ch: body.clientHeight, st: body.scrollTop,
                 scrollable: body.scrollHeight > body.clientHeight + 1},
    sheetOverflow: getComputedStyle(sheet).overflowY,
    liFont: getComputedStyle(first).fontSize,
    liLine: getComputedStyle(first).lineHeight,
    h2Font: getComputedStyle(h2).fontSize,
    items, ageTxt: age.textContent.trim(),
    docW: document.documentElement.scrollWidth
  };
}
"""


async def run(width, height, results, shots=True):
    from playwright.async_api import async_playwright

    tag = f"{width}x{height}"
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, http_err = [], []

    def check(name, ok, detail=""):
        results.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))

    async def shot(pg, name):
        if shots:
            await pg.screenshot(path=os.path.join(OUT, f"{name}-{tag}.png"))

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(
            viewport={"width": width, "height": height}, device_scale_factor=2,
            locale="ko-KR", timezone_id="Asia/Seoul",
            user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"))
        pg = await ctx.new_page()
        pg.on("console", lambda m: logs.append(("console", m.text)) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        pg.on("response", lambda r: http_err.append((r.status, r.url)) if r.status >= 400 else None)

        async def route_rpc(route, request):
            if request.method == "OPTIONS":
                await route.continue_()
                return
            try:
                body = json.loads(request.post_data or "{}")
            except Exception:
                body = {}
            fn = request.url.split("/rest/v1/rpc/")[-1].split("?")[0]
            await route.fulfill(status=200, headers=CORS, body=json.dumps(rpc_body(fn, body)))

        await pg.route("**/rest/v1/rpc/**", route_rpc)

        await pg.goto(url)
        await pg.wait_for_timeout(1800)
        await pg.evaluate("() => document.fonts.ready")

        g = await pg.evaluate(GEOM_JS)
        check("첫 진입 필독 안내가 뜬다", g["open"] and g["sheet"]["h"] > 100, g["open"])
        await shot(pg, "notice")

        vw, vh = g["vw"], g["vh"]
        exp_w = min(vw * 0.9, 360)
        cap = min(vh * 0.72, 520)
        check("창 폭 = min(90vw,360px)", abs(g["sheet"]["w"] - exp_w) <= 1.5,
              f'{g["sheet"]["w"]:.1f} vs {exp_w:.1f}')
        check("창 높이 ≤ min(72dvh,520px)", g["sheet"]["h"] <= cap + 1.5,
              f'{g["sheet"]["h"]:.1f} / cap {cap:.1f}')
        check("창이 화면을 꽉 채우지 않는다 (≤80% 높이)", g["sheet"]["h"] <= vh * 0.8 + 1,
              f'{g["sheet"]["h"]:.1f} / vh {vh}')
        check("사방 백드롭 여유 (위·아래·좌·우 ≥ 8px)",
              g["sheet"]["top"] >= 8 and (vh - g["sheet"]["bottom"]) >= 8
              and g["sheet"]["left"] >= 8 and (vw - g["sheet"]["right"]) >= 8,
              f'top {g["sheet"]["top"]:.0f} · bottom gap {vh - g["sheet"]["bottom"]:.0f} · '
              f'left {g["sheet"]["left"]:.0f} · right gap {vw - g["sheet"]["right"]:.0f}')
        check("가운데 정렬 (좌우 여백 차 ≤1px)",
              abs(g["sheet"]["left"] - (vw - g["sheet"]["right"])) <= 1)
        check("창은 자체 스크롤하지 않는다 (목록만 스크롤)",
              g["sheetOverflow"] in ("hidden", "clip"), g["sheetOverflow"])

        # 상단 제목·1번 항목이 잘리지 않고 보인다 (IMG_6302 문제)
        check("배지·제목이 창 안에 온전히 (top ≥ 창 top)",
              g["badge"]["top"] >= g["sheet"]["top"] - 0.5
              and g["h2"]["top"] >= g["sheet"]["top"] - 0.5, f'badge {g["badge"]["top"]:.1f}')
        check("제목이 화면 위로 잘리지 않음 (top ≥ 0)", g["h2"]["top"] >= 0, f'{g["h2"]["top"]:.1f}')
        check("1번 항목이 스크롤 없이 보인다 (창·화면 안)",
              g["first"]["top"] >= g["h2"]["bottom"] - 0.5
              and g["first"]["bottom"] <= g["ok"]["top"] + 0.5
              and g["first"]["top"] >= 0, f'item1 {g["first"]["top"]:.1f}~{g["first"]["bottom"]:.1f}')

        # 하단 버튼 고정
        check("하단 버튼 2개가 화면 안 (bottom ≤ vh)",
              g["ok"]["bottom"] <= vh and g["skip"]["bottom"] <= vh
              and g["ok"]["h"] >= 40, f'ok bottom {g["ok"]["bottom"]:.1f} / vh {vh}')
        check("버튼이 창 아래 끝에 붙어 있다 (≤ 창 bottom)",
              g["ok"]["bottom"] <= g["sheet"]["bottom"] + 0.5)

        # 목록 내부 스크롤
        tiny = await pg.evaluate(r"""() => {
            const root = document.querySelector('#noticeModal');
            const out = [];
            for (const el of root.querySelectorAll('*')) {
                if (el.closest('[hidden]')) continue;
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                let t = '';
                for (const n of el.childNodes) if (n.nodeType === 3) t += n.nodeValue;
                if (!t.trim()) continue;
                out.push({ fs: parseFloat(cs.fontSize), t: t.trim().slice(0, 20),
                           c: (el.className || el.tagName).toString().slice(0, 24) });
            }
            return { min: Math.min(...out.map(o => o.fs)), under: out.filter(o => o.fs < 12.99) };
        }""")
        check("팝업 안 13px 미만 텍스트 0", len(tiny["under"]) == 0, tiny["under"][:4] or f'min {tiny["min"]}px')
        check("안내 목록이 7개 + 만 19세", len(g["items"]) == 7 and "만 19세" in g["ageTxt"],
              f'{len(g["items"])} items')
        need = ["환불", "대기열", "72시간", "24시간", "LAST", "동시 접속", "만 19세", "랜덤 상품"]
        blob = " ".join(g["items"]) + " " + g["ageTxt"]
        missing = [k for k in need if k not in blob]
        check("핵심 안내 문구 누락 0", not missing, missing or "all present")
        fs = float(g["liFont"].replace("px", ""))
        check("목록 글자 13~14.5px", 12.99 <= fs <= 14.5, f'{g["liFont"]} / {g["liLine"]}')
        check("가로 넘침 없음", g["docW"] <= vw + 0.5, f'{g["docW"]} / {vw}')

        # 내부 스크롤 동작: 스크롤해도 제목·버튼은 제자리, 7번·만 19세에 도달
        before_h2, before_ok = g["h2"]["top"], g["ok"]["top"]
        await pg.evaluate("() => { const b = document.querySelector('.nt-body'); b.scrollTop = b.scrollHeight; }")
        await pg.wait_for_timeout(350)
        g2 = await pg.evaluate(GEOM_JS)
        reach = await pg.evaluate("""() => {
            const body = document.querySelector('.nt-body');
            const br = body.getBoundingClientRect();
            const age = document.querySelector('.nt-age').getBoundingClientRect();
            const li7 = document.querySelectorAll('.nt-list li')[6].getBoundingClientRect();
            return {ageSeen: age.bottom <= br.bottom + 1 && age.top >= br.top - 1,
                    li7Seen: li7.top >= br.top - 1 && li7.top < br.bottom,
                    st: body.scrollTop};
        }""")
        if g["bodyScroll"]["scrollable"]:
            check("목록 내부 스크롤로 7번 항목 도달",
                  reach["li7Seen"] and reach["st"] > 0, reach)
            check("스크롤해도 제목·버튼 위치 불변",
                  abs(g2["h2"]["top"] - before_h2) <= 0.5 and abs(g2["ok"]["top"] - before_ok) <= 0.5,
                  f'h2 {before_h2:.1f}→{g2["h2"]["top"]:.1f} · ok {before_ok:.1f}→{g2["ok"]["top"]:.1f}')
            await shot(pg, "notice-scrolled")
        else:
            check("긴 화면: 목록이 스크롤 없이 다 보인다", True, "no overflow (fits)")
            check("스크롤 없이 제목·버튼 위치 유지", True, "")

        # 버전·OG
        ver = await pg.evaluate("""() => ({
            conf: (typeof CONFIG !== 'undefined' ? CONFIG.version : null),
            css: [...document.querySelectorAll('link[rel=stylesheet]')].map(e => e.getAttribute('href')),
            js: [...document.querySelectorAll('script[src]')].map(e => e.getAttribute('src')),
            icons: [...document.querySelectorAll('link[rel*=icon]')].map(e => e.getAttribute('href')),
            foot: [...document.querySelectorAll('.foot-dim')].map(e => e.textContent.trim()),
            title: document.title,
            ogTitle: (document.querySelector('meta[property="og:title"]') || {}).content,
            desc: (document.querySelector('meta[name="description"]') || {}).content,
            ogDesc: (document.querySelector('meta[property="og:description"]') || {}).content,
            ogImg: (document.querySelector('meta[property="og:image"]') || {}).content
        })""")
        check("버전 1.1.2 (CONFIG)", ver["conf"] == "1.1.2", ver["conf"])
        check("버전 1.1.2 (css/js·아이콘 토큰)",
              all("1.1.2" in x for x in ver["css"] + ver["js"] + ver["icons"]),
              ver["css"] + ver["js"] + ver["icons"])
        check("푸터 v1.1.2", all("v1.1.2" in f for f in ver["foot"]) and len(ver["foot"]) == 2, ver["foot"])
        check("og:image 요정 아이콘 + ?v=1.1.2",
              ver["ogImg"] == "https://code.pokokuji.kr/icons/icon-1024.png?v=1.1.2", ver["ogImg"])
        check("title·og:title 에 '뽑기' 없음",
              "뽑기" not in ver["title"] and "뽑기" not in (ver["ogTitle"] or "")
              and ver["title"] == "포코코드 · 치이카와 정품 시리즈",
              f'{ver["title"]} / {ver["ogTitle"]}')
        check("description 에 '뽑기'·'컬렉션' 없음",
              all(w not in (ver["desc"] or "") and w not in (ver["ogDesc"] or "") for w in ("뽑기", "컬렉션")),
              ver["desc"])

        # 닫기 동작
        await pg.click("#noticeOk")
        await pg.wait_for_timeout(500)
        closed = await pg.evaluate("() => document.querySelector('#noticeModal').hidden")
        check("확인 → 팝업 닫힘", closed is True, closed)
        check("닫은 뒤 홈 화면이 가려지지 않음", await pg.is_visible("#scHome"))

        # 팝업 CSS 변경이 홈·상세를 건드리지 않았는지 가벼운 회귀
        home = await pg.evaluate("""() => ({
            cards: document.querySelectorAll('.scard').length,
            overX: document.documentElement.scrollWidth > innerWidth + 0.5,
            hero: !!document.querySelector('.hero h1')
        })""")
        check("홈 카드 4장 렌더", home["cards"] == 4, home)
        check("홈 히어로 정상", home["hero"])
        check("홈 가로 넘침 0", not home["overX"])
        await pg.evaluate("() => document.querySelector('.scard').scrollIntoView({block:'center'})")
        await pg.wait_for_timeout(150)
        await pg.click(".scard")
        await pg.wait_for_timeout(700)
        det = await pg.evaluate("""() => ({
            rows: document.querySelectorAll('.pline').length,
            overX: document.documentElement.scrollWidth > innerWidth + 0.5
        })""")
        check("상세 라인업 렌더", det["rows"] > 0, det)
        check("상세 가로 넘침 0", not det["overX"])
        await pg.evaluate("() => { const b = document.querySelector('#scDetail .dback') || document.querySelector('[data-back]'); if (b) b.click(); }")
        await pg.wait_for_timeout(400)

        # 오늘 하루 보지 않기
        await pg.reload()
        await pg.wait_for_timeout(1500)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeSkip")
            await pg.wait_for_timeout(400)
            key = await pg.evaluate("() => localStorage.getItem('kujicode.notice.skip.v1')")
            hidden_now = await pg.evaluate("() => document.querySelector('#noticeModal').hidden")
            check("오늘 하루 보지 않기 → 저장·닫힘", bool(key) and hidden_now, key)
            await pg.reload()
            await pg.wait_for_timeout(1500)
            again = await pg.evaluate("() => document.querySelector('#noticeModal').hidden")
            check("다시 열면 그날은 안 뜬다", again is True, again)
        else:
            check("오늘 하루 보지 않기 → 저장·닫힘", False, "팝업이 안 떠서 확인 불가")

        check("콘솔·페이지 오류 0", not logs, logs[:4])
        check("HTTP 오류 0", not http_err, http_err[:4])
        await b.close()


async def main():
    import threading
    threading.Thread(target=serve, daemon=True).start()
    await wait_port()

    # OG·버전 메타는 파일에서 직접 확인 (뷰포트 무관)
    print("스크린샷:", OUT)
    results = []
    for w, h in ((390, 844), (390, 660), (360, 640)):
        await run(w, h, results)

    fails = [r for r in results if not r[2]]
    print(f"\n총 {len(results)}건 · PASS {len(results) - len(fails)} · FAIL {len(fails)}")
    for r in fails:
        print("  FAIL", r)
    sys.exit(1 if fails else 0)


asyncio.run(main())
