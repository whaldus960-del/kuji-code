#!/usr/bin/env python3
"""포코코드 v1.1.3 — 홈 카드 금액 보라색 + 잔여 수량 축소 · 푸터 가운데 정렬·축소 로컬 검증 (실DB 무변경).

요청(조미연 님 2026-12-15):
  ① 홈 시리즈 카드 금액 → 브랜드 퍼플
  ② '잔여 수량' 라벨·'99 / 99' 수치 약간 축소
  ③ 푸터(사업자정보·환불 안내) 가운데 정렬 + 글자 한 단계 축소

검증 (390×844 · 360×640)
  1) 카드 4장 금액 = rgb(109,40,217) · 19px 유지 · '/ 회' 단위는 회색
  2) 잔여 라벨 12.5px · 수치 13.5px · 굵은 숫자 14.5px (가격 19 > 숫자 14.5 위계)
  3) 푸터 문단 text-align:center (finfo-p·fnote), 링크줄 가운데 정렬
  4) 푸터 글자 12.5/12px · 사업자 정보 문구 그대로(누락 0)
  5) 11px 미만 텍스트 0 · 가로 넘침 0 · 콘솔/HTTP 오류 0
  6) 버전 1.1.3 통일 (CONFIG·자산 토큰·푸터 표기)
  7) 상세·홈 회귀 (카드 4장·라인업 14행·13px 미만 0)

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
    os.path.join(ROOT, "..", "..", "downloads", "pokocode-v1.1.3-local"))
PORT = int(os.environ.get("PORT") or 8933)
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

VER = "1.1.3"
PURPLE = "rgb(109, 40, 217)"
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

FOOT_NEED = ["초연", "대표 조미연", "396-21-01389", "제2026-서울마포-1412호",
             "pokokuji.kr@gmail.com", "17층", "결제·배송·환불"]


def rpc_body(fn, body):
    if fn == "ck_series_list":
        return SERIES
    if fn == "ck_public_lineup":
        # 1탄 라인업과 같은 14행 (last + A~M). img 는 th/ 없는 원본 경로 — app.js 가 assets/th/ 로 바꾼다.
        return [{"grade": "last", "name": "게이코 마스코트 우사기",
                 "img": "assets/ky-01-last-geisha-usagi.webp", "remaining": 1, "total": 1}] + [
            {"grade": g, "name": f"라인업 {g}상",
             "img": f"assets/ky-{i:02d}-{suf}.webp",
             "remaining": 1, "total": 1}
            for i, (g, suf) in enumerate([("A", "a-maiko-hachiware"), ("B", "b-maiko-chiikawa"),
                                          ("C", "c-wafuku-chiikawa"), ("D", "d-wafuku-hachiware"),
                                          ("E", "e-wafuku-usagi"), ("F", "f-wafuku-momonga"),
                                          ("G", "g-wafuku-shisa"), ("H", "h-wafuku-furuhonya"),
                                          ("I", "i-wafuku-kurimanju"), ("J", "j-wafuku-rakko"),
                                          ("K", "k-acrylic-stand"), ("L", "l-acrylic-keychain"),
                                          ("M", "m-sticker-collection")], start=2)]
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


CARD_JS = r"""
() => [...document.querySelectorAll('.scard')].map(c => {
  const g = s => c.querySelector(s);
  const cs = e => e ? getComputedStyle(e) : null;
  const pr = g('.pr'), prb = g('.pr b'), k = g('.ga-k'), v = g('.ga-v'), vb = g('.ga-v b');
  return {
    vol: g('.vol') ? g('.vol').textContent.trim() : null,
    price: pr ? pr.textContent.replace(/\s+/g, ' ').trim() : null,
    priceColor: cs(prb) ? cs(prb).color : null,
    priceFs: cs(prb) ? cs(prb).fontSize : null,
    unitColor: cs(pr) ? cs(pr).color : null,
    labelFs: cs(k) ? cs(k).fontSize : null,
    valueFs: cs(v) ? cs(v).fontSize : null,
    numFs: cs(vb) ? cs(vb).fontSize : null,
    num: vb ? vb.textContent.trim() : null,
    gauge: !!g('.gauge')
  };
})
"""

FOOT_JS = r"""
() => {
  const f = document.querySelector('#scHome .foot');
  const one = (sel) => {
    const e = f.querySelector(sel);
    if (!e) return null;
    const cs = getComputedStyle(e);
    const r = e.getBoundingClientRect();
    return { fs: cs.fontSize, align: cs.textAlign, color: cs.color,
             top: +r.top.toFixed(1), w: +r.width.toFixed(1),
             text: e.textContent.replace(/\s+/g, ' ').trim() };
  };
  const ps = [...f.querySelectorAll('p')].map(e => ({
    cls: (e.className || '').toString(), align: getComputedStyle(e).textAlign,
    fs: getComputedStyle(e).fontSize, text: e.textContent.replace(/\s+/g, ' ').trim()
  }));
  const links = [...f.querySelectorAll('.foot-links a')].map(a => ({
    t: a.textContent.trim(), r: a.getBoundingClientRect().top
  }));
  const fb = f.getBoundingClientRect();
  return {
    footAlign: getComputedStyle(f).textAlign,
    finfo: one('.finfo-p'), fnote: one('.fnote'), links: one('.foot-links'),
    dim: one('.foot-dim'), store: one('.fstore b'), storeEn: one('.fstore span'),
    ps, linkRows: [...new Set(links.map(l => Math.round(l.r)))].length,
    linkCount: links.length,
    h: +fb.height.toFixed(1),
    footText: f.textContent.replace(/\s+/g, ' ').trim()
  };
}
"""

MINFONT_JS = r"""
(sel) => {
  const root = sel ? document.querySelector(sel) : document.body;
  const vis = el => {
    if (!el || el.closest('[hidden]')) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const rows = [];
  for (const el of root.querySelectorAll('*')) {
    if (!vis(el)) continue;
    if (el.closest('.legal-body')) continue;
    let t = '';
    for (const n of el.childNodes) if (n.nodeType === 3) t += n.nodeValue;
    if (!t.trim()) continue;
    rows.push({ fs: parseFloat(getComputedStyle(el).fontSize), t: t.trim().slice(0, 24),
                c: (el.className || el.tagName).toString().slice(0, 28) });
  }
  return { total: rows.length,
           under11: rows.filter(r => r.fs < 10.99),
           under13: rows.filter(r => r.fs < 12.99),
           min: rows.length ? Math.min(...rows.map(r => r.fs)) : null,
           overX: document.documentElement.scrollWidth > window.innerWidth + 0.5 };
}
"""


async def run(width, height):
    from playwright.async_api import async_playwright

    tag = f"{width}x{height}"
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, bad = [], []
    res = []

    def check(name, ok, detail=""):
        res.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))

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
        pg.on("response", lambda r: bad.append((r.status, r.url)) if r.status >= 400 else None)

        async def route_rpc(route, request):
            if request.method == "OPTIONS":
                await route.continue_()
                return
            fn = request.url.split("/rest/v1/rpc/")[-1].split("?")[0]
            await route.fulfill(status=200, headers=CORS, body=json.dumps(rpc_body(fn, None)))

        await pg.route("**/rest/v1/rpc/**", route_rpc)

        await pg.goto(url)
        await pg.wait_for_timeout(1800)
        await pg.evaluate("() => document.fonts.ready")
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(450)

        # ---------- 버전 토큰 ----------
        ver = await pg.evaluate("CONFIG.version")
        assets = await pg.evaluate(
            "[...document.querySelectorAll('script[src],link[rel=stylesheet],link[rel*=icon],link[rel=preload]')]"
            ".map(e=>e.getAttribute('href')||e.getAttribute('src'))")
        footdim = (await pg.inner_text("#scHome .foot-dim")).strip()
        og = await pg.evaluate("(document.querySelector('meta[property=\"og:image\"]')||{}).content")
        check(f"CONFIG.version {VER}", ver == VER, ver)
        check(f"자산 토큰 ?v={VER} 일관", all(f"v={VER}" in (a or "") for a in assets),
              [a for a in assets if f"v={VER}" not in (a or "")])
        check(f"푸터 표기 v{VER}", f"v{VER}" in footdim, footdim)
        check("og:image 1024 + ?v=" + VER, "icon-1024.png" in (og or "") and f"v={VER}" in (og or ""), og)
        css = await pg.evaluate(f"fetch('styles.css?v={VER}').then(r=>r.text())")
        check("styles.css 에 v1.1.3 규칙 포함",
              ".scard .pr b{color:var(--blue)}" in css and "text-align:center" in css, len(css))

        # ---------- ① 금액 보라색 · ② 잔여 수량 축소 ----------
        cards = await pg.evaluate(CARD_JS)
        check("홈 카드 4장 렌더", len(cards) == 4, len(cards))
        check("카드 금액 = 브랜드 퍼플 rgb(109,40,217)",
              cards and all(c["priceColor"] == PURPLE for c in cards),
              [(c["vol"], c["priceColor"]) for c in cards])
        check("카드 금액 19px 유지", all(c["priceFs"] == "19px" for c in cards),
              [c["priceFs"] for c in cards])
        check("'/ 회' 단위는 회색 유지 (보라 아님)",
              all(c["unitColor"] != PURPLE for c in cards), [c["unitColor"] for c in cards])
        check("잔여 라벨 12.5px", all(c["labelFs"] == "12.5px" for c in cards),
              [c["labelFs"] for c in cards])
        check("잔여 수치 13.5px", all(c["valueFs"] == "13.5px" for c in cards),
              [c["valueFs"] for c in cards])
        check("잔여 굵은 숫자 14.5px", all(c["numFs"] == "14.5px" for c in cards),
              [c["numFs"] for c in cards])
        check("위계: 금액 19 > 잔여 숫자 14.5",
              all(float(c["priceFs"][:-2]) > float(c["numFs"][:-2]) for c in cards),
              [(c["priceFs"], c["numFs"]) for c in cards])
        print("      카드:", [(c["vol"], c["price"], c["num"]) for c in cards])

        await pg.evaluate("() => { const s = document.querySelector('#seriesSection'); if (s) window.scrollTo(0, s.getBoundingClientRect().top + window.scrollY - 8); }")
        await pg.wait_for_timeout(450)
        await pg.screenshot(path=os.path.join(OUT, f"home-cards-{tag}.png"))
        card = await pg.query_selector(".scard")
        if card:
            await card.screenshot(path=os.path.join(OUT, f"card-{tag}.png"))

        # ---------- ③④ 푸터 가운데 정렬 · 축소 ----------
        foot = await pg.evaluate(FOOT_JS)
        check("푸터 문단 전부 가운데 정렬",
              foot["footAlign"] == "center" and all(p["align"] == "center" for p in foot["ps"]),
              [(p["cls"], p["align"]) for p in foot["ps"]])
        check("사업자정보 문단(.finfo-p) 가운데 · 12.5px",
              foot["finfo"] and foot["finfo"]["align"] == "center" and foot["finfo"]["fs"] == "12.5px",
              f'{foot["finfo"] and foot["finfo"]["align"]} / {foot["finfo"] and foot["finfo"]["fs"]}')
        check("환불 안내(.fnote) 가운데 · 12.5px",
              foot["fnote"] and foot["fnote"]["align"] == "center" and foot["fnote"]["fs"] == "12.5px",
              f'{foot["fnote"] and foot["fnote"]["align"]} / {foot["fnote"] and foot["fnote"]["fs"]}')
        check("푸터 링크 12.5px · 4개 한 줄",
              foot["links"] and foot["links"]["fs"] == "12.5px" and foot["linkCount"] == 4 and foot["linkRows"] == 1,
              f'{foot["links"] and foot["links"]["fs"]} · {foot["linkCount"]}개 · {foot["linkRows"]}줄')
        check("버전줄(.foot-dim) 12px", foot["dim"] and foot["dim"]["fs"] == "12px", foot["dim"] and foot["dim"]["fs"])
        check("푸터 상호 14px / POKOCODE 12px",
              foot["store"] and foot["store"]["fs"] == "14px" and foot["storeEn"]["fs"] == "12px",
              f'{foot["store"]["fs"]} / {foot["storeEn"]["fs"]}')
        missing = [k for k in FOOT_NEED if k not in foot["footText"]]
        check("사업자 정보 문구 누락 0", not missing, missing or "all present")

        await pg.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
        await pg.wait_for_timeout(500)
        await pg.screenshot(path=os.path.join(OUT, f"footer-{tag}.png"))
        el = await pg.query_selector("#scHome .foot")
        if el:
            await el.screenshot(path=os.path.join(OUT, f"footer-only-{tag}.png"))

        # ---------- ⑤ 최소 글자 · 가로 넘침 ----------
        m = await pg.evaluate(MINFONT_JS, "#scHome")
        check("홈 11px 미만 텍스트 0", len(m["under11"]) == 0, m["under11"][:5] or f'min {m["min"]}px')
        print(f"      홈 텍스트 {m['total']}개 · 최소 {m['min']}px · 13px 미만 "
              f"{[(r['c'], r['fs'], r['t'][:12]) for r in m['under13']][:6]}")
        check("홈 가로 넘침 0", not m["overX"], m["overX"])
        await pg.evaluate("() => window.scrollTo(0,0)")
        await pg.wait_for_timeout(350)
        await pg.screenshot(path=os.path.join(OUT, f"home-{tag}.png"))

        # ---------- ⑦ 상세 회귀 ----------
        await pg.click(".scard")
        await pg.wait_for_timeout(1500)
        det = await pg.evaluate("() => ({ rows: document.querySelectorAll('.pline').length,"
                               " price: getComputedStyle(document.querySelector('#dPrice')).fontSize })")
        mdet = await pg.evaluate(MINFONT_JS, "#scDetail")
        check("상세 라인업 14행", det["rows"] == 14, det["rows"])
        check("상세 가격 19px 유지", det["price"] == "19px", det["price"])
        check("상세 11px 미만 0 · 가로 넘침 0",
              len(mdet["under11"]) == 0 and not mdet["overX"],
              f'min {mdet["min"]}px · overX {mdet["overX"]}')
        await pg.evaluate("() => { const b = document.querySelector('#scDetail .dback'); if (b) b.click(); }")
        await pg.wait_for_timeout(400)

        check("콘솔·페이지 오류 0", not logs, logs[:4])
        check("HTTP 4xx/5xx 0", not bad, bad[:5])
        await b.close()

    return res


async def main():
    import threading
    threading.Thread(target=serve, daemon=True).start()
    await wait_port()
    print("스크린샷:", OUT)
    results = []
    for w, h in ((390, 844), (360, 640)):
        results += await run(w, h)

    fails = [r for r in results if not r[2]]
    print(f"\n총 {len(results)}건 · PASS {len(results) - len(fails)} · FAIL {len(fails)}")
    for r in fails:
        print("  FAIL", r)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    asyncio.run(main())
