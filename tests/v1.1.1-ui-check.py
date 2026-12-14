#!/usr/bin/env python3
"""포코코드 v1.1.1 — 네온 퍼플·로고 통일·타이포 +3px 로컬 검증 (실DB 무변경).

검증 (390×844 · 360×640)
  1) 버전 토큰 1.1.1 (CONFIG.version · styles/app.js/아이콘 ?v= · 푸터)
  2) 아이콘 8종 응답 200 + manifest 아이콘 경로 200 + 헤더 로고 = 앱 아이콘
  3) 홈/상세: 13px 미만 텍스트 0개 (v1.1.0 대비 +3px, 2026-12-14 추가 지시로 타이틀·로고 외 -1px)
  4) 홈 카드 게이지: 잔여 100%면 막대를 그리지 않는다 / 100% 미만이면 그린다
  5) 상세 라인업: 잔여 100% 등급은 막대를 그리지 않는다
  6) 카드 상품명에 '컬렉션'이 남지 않는다
  7) 코드 모달: 오류 뒤 닫았다 다시 열면 오류 문구가 즉시 사라진다 (openCodeModal → clearCodeErr)
  8) 홈 FAQ 3개 + '전체 보기' / 푸터 사업자정보 2문단
  9) 390·360 가로 넘침 0
 10) 콘솔·페이지·HTTP 오류 0건
 11) 브랜드 컬러 네온 퍼플(--blue #6d28d9) · 블루 잔재 0
 12) 히어로 카피 2행 · 2행 포인트 컬러
 13) 스크린샷 저장

ck_* RPC는 네트워크 단계에서 가짜 응답으로 바꾼다 — 실DB·실재고 무변화.
"""
import asyncio, json, os, sys, http.server, socketserver, functools, datetime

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
    os.path.join(ROOT, "..", "..", "downloads", "pokocode-v1.1.1-preview"))
PORT = int(os.environ.get("PORT") or 8921)
TAG = os.environ.get("SHOT_TAG") or ""
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

SERIES = [
    # 4탄까지 전부 100%(만석) — 게이지가 밑줄처럼 보이던 상태를 그대로 재현한다
    {"id": "kyoto", "vol": 1, "name": "일본한정! 모구모구 교토 컬렉션", "short": "모구모구 교토",
     "cover": "assets/ky-cover.webp", "price_krw": 11900, "remaining": 99, "total": 99},
    {"id": "clinic", "vol": 2, "name": "아프지마! 치이카와 클리닉 컬렉션", "short": "치이카와 클리닉",
     "cover": "assets/cl-cover.webp", "price_krw": 10900, "remaining": 99, "total": 99},
    {"id": "ensky", "vol": 3, "name": "따끈따끈! 세븐일레븐 에니마이 컬렉션", "short": "세븐일레븐 에니마이",
     "cover": "assets/en-cover.webp", "price_krw": 12900, "remaining": 120, "total": 120},
    {"id": "usagi", "vol": 4, "name": "우사기천국! 레어 마스코트 컬렉션", "short": "레어 마스코트",
     "cover": "assets/us-cover.webp", "price_krw": 8500, "remaining": 100, "total": 199},
]
GRADES = ["last"] + [chr(c) for c in range(ord("A"), ord("N"))]      # LAST + A~M = 14행
NAMES = ["아노코 진자시계", "와후쿠 쿠리만쥬 인형", "와후쿠 라코 인형", "아크릴 스탠드",
         "아크릴 키홀더", "스티커 컬렉션", "미니 파우치", "클리어 파일", "캔 배지",
         "포스트카드", "메모장", "마스킹테이프", "러버 스트랩", "코스터"]
