#!/usr/bin/env python3
"""포코코드 v1.1.6 — 상품 정보 모달 `2/2` 배지 잘림 + 당첨 결과 모달 상단 여백 검증 (실DB 무변경).

요청(조미연 님 2026-12-15 12:47, 아이폰): 상품 정보 모달의 `2/2` 배지 윗부분이 잘림,
당첨 결과 모달이 위로 너무 올라와 뒤 화면 파란 버튼이 비침.

검증 (390×844 · 360×640 · 390×660 카톡 인앱)
  1) 2탄(clinic) M상 «엔스카이 치이카와 반짝이 스티커 컬렉션 3» 모달 → 두 번째 이미지(2/2)
     · #pzIdx 가 #pzGal 안쪽(top >= gal.top + 8, right <= gal.right - 8)에 완전히 들어감
     · #pzGal 이 정사각(폭=높이, 오차 1px 이내), 화면 폭 안
  2) #resultModal .sheet 상단 여백: 시트 top 이 화면 위쪽에서 5% 이상 떨어짐(max-height ≤ 88dvh)
  3) 11px 미만 텍스트 0 · 가로 넘침 0 · 콘솔/HTTP 오류 0 · 쓰기 RPC 0회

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
    os.path.join(ROOT, "..", "downloads", "pokocode-v1.1.6-local"))
PORT = int(os.environ.get("PORT") or 8937)
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

VER = "1.1.6"
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
KAKAO_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.5.5")
ANDROID_UA = ("Mozilla/5.0 (Linux; Android 14; SM-S911N) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Mobile Safari/537.36")

# 실DB 읽기 응답을 그대로 쓰기 위해 로컬에서는 RPC 를 가로채지 않는다(읽기 전용).
# 다만 쓰기(테이블 POST/PATCH/REST)는 절대 나가지 않도록 막고 기록한다.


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
  const dots = document.querySelector('#pzDots');
  const tr = document.querySelector('#pzTrack');
  if (!gal) return null;
  const g = gal.getBoundingClientRect(), i = idx.getBoundingClientRect();
  const d = dots ? dots.getBoundingClientRect() : null;
  const slides = [...tr.querySelectorAll('.pz-slide')].map(s => {
    const r = s.getBoundingClientRect();
    const im = s.querySelector('img');
    return {x:+r.x.toFixed(1), w:+r.width.toFixed(1), h:+r.height.toFixed(1),
            imgLoaded: !!(im && im.complete && im.naturalWidth > 0),
            nat: im ? im.naturalWidth + 'x' + im.naturalHeight : null};
  });
  const cs = getComputedStyle(gal);
  const ics = getComputedStyle(idx);
  const sh = document.querySelector('#prizeModal .sheet');
  const shr = sh.getBoundingClientRect();
  return {
    text: idx.textContent.trim(),
    idxHidden: idx.hidden,
    gal: {x:+g.x.toFixed(1), y:+g.y.toFixed(1), w:+g.width.toFixed(1), h:+g.height.toFixed(1),
          top:+g.top.toFixed(1), right:+g.right.toFixed(1), bottom:+g.bottom.toFixed(1)},
    idx: {x:+i.x.toFixed(1), y:+i.y.toFixed(1), w:+i.width.toFixed(1), h:+i.height.toFixed(1),
          top:+i.top.toFixed(1), right:+i.right.toFixed(1), bottom:+i.bottom.toFixed(1)},
    inTop: +(i.top - g.top).toFixed(1),
    inRight: +(g.right - i.right).toFixed(1),
    inBottom: +(g.bottom - i.bottom).toFixed(1),
    galCS: {ar: cs.aspectRatio, mh: cs.maxHeight, radius: cs.borderRadius, ov: cs.overflow},
    idxCS: {top: ics.top, right: ics.right, fs: ics.fontSize},
    dotTop: d ? +(d.top - g.top).toFixed(1) : null,
    dotsBottom: d ? +(g.bottom - d.bottom).toFixed(1) : null,
    slides,
    count: (document.querySelector('#pzCount') || {}).textContent,
    name: (document.querySelector('#pzName') || {}).textContent,
    grade: (document.querySelector('#pzGrade') || {}).textContent,
    sheet: {top:+shr.top.toFixed(1), h:+shr.height.toFixed(1),
            mh: getComputedStyle(sh).maxHeight},
    vh: window.innerHeight, vw: window.innerWidth,
    vv: window.visualViewport ? +window.visualViewport.height.toFixed(1) : null,
    dpr: window.devicePixelRatio
  };
}
"""

