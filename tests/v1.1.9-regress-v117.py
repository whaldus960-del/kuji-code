#!/usr/bin/env python3
"""포코코드 v1.1.9 회귀 — 1~4탄 스마트스토어 상품 URL 연결·2/2 배지·결과 시트 여백 검증 (실DB 무변경).

(v1.1.7-ui-check.py 의 기대 버전만 1.1.9 로 바꾼 사본. v1.1.9 는 결과 모달 CSS·문구만
 고쳤으므로 이 화면들은 그대로여야 한다.)

원본 — 포코코드 v1.1.8 — 1~4탄 스마트스토어 상품 URL 연결 검증 (실DB 무변경).

요청(2026-12-15): 자사몰 대신 네이버 스마트스토어(`스튜디오 초연`)에서 결제를 받고,
상세 페이지의 `스마트스토어 구매` 버튼이 **그 탄의 상품 페이지**로 나가게 한다.

검증 (390×844 · 360×640 · 390×660 카톡 인앱)
  1) CONFIG.version 1.1.9 · 자산 ?v=1.1.9 일관 · 푸터 표기 v1.1.9
  2) 시리즈 4개(kyoto·clinic·enima·usagi) 각각 상세에서 `#btnStore` 클릭 →
     새 탭이 **그 탄의 상품 URL** 로 열림 (URL 은 컨텍스트 라우트로 스텁 응답, 네이버에 부하 없음)
     · 4개 URL 이 서로 다름 · vol→상품 매핑 표(STORE_URLS)와 일치
  3) URL 이 있으므로 `오픈 준비 중` 토스트가 뜨지 않음
  4) 회귀: 상품 정보 모달 2/2 배지가 갤러리 안(사방 ≥8px) · 결과 시트 top 여백 ≥ 뷰포트 5%
     · 11px 미만 텍스트 0 · 가로 넘침 0 · 콘솔/HTTP 오류 0 · 쓰기 RPC 0회

BASE_URL 로 대상(로컬/라이브)을 바꾼다. SHOT_DIR 는 스크린샷 폴더.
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
LIVE = os.environ.get("BASE_URL")
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(ROOT, "..", "downloads", "pokocode-v1.1.9-regress117"))
PORT = int(os.environ.get("PORT") or 8962)
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

VER = "1.1.9"
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
KAKAO_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.5.5")
ANDROID_UA = ("Mozilla/5.0 (Linux; Android 14; SM-S911N) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Mobile Safari/537.36")

# 조미연 님이 등록 완료한 스마트스토어 상품(2026-12-15 확인)
EXPECTED = {
    "kyoto":  ("1탄", "https://smartstore.naver.com/mongsine/products/13949496477"),
    "clinic": ("2탄", "https://smartstore.naver.com/mongsine/products/13951581168"),
    "enima":  ("3탄", "https://smartstore.naver.com/mongsine/products/13951565605"),
    "usagi":  ("4탄", "https://smartstore.naver.com/mongsine/products/13950363070"),
}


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


GAL_JS = r"""
() => {
  const gal = document.querySelector('#pzGal');
  const idx = document.querySelector('#pzIdx');
  const tr = document.querySelector('#pzTrack');
  if (!gal || !idx || !tr) return null;
  const g = gal.getBoundingClientRect(), i = idx.getBoundingClientRect();
  const slides = [...tr.querySelectorAll('.pz-slide')].map(s => {
    const im = s.querySelector('img');
    return { imgLoaded: !!(im && im.complete && im.naturalWidth > 0) };
  });
  return { text: idx.textContent.trim(), count: slides.length,
    w: +g.width.toFixed(1), h: +g.height.toFixed(1), x: +g.x.toFixed(1),
    inTop: +(i.top - g.top).toFixed(1), inRight: +(g.right - i.right).toFixed(1),
    inBottom: +(g.bottom - i.bottom).toFixed(1), slides };
}
"""

RESULT_JS = r"""
() => {
  const m = document.querySelector('#resultModal');
  const sh = m.querySelector('.sheet');
  const cs = getComputedStyle(sh);
  return { mh: cs.maxHeight, vh: window.innerHeight };
}
"""

FILL_RESULT_JS = r"""
() => {
  const m = document.querySelector('#resultModal');
  const sh = m.querySelector('.sheet');
  if (document.querySelector('#fillProbe')) return null;
  const filler = document.createElement('div');
  filler.id = 'fillProbe';
  filler.style.cssText = 'height:2400px';
  sh.appendChild(filler);
  m.hidden = false;
  const r = sh.getBoundingClientRect();
  return { vh: window.innerHeight, top: +r.top.toFixed(1), h: +r.height.toFixed(1),
           mh: getComputedStyle(sh).maxHeight };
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
    let t = '';
    for (const n of el.childNodes) if (n.nodeType === 3) t += n.nodeValue;
    if (!t.trim()) continue;
    rows.push({ fs: parseFloat(getComputedStyle(el).fontSize), t: t.trim().slice(0, 24) });
  }
  return { total: rows.length, under11: rows.filter(r => r.fs < 10.99),
           min: rows.length ? Math.min(...rows.map(r => r.fs)) : null };
}
"""


async def run(width, height, ua, tag, base, rpc_log, writes):
    from playwright.async_api import async_playwright
    logs, bad, res, shots = [], [], [], {}
    opened = []

    def check(name, ok, detail=""):
        res.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": width, "height": height},
                                  device_scale_factor=3, locale="ko-KR",
                                  timezone_id="Asia/Seoul", user_agent=ua)
        pg = await ctx.new_page()
        pg.on("console", lambda m: logs.append(("console", m.text)) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        pg.on("response", lambda r: bad.append((r.status, r.url)) if r.status >= 400 else None)

        async def route_api(route, request):
            if request.method == "OPTIONS":
                await route.continue_()
                return
            if "/rest/v1/rpc/" in request.url:
                rpc_log.append(request.url.split("/rest/v1/rpc/")[-1].split("?")[0])
                await route.continue_()          # 실DB 읽기(공개 데이터) 그대로 사용
                return
            writes.append(request.method + " " + request.url)
            await route.fulfill(status=200, headers=CORS, body="[]")

        await pg.route("**/rest/v1/**", route_api)

        # 스마트스토어로 나가는 새 탭은 스텁으로 응답 — 실제 URL 만 확인하고 네이버에는 요청하지 않는다
        async def route_store(route, request):
            opened.append(request.url)
            await route.fulfill(status=200, headers={"content-type": "text/html; charset=utf-8"},
                                body="<html><title>STORE-STUB</title><body>stub</body></html>")
        await ctx.route("https://smartstore.naver.com/**", route_store)

        await pg.goto(base, wait_until="load")
        await pg.wait_for_timeout(2200)
        await pg.evaluate("() => document.fonts.ready")
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(450)

        ver = await pg.evaluate("CONFIG.version")
        check(f"CONFIG.version {VER}", ver == VER, ver)
        assets = await pg.evaluate(
            "[...document.querySelectorAll('script[src],link[rel=stylesheet],link[rel*=icon],link[rel=preload]')]"
            ".map(e=>e.getAttribute('href')||e.getAttribute('src'))")
        check(f"자산 토큰 ?v={VER} 일관", all(f"v={VER}" in (a or "") for a in assets),
              [a for a in assets if f"v={VER}" not in (a or "")])
        footdim = (await pg.inner_text("#scHome .foot-dim")).strip()
        check(f"푸터 표기 v{VER}", f"v{VER}" in footdim, footdim)

        # 표(STORE_URLS) 자체가 vol 1~4 를 정확히 들고 있는지 (DB 필드 없음 → 표 값 그대로)
        mapped = await pg.evaluate(
            "() => [1,2,3,4].map(v => STORE_URLS[v])")
        check("STORE_URLS 1~4 모두 채워짐", all(mapped), mapped)
        check("STORE_URLS 값이 기대 URL 과 일치",
              mapped == [EXPECTED[s][1] for s in ("kyoto", "clinic", "enima", "usagi")], mapped)
        check("STORE_URLS 4개 서로 다름", len(set(mapped)) == 4, len(set(mapped)))
        # 시리즈 vol → 표 URL 해석 (seriesStoreUrl 경유)
        viaFn = await pg.evaluate(
            "() => ['kyoto','clinic','enima','usagi'].map(sid => seriesStoreUrl(seriesOf(sid)))")
        check("seriesStoreUrl(시리즈) → 각 탄 URL",
              viaFn == [EXPECTED[s][1] for s in ("kyoto", "clinic", "enima", "usagi")], viaFn)

        # ---------- 탄별 구매 버튼 클릭 → 새 탭 URL ----------
        for sid, (vol_label, url) in EXPECTED.items():
            await pg.click(f'.scard[data-sid="{sid}"]')
            await pg.wait_for_timeout(1500)
            bar = await pg.evaluate("""() => {
              const bar = document.querySelector('#dbar');
              const sb = document.querySelector('#btnStore'), cb = document.querySelector('#btnOpenCode');
              if (!bar) return null;
              const s = sb.getBoundingClientRect(), c = cb.getBoundingClientRect();
              return { barHidden: bar.hidden, storeHidden: sb.hidden,
                       storeText: sb.textContent.replace(/\\s+/g,' ').trim(),
                       sameRow: Math.abs(s.top - c.top) < 2, storeW: +s.width.toFixed(1),
                       gap: +(c.left - s.right).toFixed(1),
                       overX: document.documentElement.scrollWidth > window.innerWidth + 0.5 };
            }""")
            check(f"{vol_label} 상세 하단 바 표시", bar and not bar["barHidden"], bar and bar["barHidden"])
            check(f"{vol_label} 스마트스토어 구매 버튼 노출·2버튼 나란히",
                  bar and not bar["storeHidden"] and "스마트스토어 구매" in bar["storeText"]
                  and bar["sameRow"] and bar["gap"] >= 4, bar and (bar["storeText"], bar["sameRow"], bar["gap"]))

            before = len(opened)
            try:
                async with ctx.expect_page(timeout=8000) as pinfo:
                    await pg.click("#btnStore")
                popup = await pinfo.value
                await popup.wait_for_load_state("load", timeout=8000)
                got_url = popup.url
                await popup.close()
            except Exception as e:                       # noqa: BLE001
                got_url = f"(새 탭 없음: {type(e).__name__})"
            check(f"{vol_label} 구매 버튼 → 이 탄 상품 URL",
                  got_url == url, f"{got_url}")
            check(f"{vol_label} 요청 URL 1건 일치", opened[before:][-1:] == [url], opened[before:])
            # 토스트가 뜨지 않아야 한다(URL 이 있으므로)
            toast = await pg.evaluate("""() => { const t = document.querySelector('#toast');
                return t && !t.hidden ? t.textContent.trim() : null; }""")
            check(f"{vol_label} '오픈 준비 중' 토스트 없음",
                  not (toast and "오픈 준비 중" in toast), toast)
            shots[f"{sid}-bar"] = os.path.join(OUT, f"detail-bar-{sid}-{tag}.png")
            el = await pg.query_selector("#dbar")
            if el:
                await el.screenshot(path=shots[f"{sid}-bar"])
            if sid == "kyoto":
                await pg.screenshot(path=os.path.join(OUT, f"detail-kyoto-{tag}.png"))

            await pg.evaluate("() => { const b = document.querySelector('#scDetail .dback'); if (b) b.click(); }")
            await pg.wait_for_timeout(700)

        check("네이버로 실제 요청 나간 탭 4개 모두 스텁 처리",
              len(opened) == 4, opened)

        # ---------- 회귀 ① 2탄 M상 상품 정보 모달 2/2 배지 ----------
        await pg.click('.scard[data-sid="clinic"]')
        await pg.wait_for_timeout(1200)
        card = await pg.evaluate("""() => {
          const c = [...document.querySelectorAll('#prizeGrid [data-i]')]
            .find(e => (e.textContent || '').includes('반짝이 스티커'));
          if (!c) return null;
          c.scrollIntoView({block:'center'});
          return c.dataset.i;
        }""")
        check("2탄 M상 카드 찾기", card is not None, card)
        if card is not None:
            await pg.wait_for_timeout(300)
            await pg.click(f'#prizeGrid [data-i="{card}"]')
            await pg.wait_for_timeout(700)
            await pg.click("#pzNext")
            await pg.wait_for_timeout(650)
            g2 = await pg.evaluate(GAL_JS)
            n = g2["count"] if g2 else 0
            check("갤러리 2/2 로 이동", g2 and g2["text"] == f"2 / {n}", g2 and g2["text"])
            check("두 번째 이미지 로드", g2 and len(g2["slides"]) > 1 and g2["slides"][1]["imgLoaded"],
                  g2 and g2["slides"])
            check("갤러리 정사각(폭=높이 ±1)", g2 and abs(g2["w"] - g2["h"]) <= 1, g2 and (g2["w"], g2["h"]))
            check("배지 사방 여유 ≥ 8px", g2 and g2["inTop"] >= 8 and g2["inRight"] >= 8 and g2["inBottom"] >= 8,
                  g2 and (g2["inTop"], g2["inRight"], g2["inBottom"]))
            await pg.screenshot(path=os.path.join(OUT, f"prize-2of2-{tag}.png"))
            mf = await pg.evaluate(MINFONT_JS, "#prizeModal")
            check("모달 11px 미만 텍스트 0", len(mf["under11"]) == 0,
                  mf["under11"][:4] or f'min {mf["min"]}px')
            await pg.keyboard.press("Escape")
            await pg.wait_for_timeout(400)

        # ---------- 회귀 ② 결과 시트 상단 여백 ----------
        rj = await pg.evaluate(RESULT_JS)
        probe = await pg.evaluate(FILL_RESULT_JS)
        await pg.wait_for_timeout(700)
        check("결과 시트 top 여백 ≥ 뷰포트 5%", probe and probe["top"] >= probe["vh"] * 0.05,
              probe and f'top {probe["top"]} / vh {probe["vh"]} (max-h {rj["mh"]})')
        await pg.evaluate("""() => {
          const f = document.querySelector('#fillProbe'); if (f) f.remove();
          document.querySelector('#resultModal').hidden = true;
        }""")

        await pg.wait_for_timeout(200)
        over = await pg.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 0.5")
        check("가로 넘침 0", not over, over)
        check("콘솔·페이지 오류 0", not logs, logs[:3])
        check("HTTP 4xx/5xx 0", not bad, bad[:3])
        await b.close()
    return res, shots


async def main():
    import threading
    base = LIVE
    if not base:
        threading.Thread(target=serve, daemon=True).start()
        await wait_port()
        base = f"http://127.0.0.1:{PORT}/index.html"
    print("대상:", base, "\n스크린샷:", OUT)
    results, allshots, rpc_log, writes = [], {}, [], []
    for w, h, ua, tag in [(390, 844, IPHONE_UA, "390x844"),
                          (360, 640, ANDROID_UA, "360x640"),
                          (390, 660, KAKAO_UA, "390x660-kakao")]:
        r, sh = await run(w, h, ua, tag, base, rpc_log, writes)
        results += r
        allshots[tag] = sh

    passed = sum(1 for x in results if x[2])
    print("\n" + "=" * 62)
    print(f"결과: {passed}/{len(results)} PASS")
    for x in results:
        if not x[2]:
            print(f"  FAIL [{x[0]}] {x[1]} :: {x[3]}")
    print("RPC(읽기):", sorted(set(rpc_log)))
    print("쓰기 시도:", writes or "0회")
    print("스크린샷:", json.dumps(allshots, ensure_ascii=False, indent=1))
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump({"passed": passed, "total": len(results),
                   "fail": [x for x in results if not x[2]],
                   "rpc": sorted(set(rpc_log)), "writes": writes, "shots": allshots},
                  f, ensure_ascii=False, indent=1)
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