IMGS = ["assets/ky-01-last-geisha-usagi.webp", "assets/ky-02-a-maiko-hachiware.webp",
        "assets/ky-03-b-maiko-chiikawa.webp", "assets/ky-04-c-wafuku-chiikawa.webp",
        "assets/ky-05-d-wafuku-hachiware.webp", "assets/ky-06-e-wafuku-usagi.webp",
        "assets/ky-07-f-wafuku-momonga.webp", "assets/ky-08-g-wafuku-shisa.webp",
        "assets/ky-09-h-wafuku-furuhonya.webp", "assets/ky-10-i-wafuku-kurimanju.webp",
        "assets/ky-11-j-wafuku-rakko.webp", "assets/ky-12-k-acrylic-stand.webp",
        "assets/ky-13-l-acrylic-keychain.webp", "assets/ky-14-m-sticker-collection.webp"]


def lineup():
    rows = []
    for i, g in enumerate(GRADES):
        tot = 1 if g == "last" else (1 if g in "AB" else 2)
        # 마지막 등급(M상)만 절반 남은 상태 — 100%가 아닐 때는 막대가 그려지는지 함께 본다
        if g == "M":
            rows.append({"grade": g, "name": NAMES[i], "img": IMGS[i], "remaining": 1, "total": 2})
            continue
        rows.append({"grade": g, "name": NAMES[i], "img": IMGS[i],
                     "remaining": tot, "total": tot})     # 나머지는 100%
    return rows


def rpc_body(fn, body):
    if fn == "ck_series_list":
        return SERIES
    if fn == "ck_public_lineup":
        return lineup()
    if fn == "ck_ticket_map":
        return {"total": 99, "taken": [], "today": 0}
    if fn == "ck_recent_draws":
        return []
    if fn == "ck_redeem":
        code = (body or {}).get("p_code") or ""
        return {"ok": False, "reason": "not_found", "code": code}
    if fn == "ck_code_results":
        return {"ok": True, "code": (body or {}).get("p_code") or "", "drawn": []}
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