RESULT_JS = r"""
() => {
  const m = document.querySelector('#resultModal');
  const sh = m.querySelector('.sheet');
  const cs = getComputedStyle(sh);
  const cs2 = getComputedStyle(m);
  return {mh: cs.maxHeight, padTop: cs.paddingTop, mPad: cs2.paddingTop,
          align: cs2.alignItems, vh: window.innerHeight,
          vv: window.visualViewport ? +window.visualViewport.height.toFixed(1) : null};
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
           min: rows.length ? Math.min(...rows.map(r => r.fs)) : null,
           overX: document.documentElement.scrollWidth > window.innerWidth + 0.5 };
}
"""

# 당첨 결과 모달을 실제 뽑기 없이 '내용이 긴' 상태로 재현한다.
#  · 시트 높이가 max-height 에 닿았을 때 위쪽 여백이 충분한지 본다(레이아웃만 확인, DB 무변경).
FILL_RESULT_JS = r"""
() => {
  const m = document.querySelector('#resultModal');
  const sh = m.querySelector('.sheet');
  const filler = document.createElement('div');
  filler.id = 'fillProbe';
  filler.style.cssText = 'height:2400px';
  sh.appendChild(filler);
  m.hidden = false;
  const r = sh.getBoundingClientRect();
  const out = {vh: window.innerHeight,
               vv: window.visualViewport ? +window.visualViewport.height.toFixed(1) : null,
               top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1), h: +r.height.toFixed(1),
               mh: getComputedStyle(sh).maxHeight,
               behindVisible: +(r.top).toFixed(1)};
  return out;
}
"""


async def run(width, height, ua, tag, base, rpc_log, writes):
    from playwright.async_api import async_playwright
    logs, bad, res, shots = [], [], [], {}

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

        # 대상이 라이브여도 동일하게 건다: 읽기 RPC 만 통과, 그 밖의 쓰기는 차단·기록.
        await pg.route("**/rest/v1/**", route_api)

        await pg.goto(base, wait_until="load")
        await pg.wait_for_timeout(2200)
        await pg.evaluate("() => document.fonts.ready")
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(450)

        ver = await pg.evaluate("CONFIG.version")
        check(f"CONFIG.version {VER}", ver == VER, ver)

        # ---------- 2탄 clinic → M상 ----------
        await pg.click('.scard[data-sid="clinic"]')
        await pg.wait_for_timeout(900)
        card = await pg.evaluate("""() => {
          const c = [...document.querySelectorAll('#prizeGrid [data-i]')]
            .find(e => (e.textContent || '').includes('반짝이 스티커'));
          if (!c) return null;
          c.scrollIntoView({block:'center'});
          return c.dataset.i;
        }""")
        check("2탄 M상 카드 찾기", card is not None, card)
        if card is None:
            await b.close()
            return res, shots
        await pg.wait_for_timeout(400)
        await pg.click(f'#prizeGrid [data-i="{card}"]')
        await pg.wait_for_timeout(700)
        check("상품 정보 모달 열림", await pg.is_visible("#prizeModal"))
        await pg.wait_for_timeout(400)

        g1 = await pg.evaluate(GAL_JS)
        check("이미지 2장 이상(멀티 갤러리)", g1 and len(g1["slides"]) >= 2, g1 and len(g1["slides"]))
        check("배지 첫 장 숨김 아님·문구 1 / 2", g1 and g1["text"] == f"1 / {len(g1['slides'])}", g1 and g1["text"])
        await pg.screenshot(path=os.path.join(OUT, f"prize-1of2-{tag}.png"))
        el = await pg.query_selector("#pzGal")
        if el:
            await el.screenshot(path=os.path.join(OUT, f"gal-1of2-{tag}.png"))

        # 두 번째 이미지 = 2/2
        await pg.click("#pzNext")
        await pg.wait_for_timeout(650)
        g2 = await pg.evaluate(GAL_JS)
        n = len(g2["slides"])
        check("2/2 로 이동", g2 and g2["text"] == f"2 / {n}", g2 and g2["text"])
        check("두 번째 이미지 로드", g2 and g2["slides"][1]["imgLoaded"], g2 and g2["slides"][1])
        check("갤러리 정사각(폭=높이 ±1)", g2 and abs(g2["gal"]["w"] - g2["gal"]["h"]) <= 1,
              g2 and (g2["gal"]["w"], g2["gal"]["h"]))
        check("갤러리 화면 폭 안", g2 and g2["gal"]["w"] <= width - 28 and g2["gal"]["x"] >= 12,
              g2 and g2["gal"])
        check("배지 위쪽 여유 ≥ 8px", g2 and g2["inTop"] >= 8, g2 and g2["inTop"])
        check("배지 오른쪽 여유 ≥ 8px", g2 and g2["inRight"] >= 8, g2 and g2["inRight"])
        check("배지 아래쪽 여유 ≥ 8px", g2 and g2["inBottom"] >= 8, g2 and g2["inBottom"])
        check("배지가 갤러리 안(사방 포함)", g2 and g2["inTop"] >= 8 and g2["inRight"] >= 8,
              g2 and (g2["inTop"], g2["inRight"]))
        print(f"      gal {g2['gal']['w']}×{g2['gal']['h']} · idx top+{g2['inTop']} right+{g2['inRight']}"
              f" · idx {g2['idx']['w']}×{g2['idx']['h']} · sheet {g2['sheet']['h']}px (max {g2['sheet']['mh']})")

        await pg.screenshot(path=os.path.join(OUT, f"prize-2of2-{tag}.png"))
        el = await pg.query_selector("#pzGal")
        if el:
            await el.screenshot(path=os.path.join(OUT, f"gal-2of2-{tag}.png"))
        el = await pg.query_selector("#pzIdx")
        if el:
            await el.screenshot(path=os.path.join(OUT, f"idx-only-{tag}.png"))
        shots["prize2of2"] = os.path.join(OUT, f"prize-2of2-{tag}.png")
        shots["gal2of2"] = os.path.join(OUT, f"gal-2of2-{tag}.png")

        mf = await pg.evaluate(MINFONT_JS, "#prizeModal")
        check("모달 11px 미만 텍스트 0", len(mf["under11"]) == 0,
              mf["under11"][:4] or f'min {mf["min"]}px')

        await pg.keyboard.press("Escape")
        await pg.wait_for_timeout(400)

        # ---------- 당첨 결과 모달 상단 여백 ----------
        rj = await pg.evaluate(RESULT_JS)
        probe = await pg.evaluate(FILL_RESULT_JS)
        await pg.wait_for_timeout(700)
        gap = probe["top"]
        check("결과 시트 높이 ≤ 뷰포트 89%", probe["h"] <= probe["vh"] * 0.89 + 1,
              f'높이 {probe["h"]} / vh {probe["vh"]} (max-h {probe["mh"]})')
        check("결과 시트 top 여백 ≥ 뷰포트 5%", gap >= probe["vh"] * 0.05,
              f'top {gap} / vh {probe["vh"]} (max-h {probe["mh"]})')
        print(f"      결과 시트 max-h {rj['mh']} · 긴 내용 높이 {probe['h']}px · top {gap}px")
        await pg.screenshot(path=os.path.join(OUT, f"result-tall-{tag}.png"))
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