MEASURE_JS = r"""
(sel) => {
  const root = sel ? document.querySelector(sel) : document.body;
  if (!root) return null;
  const vis = el => {
    if (!el || el.closest('[hidden]')) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const rows = [];
  const all = root.querySelectorAll('*');
  for (const el of all) {
    if (!vis(el)) continue;
    // 법정 고지(약관 본문)는 11px 예외
    if (el.closest('.legal-body')) continue;
    let txt = '';
    for (const n of el.childNodes) if (n.nodeType === 3) txt += n.nodeValue;
    txt = txt.trim();
    if (!txt) continue;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    rows.push({ fs, txt: txt.slice(0, 40), cls: (el.className || el.tagName).toString().slice(0, 40) });
  }
  const under14 = rows.filter(r => r.fs < 12.99);   /* v1.1.1 추가 지시: 하한 13px */
  const under11 = under14;            // (이전 이름 호환)
  const under12 = under14;
  return {
    total: rows.length,
    under14: under14.length,
    under11: under14.length,
    under12: under14.length,
    min: rows.length ? Math.min(...rows.map(r => r.fs)) : null,
    worst: under14.slice(0, 12),
    docH: document.documentElement.scrollHeight,
    docW: document.documentElement.scrollWidth,
    overX: document.documentElement.scrollWidth > window.innerWidth + 0.5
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

    async def tap(pg, sel):
        await pg.evaluate("(s)=>{const t=document.querySelector(s); if(t) t.scrollIntoView({block:'center'});}", sel)
        await pg.wait_for_timeout(120)
        await pg.click(sel)

    async def shot(pg, name, full=False, el=None):
        if not shots:
            return
        path = os.path.join(OUT, (TAG + "-" if TAG else "") + f"{tag}-{name}.png")
        if el:
            h = await pg.query_selector(el)
            if h:
                await h.screenshot(path=path)
                return
        await pg.screenshot(path=path, full_page=full)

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
            u = request.url
            if request.method == "OPTIONS":
                await route.continue_()
                return
            try:
                body = json.loads(request.post_data or "{}")
            except Exception:
                body = {}
            fn = u.split("/rest/v1/rpc/")[-1].split("?")[0]
            await route.fulfill(status=200, headers=CORS, body=json.dumps(rpc_body(fn, body)))

        await pg.route("**/rest/v1/rpc/**", route_rpc)

        # ---------- 1. 부팅 ----------
        await pg.goto(url)
        await pg.wait_for_timeout(2000)
        await pg.evaluate("() => document.fonts.ready")     # 워드마크 웹폰트 로딩 완료 뒤 측정
        if await pg.is_visible("#noticeModal"):
            await shot(pg, "notice-modal")
            m_nt = await pg.evaluate(MEASURE_JS, "#noticeModal")
            check("필독 안내 13px 미만 0개", m_nt["under14"] == 0, m_nt["worst"])
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(500)

        ver = await pg.evaluate("""() => ({
            conf: (typeof CONFIG !== 'undefined' ? CONFIG.version : null),
            css: [...document.querySelectorAll('link[rel=stylesheet]')].map(e => e.getAttribute('href')),
            js: [...document.querySelectorAll('script[src]')].map(e => e.getAttribute('src')),
            foot: [...document.querySelectorAll('.foot-dim')].map(e => e.textContent.trim()),
            icons: [...document.querySelectorAll('link[rel*=icon]')].map(e => e.getAttribute('href')),
            og: (document.querySelector('meta[property="og:image"]') || {}).content
        })""")
        check("버전 1.1.1 (CONFIG)", ver["conf"] == "1.1.1", ver["conf"])
        check("버전 1.1.1 (css/js 토큰)", all("1.1.1" in x for x in ver["css"] + ver["js"]), ver["css"] + ver["js"])
        check("푸터 버전 v1.1.1", all("v1.1.1" in f for f in ver["foot"]) and len(ver["foot"]) == 2, ver["foot"])
        check("아이콘 링크 5종 + ico", len(ver["icons"]) >= 5 and any("favicon.ico" in i for i in ver["icons"]), ver["icons"])
        check("OG 이미지 1024", "icon-1024.png" in (ver["og"] or ""), ver["og"])

        # ---------- 1-2. 네온 퍼플 · 헤더 로고 통일 · 히어로 카피 ----------
        brand = await pg.evaluate("""() => {
            const root = getComputedStyle(document.documentElement);
            const mark = document.querySelector('.brand .mark img');
            const h1 = document.querySelector('.hero h1');
            const em = h1 && h1.querySelector('em');
            const seal = document.querySelector('#btnSeal');
            const heroShot = getComputedStyle(document.querySelector('.hero'));
            return {
              blue: root.getPropertyValue('--blue').trim(),
              blueD: root.getPropertyValue('--blue-d').trim(),
              blueSoft: root.getPropertyValue('--blue-soft').trim(),
              mark: mark ? { src: mark.getAttribute('src'), nw: mark.naturalWidth,
                             box: Math.round(mark.getBoundingClientRect().width) } : null,
              h1: h1 ? h1.textContent.trim() : null,
              em: em ? em.textContent.trim() : null,
              emColor: em ? getComputedStyle(em).color : null,
              sealColor: seal ? getComputedStyle(seal).color : null,
              sealBg: seal ? getComputedStyle(seal).backgroundColor : null,
              h1Lines: h1 ? Math.round(h1.getBoundingClientRect().height / parseFloat(getComputedStyle(h1).lineHeight)) : null
            };
        }""")
        check("--blue 네온 퍼플 #6d28d9", brand["blue"].lower() == "#6d28d9", brand["blue"])
        check("--blue-d 비비드 바이올렛 #5b21b6", brand["blueD"].lower() == "#5b21b6", brand["blueD"])
        check("헤더 로고 = 앱 아이콘(icon-192)", bool(brand["mark"]) and "icons/icon-192.png" in (brand["mark"] or {}).get("src", "")
              and brand["mark"]["nw"] > 0, brand["mark"])
        check("헤더 로고 32px", (brand["mark"] or {}).get("box") == 32, (brand["mark"] or {}).get("box"))
        check("히어로 1행 '번호 고르고 바로 확인하는,'", brand["h1"] == "번호 고르고 바로 확인하는,치이카와 정품 시리즈", brand["h1"])
        check("히어로 2행 '치이카와 정품 시리즈' + 포인트 컬러", brand["em"] == "치이카와 정품 시리즈"
              and brand["emColor"] == "rgb(109, 40, 217)", f'{brand["em"]} / {brand["emColor"]}')
        check("히어로 2행", brand["h1Lines"] == 2, brand["h1Lines"])
        check("'자체 정품 검수' 초록 유지", brand["sealColor"] == "rgb(10, 107, 80)", brand["sealColor"])

        # ---------- 1-2b. 타이틀은 축소하지 않는다 (2026-12-14 추가 지시) ----------
        titles = await pg.evaluate("""() => {
            const g = s => { const e = document.querySelector(s); return e ? getComputedStyle(e).fontSize : null; };
            return { h1: g('.hero h1'), dinfo: g('.dinfo h2'), notice: g('.notice-sheet h2'),
                     result: g('.result-sheet h2'), seal: g('.seal-sheet h2'),
                     section: g('.shead h2'), card: g('.scard .nm') };
        }""")
        print("      타이틀·본문 크기:", titles)
        check("히어로 타이틀 유지 (390=31px · 360=28px)",
              titles["h1"] == ("31px" if width == 390 else "28px"), titles["h1"])
        check("상세·모달 대제목 유지 (18.5·20.5·20.5·21px)",
              [titles["dinfo"], titles["notice"], titles["result"], titles["seal"]]
              == ["18.5px", "20.5px", "20.5px", "21px"],
              [titles["dinfo"], titles["notice"], titles["result"], titles["seal"]])
        check("그 외 본문 -1px (섹션 18→17 · 카드명 17→16)",
              titles["section"] == "17px" and titles["card"] == "16px",
              [titles["section"], titles["card"]])

        # ---------- 1-3. 헤더 워드마크: 둥근 라운드 산세리프(Brand = Nunito ExtraBold) ----------
        logo = await pg.evaluate("""async () => {
            const b = document.querySelector('.bt b');
            const cs = getComputedStyle(b);
            const r = b.getBoundingClientRect();
            const seal = document.querySelector('#btnSeal').getBoundingClientRect();
            const mark = document.querySelector('.brand .mark').getBoundingClientRect();
            const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize);
            const pre = [...document.querySelectorAll('link[rel=preload]')].map(e => e.getAttribute('href'));
            let fileOk = 0;
            try { const rr = await fetch('fonts/Nunito-ExtraBold.woff2?v=1.1.1'); fileOk = rr.ok ? (await rr.arrayBuffer()).byteLength : 0; } catch (e) {}
            return {
              fam: cs.fontFamily, fw: cs.fontWeight, fs: cs.fontSize, ls: cs.letterSpacing,
              w: +r.width.toFixed(1), h: +r.height.toFixed(1), lh,
              gapSeal: +(seal.left - r.right).toFixed(1),
              gapMark: +(r.left - mark.right).toFixed(1),
              lines: lh ? Math.round(r.height / lh) : 0,
              loaded: document.fonts.check('800 ' + cs.fontSize + ' Brand'),
              over: b.scrollWidth > b.clientWidth + 1,
              pre: pre, fileOk: fileOk
            };
        }""")
        check("로고 폰트 = Brand(둥근 산세리프·800)",
              logo["fam"].strip().startswith("Brand") and logo["fw"] == "800" and logo["loaded"],
              f'{logo["fam"][:26]} / {logo["fw"]} / loaded={logo["loaded"]}')
        check("로고 폰트 파일 200 (Nunito-ExtraBold.woff2)", logo["fileOk"] > 10000, logo["fileOk"])
        check("로고 폰트 preload", any("Nunito-ExtraBold" in (p or "") for p in logo["pre"]), logo["pre"])
        check("로고 한 줄·줄바꿈 없음", logo["lines"] == 1 and not logo["over"],
              f'lines={logo["lines"]} h={logo["h"]} lh={logo["lh"]} over={logo["over"]}')
        check("로고 17.5px · 자간 정돈", logo["fs"] == "17.5px" and abs(float(logo["ls"].replace("px", ""))) <= 0.5,
              f'{logo["fs"]} / {logo["ls"]}')
        check("로고–아이콘·검수 버튼 사이 여백 확보", logo["gapMark"] >= 4 and logo["gapSeal"] >= 8,
              f'icon={logo["gapMark"]}px seal={logo["gapSeal"]}px width={logo["w"]}px')

        # 블루 잔재 0 — CSS/JS 어디에도 #2447f0 계열이 남지 않았는지
        css_txt = await (await pg.request.get(f"http://127.0.0.1:{PORT}/styles.css")).text()
        js_txt = await (await pg.request.get(f"http://127.0.0.1:{PORT}/app.js")).text()
        blues = ["#2447f0", "#1a35c4", "#2f55f5", "#3b82f6", "#6c86ff", "rgba(36,71,240"]
        left = [b for b in blues if b in css_txt.lower() or b in js_txt.lower()]
        check("블루 잔재 0 (css·js)", not left, left)
        check("퍼플 토큰 적용 (css)", "#6d28d9" in css_txt and "#7c3aed" in css_txt, "")

        # ---------- 2. 홈 ----------
        m_home = await pg.evaluate(MEASURE_JS, "#scHome")
        check("홈 13px 미만 0개", m_home["under14"] == 0, m_home["worst"])
        check("홈 가로 넘침 없음", not m_home["overX"], f"w={m_home['docW']}")
        check("홈 높이 측정", True, f"{m_home['docH']}px · 텍스트 {m_home['total']}개 · 13px미만 {m_home['under14']}개 · 12px미만 {m_home['under12']}개 · 최소 {m_home['min']}px")

        # 아이콘 응답
        icons = ["favicon.ico", "favicon-16.png", "favicon-32.png", "apple-touch-icon.png",
                 "icons/icon-192.png", "icons/icon-512.png", "icons/maskable-512.png", "icons/icon-1024.png"]
        bad = []
        for i in icons:
            r = await pg.request.get(f"http://127.0.0.1:{PORT}/{i}")
            if r.status != 200 or len(await r.body()) < 200:
                bad.append((i, r.status))
        check("아이콘 8종 200", not bad, bad)

        # 카드
        cards = await pg.evaluate("""() => [...document.querySelectorAll('.scard')].map(c => ({
            vol: c.querySelector('.vol').textContent.trim(),
            t1: c.querySelector('.ln1').textContent.trim(),
            t2: c.querySelector('.ln2').textContent.trim(),
            fs: getComputedStyle(c.querySelector('.nm')).fontSize,
            gaugeShown: getComputedStyle(c.querySelector('.gauge')).display !== 'none',
            price: c.querySelector('.pr b') ? getComputedStyle(c.querySelector('.pr b')).fontSize : null,
            badge: getComputedStyle(c.querySelector('.vol')).fontSize,
            overflow: c.querySelector('.nm').scrollWidth > c.querySelector('.nm').clientWidth + 1
        }))""")
        check("카드 4장", len(cards) == 4, len(cards))
        check("카드 상품명에 '컬렉션' 없음", all("컬렉션" not in (c["t1"] + c["t2"]) for c in cards),
              [c["t1"] + " / " + c["t2"] for c in cards])
        check("카드 제목 넘침 없음", not any(c["overflow"] for c in cards), cards)
        check("카드 게이지 100% 숨김(3장)·일부만 남은 카드는 표시(1장)",
              [c["gaugeShown"] for c in cards] == [False, False, False, True],
              [(c["vol"], c["gaugeShown"]) for c in cards])
        check("카드 가격 19px (+2)", all(c["price"] == "19px" for c in cards), [c["price"] for c in cards])
        check("카드 배지 13.5px (+2)", all(c["badge"] == "13.5px" for c in cards), [c["badge"] for c in cards])

        # 신뢰 스트립 · FAQ · 푸터
        info = await pg.evaluate("""() => ({
            trust: [...document.querySelectorAll('.trust:not(.seal-note) div')].map(d => ({
                t: d.textContent.trim(), fs: getComputedStyle(d).fontSize,
                w: Math.round(d.getBoundingClientRect().width),
                over: d.scrollWidth > d.clientWidth + 1,
                top: Math.round(d.getBoundingClientRect().top)})),
            faq: document.querySelectorAll('.faq details').length,
            faqMore: (document.querySelector('#guideHome .shead .r a') || {}).textContent,
            finfo: [...document.querySelectorAll('.foot .finfo-p')].filter(e => e.getBoundingClientRect().height > 0).map(e => ({
                fs: getComputedStyle(e).fontSize, h: Math.round(e.getBoundingClientRect().height)}))
        })""")
        check("신뢰 스트립 3칸 한 줄", len(info["trust"]) == 3 and len({t["top"] for t in info["trust"]}) == 1,
              [(t["t"], t["top"]) for t in info["trust"]])
        check("신뢰 스트립 3칸 같은 폭·넘침 없음",
              len({t["w"] for t in info["trust"]}) == 1 and not any(t["over"] for t in info["trust"]),
              [(t["w"], t["over"]) for t in info["trust"]])
        check("신뢰 스트립 카피", [t["t"] for t in info["trust"]] == ["정품 검수", "출고 1~3일", "직수입 최대 3주"],
              [t["t"] for t in info["trust"]])
        check("홈 FAQ 3개 + 전체 보기", info["faq"] == 3 and info["faqMore"] == "전체 보기",
              f"faq={info['faq']} more={info['faqMore']}")
        check("푸터 사업자정보 2문단 13.5px", len(info["finfo"]) == 2 and all(f["fs"] == "13.5px" for f in info["finfo"]),
              info["finfo"])

        await shot(pg, "home-full", full=True)
        await shot(pg, "home-top")
        await pg.evaluate("() => { const s=document.querySelector('#seriesSection'); if(s) window.scrollTo(0, s.getBoundingClientRect().top+window.scrollY-8); }")
        await pg.wait_for_timeout(400)
        await shot(pg, "home-cards")
        await pg.evaluate("() => { const f=document.querySelector('#guideHome'); if(f) window.scrollTo(0, f.getBoundingClientRect().top+window.scrollY-8); }")
        await pg.wait_for_timeout(400)
        await shot(pg, "home-faq-foot")
        await pg.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        await pg.wait_for_timeout(300)
        await shot(pg, "home-footer")
        await pg.evaluate("() => window.scrollTo(0,0)")

        # ---------- 3. 코드 모달 ----------
        await tap(pg, "#btnHomeCode")
        await pg.wait_for_timeout(600)
        check("코드 모달 열림", await pg.is_visible("#codeModal"), "")
        intro = await pg.evaluate("() => document.querySelector('#codeIntro').textContent.trim()")
        check("코드 모달 인트로 축약", intro == "받으신 교환코드를 입력해 주세요.", intro)
        age = await pg.evaluate("""() => { const b = document.querySelector('.code-sheet .code-safe .age');
            const r = b.getBoundingClientRect(); const p = b.parentElement.getBoundingClientRect();
            return { fs: getComputedStyle(b).fontSize, own_line: Math.abs(r.left - p.left) < 2, text: b.textContent.trim() }; }""")
        check("만 19세 줄 분리", age["own_line"] and age["fs"] == "14px", age)
        cta = await pg.evaluate("""() => { const b = document.querySelector('.code-sheet .cta');
            return { bg: getComputedStyle(b).backgroundColor, fs: getComputedStyle(b).fontSize }; }""")
        check("주 버튼 네온 퍼플", cta["bg"] == "rgb(109, 40, 217)", cta["bg"])
        check("주 버튼 글자 18px", cta["fs"] == "18px", cta["fs"])
        await shot(pg, "code-modal")
        # 오류 → 닫기 → 다시 열기
        await pg.fill("#codeInput", "POKO-AAAA-BBBB")
        await pg.wait_for_timeout(200)
        await tap(pg, "#btnVerify")
        await pg.wait_for_timeout(900)
        err_shown = await pg.evaluate("""() => { const m = document.querySelector('#codeMsg');
            return { hidden: m.hidden, cls: m.className, txt: m.textContent.trim().slice(0, 40) }; }""")
        check("잘못된 코드 → 오류 표시", (not err_shown["hidden"]) and "err" in err_shown["cls"], err_shown)
        await shot(pg, "code-modal-error")
        await pg.click("#codeClose")
        await pg.wait_for_timeout(500)
        await tap(pg, "#btnHomeCode")
        await pg.wait_for_timeout(600)
        after = await pg.evaluate("""() => { const m = document.querySelector('#codeMsg');
            return { hidden: m.hidden, cls: m.className, txt: m.textContent.trim() }; }""")
        check("오류 문구 즉시 초기화", after["hidden"] and after["txt"] == "", after)
        await shot(pg, "code-modal-reopened")
        if await pg.is_visible("#codeClear"):
            await pg.click("#codeClear")
        await pg.click("#codeClose")
        await pg.wait_for_timeout(500)

        # ---------- 4. 상세 ----------
        await tap(pg, ".scard")
        await pg.wait_for_timeout(1400)
        m_det = await pg.evaluate(MEASURE_JS, "#scDetail")
        check("상세 13px 미만 0개", m_det["under14"] == 0, m_det["worst"])
        check("상세 가로 넘침 없음", not m_det["overX"], f"w={m_det['docW']}")
        check("상세 높이 측정", True, f"{m_det['docH']}px · 텍스트 {m_det['total']}개 · 13px미만 {m_det['under14']}개 · 12px미만 {m_det['under12']}개 · 최소 {m_det['min']}px")
        det = await pg.evaluate("""() => ({
            price: getComputedStyle(document.querySelector('#dPrice')).fontSize,
            left: getComputedStyle(document.querySelector('#dLeft')).fontSize,
            rows: document.querySelectorAll('.pline').length,
            barShown: [...document.querySelectorAll('.pl-bar')].filter(e => getComputedStyle(e).display !== 'none').length,
            remTx: document.querySelector('.pl-rem') ? document.querySelector('.pl-rem').textContent.trim() : null,
            remLast: (() => { const a = document.querySelectorAll('.pl-rem'); return a.length ? a[a.length - 1].textContent.trim() : null; })(),
            remFs: document.querySelector('.pl-rem') ? getComputedStyle(document.querySelector('.pl-rem')).fontSize : null,
            badge: getComputedStyle(document.querySelector('.pl-r1 .g')).fontSize,
            st: getComputedStyle(document.querySelector('.pl-r1 .st')).fontSize,
            stDot: document.querySelector('.pl-r1 .st i') ? getComputedStyle(document.querySelector('.pl-r1 .st i')).display : 'none',
            dbcode: getComputedStyle(document.querySelector('.db-code')).fontSize,
            itemFs: document.querySelector('.pline .nm') ? getComputedStyle(document.querySelector('.pline .nm')).fontSize : null
        })""")
        check("상세 가격 19px (+2)", det["price"] == "19px", det["price"])
        check("남은 장수 19px (+2)", det["left"] == "19px", det["left"])
        check("라인업 14행", det["rows"] == 14, det["rows"])
        check("라인업 100% 막대 숨김(13행)·잔여 50%는 표시(1행)", det["barShown"] == 1, det["barShown"])
        check("라인업 잔여값 13.5px(+2)·확률 줄", det["remFs"] == "13.5px" and det["remTx"] == "잔여 1/1" and det["remLast"] == "잔여 1/2",
              f"{det['remFs']} / {det['remTx']} / {det['remLast']}")
        check("등급 배지 15px (+2)", det["badge"] == "15px", det["badge"])
        check("라인업 상품명 16px (17→16)", det["itemFs"] == "16px", det["itemFs"])
        cols = await pg.evaluate("""() => {
            const rows = [...document.querySelectorAll('.pline')];
            const g = rows[0].querySelector('.g');
            const st = rows[0].querySelector('.st');
            const last = rows[0];
            const on = document.querySelector('.scard.on .gauge i') || document.querySelector('.gauge i');
            return {
              gradeBg: getComputedStyle(g).backgroundColor,
              gradeColor: getComputedStyle(g).color,
              gradeText: g.textContent.trim(),
              stockColor: getComputedStyle(st).color,
              lastBg: getComputedStyle(last).backgroundImage.slice(0, 60),
              gauge: on ? getComputedStyle(on).backgroundImage.slice(0, 80) : null
            };
        }""")
        check("등급 배지 검정 유지", cols["gradeBg"] == "rgb(14, 21, 36)" and cols["gradeColor"] == "rgb(255, 255, 255)",
              f'{cols["gradeText"]} / {cols["gradeBg"]} / {cols["gradeColor"]}')
        check("'재고 있음' 초록 유지", cols["stockColor"] == "rgb(11, 125, 93)", cols["stockColor"])
        check("재고 상태 점 제거", det["stDot"] == "none", det["stDot"])
        await shot(pg, "detail-full", full=True)
        await shot(pg, "detail-top")
        await pg.evaluate("() => { const g=document.querySelector('#prizeGrid'); if(g) window.scrollTo(0, g.getBoundingClientRect().top+window.scrollY-60); }")
        await pg.wait_for_timeout(400)
        await shot(pg, "detail-lineup")

        # ---------- 5. 경품 모달 ----------
        await tap(pg, ".pline")
        await pg.wait_for_timeout(700)
        pz = await pg.evaluate("""() => ({
            open: !document.querySelector('#prizeModal').hidden,
            ship: document.querySelector('#pzShip').textContent.trim(),
            name: getComputedStyle(document.querySelector('.pz-name')).fontSize,
            badge: getComputedStyle(document.querySelector('.pz-badge')).fontSize,
            dt: getComputedStyle(document.querySelector('.pz-row dt')).fontSize,
            info: document.querySelector('.pz-info .h') ? getComputedStyle(document.querySelector('.pz-info .h')).display : 'n/a'
        })""")
        check("경품 모달 열림", pz["open"], "")
        check("경품 배송 카피 축약", pz["ship"] == "1~3일 · 직수입 최대 3주 · 합배송", pz["ship"])
        check("INFO 캡션 숨김", pz["info"] == "none", pz["info"])
        check("경품 모달 배지 14px (+2)", pz["badge"] == "14px", pz["badge"])
        await shot(pg, "prize-modal")
        m_pz = await pg.evaluate(MEASURE_JS, "#prizeModal")
        check("경품 모달 13px 미만 0개", m_pz["under14"] == 0, m_pz["worst"])
        await pg.click("#pzClose")
        await pg.wait_for_timeout(400)

        # ---------- 5-2. 자체 검수 모달 ----------
        await tap(pg, "#btnSealDetail")
        await pg.wait_for_timeout(700)
        check("자체 검수 모달 열림", await pg.is_visible("#sealModal"), "")
        await shot(pg, "seal-modal")
        m_sl = await pg.evaluate(MEASURE_JS, "#sealModal")
        check("자체 검수 모달 13px 미만 0개", m_sl["under14"] == 0, m_sl["worst"])
        await pg.click("#sealClose")
        await pg.wait_for_timeout(400)

        # ---------- 6. 오류 ----------
        errs = [l for l in logs]
        check("콘솔·페이지 오류 0", not errs, errs[:4])
        bad_resp = [(s, u) for s, u in http_err if "supabase" not in u]
        check("HTTP 4xx/5xx 0", not bad_resp, bad_resp[:6])

        await ctx.close()
        await b.close()


def main():
    import threading
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    results = []
    for w, h in [(390, 844), (360, 640)]:
        asyncio.run(wait_port())
        asyncio.run(run(w, h, results))
    fails = [r for r in results if not r[2]]
    print(f"\n총 {len(results)}건 · 실패 {len(fails)}건")
    if fails:
        for f in fails:
            print("  FAIL", f)
        sys.exit(1)


if __name__ == "__main__":
    main()
