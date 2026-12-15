#!/usr/bin/env python3
"""포코코드 v1.1.5 — 홈 화면 추가 배너 + 기종별 설치 안내 모달 검증 (실DB 무변경).

요청(조미연 님 2026-12-15): "홈 화면에 추가하고 신상 오픈 · 실시간 잔여수량 바로 확인하기"
  · iOS 자동 푸시가 오는 것처럼 오해되는 표현 없이, 앱처럼 바로 열어 확인하는 취지

검증 (390×844 · 360×640, 로컬·라이브 공용)
  1) 버전 1.1.5 통일 (CONFIG·자산 토큰·푸터·manifest)
  2) 배너: 시리즈 카드/정품 검수 안내 아래 · '이용 안내' 위, 문구·아이콘·'방법 보기', 잘림·넘침 0
  3) 배너 탭 → 설치 안내 모달 열림, 기종(iOS/Android) 하이라이트, 카톡 인앱 팁 숨김
  4) 카톡 인앱 UA → 상단 강조 팁 노출(카카오톡 문구)
  5) 닫기: 확인 · × · 배경 클릭 · ESC
  6) standalone 실행 → 배너 숨김
  7) 11px 미만 텍스트 0 · 가로 넘침 0 · 콘솔/HTTP 오류 0
  8) ck_* RPC는 읽기 4종뿐, 쓰기 RPC 0회

BASE_URL 환경변수로 대상 사이트를 바꾼다(기본: 로컬 정적 서버).
SHOT_DIR 는 스크린샷 폴더.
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
    os.path.join(ROOT, "..", "downloads", "pokocode-v1.1.5-local"))
PORT = int(os.environ.get("PORT") or 8935)
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

VER = "1.1.5"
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

IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
KAKAO_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.5.5")
ANDROID_UA = ("Mozilla/5.0 (Linux; Android 14; SM-S911N) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Mobile Safari/537.36")


def rpc_body(fn, body):
    if fn == "ck_series_list":
        return SERIES
    if fn == "ck_public_lineup":
        return [{"grade": "last", "name": "게이코 마스코트 우사기",
                 "img": "assets/ky-01-last-geisha-usagi.webp", "remaining": 1, "total": 1}]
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
    rows.push({ fs: parseFloat(getComputedStyle(el).fontSize), t: t.trim().slice(0, 24),
                c: (el.className || el.tagName).toString().slice(0, 28) });
  }
  return { total: rows.length, under11: rows.filter(r => r.fs < 10.99),
           min: rows.length ? Math.min(...rows.map(r => r.fs)) : null,
           overX: document.documentElement.scrollWidth > window.innerWidth + 0.5 };
}
"""

BANNER_JS = r"""
() => {
  const b = document.querySelector('#installBanner');
  if (!b) return null;
  const cs = getComputedStyle(b);
  const r = b.getBoundingClientRect();
  const sub = b.querySelector('.inst-sub'), main = b.querySelector('.inst-main');
  const go = b.querySelector('.inst-go');
  const txt = e => e ? { t: e.textContent.replace(/\s+/g, ' ').trim(),
                         fs: getComputedStyle(e).fontSize,
                         cut: e.scrollWidth > e.clientWidth + 1, w: +e.getBoundingClientRect().width.toFixed(1) } : null;
  return {
    hidden: b.hasAttribute('hidden') || cs.display === 'none',
    text: b.textContent.replace(/\s+/g, ' ').trim(),
    sub: txt(sub), main: txt(main), go: txt(go),
    icon: !!b.querySelector('.inst-ic img'),
    iconLoaded: (() => { const im = b.querySelector('.inst-ic img'); return !!(im && im.complete && im.naturalWidth > 0); })(),
    rect: { x: +r.x.toFixed(1), y: +r.y.toFixed(1), w: +r.width.toFixed(1), h: +r.height.toFixed(1) },
    radius: cs.borderRadius,
    aria: b.getAttribute('aria-controls'),
    /* 문서 순서: 정품 검수 안내 < 배너 < 이용 안내 */
    afterSealNote: (() => {
      const n = document.querySelector('#scHome .trust.seal-note');
      return !!(n && (n.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING));
    })(),
    beforeGuide: (() => {
      const g = document.querySelector('#guideHome');
      return !!(g && (b.compareDocumentPosition(g) & Node.DOCUMENT_POSITION_FOLLOWING));
    })(),
    beforeFooter: (() => {
      const f = document.querySelector('#scHome .foot');
      return !!(f && (b.compareDocumentPosition(f) & Node.DOCUMENT_POSITION_FOLLOWING));
    })()
  };
}
"""

MODAL_JS = r"""
() => {
  const m = document.querySelector('#installModal');
  const sh = m.querySelector('.inst-sheet');
  const vis = el => { const cs = el && getComputedStyle(el);
    return !!(el && !el.closest('[hidden]') && cs.display !== 'none' && cs.visibility !== 'hidden'); };
  const r = sh.getBoundingClientRect();
  return {
    open: vis(m),
    w: +r.width.toFixed(1), h: +r.height.toFixed(1),
    top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1),
    vh: window.innerHeight, vw: window.innerWidth,
    title: (m.querySelector('#installTitle') || {}).textContent,
    lead: (m.querySelector('#installLead') || {}).textContent.replace(/\s+/g, ' ').trim(),
    tipOn: vis(m.querySelector('#installInapp')),
    tipTitle: (m.querySelector('#installInappTitle') || {}).textContent,
    tipText: (m.querySelector('#installInapp') || {}).textContent.replace(/\s+/g, ' ').trim(),
    iosOn: m.querySelector('#stepIos').classList.contains('on'),
    aosOn: m.querySelector('#stepAos').classList.contains('on'),
    steps: [...m.querySelectorAll('.isteps .iflow')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
    osNames: [...m.querySelectorAll('.isteps .ios-name')].map(e => e.textContent.replace(/\s+/g, ' ').trim()),
    note: (m.querySelector('.inote') || {}).textContent.replace(/\s+/g, ' ').trim(),
    ok: (m.querySelector('#installOk') || {}).textContent,
    hasX: !!m.querySelector('#installClose'),
    bodyLocked: getComputedStyle(document.body).position === 'fixed'
  };
}
"""


async def run(width, height, ua, tag, base, shot_prefix, npm: dict, kakao=False):
    from playwright.async_api import async_playwright

    url = base
    logs, bad = [], []
    rpc, writes = [], []
    res = []
    shots = {}

    def check(name, ok, detail=""):
        res.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": width, "height": height},
                                  device_scale_factor=2, locale="ko-KR",
                                  timezone_id="Asia/Seoul", user_agent=ua)
        pg = await ctx.new_page()
        pg.on("console", lambda m: logs.append(("console", m.text)) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        pg.on("response", lambda r: bad.append((r.status, r.url)) if r.status >= 400 else None)

        # Supabase 는 RPC 를 POST 로 부르므로 메서드로 읽기/쓰기를 가르지 않고 경로로 가른다.
        #   /rest/v1/rpc/<함수>  → 읽기 함수(가짜 응답)
        #   그 밖 /rest/v1/*     → 테이블 쓰기 시도 = 기록 후 차단 (실DB 무변경)
        async def route_api(route, request):
            if request.method == "OPTIONS":
                await route.continue_()
                return
            if "/rest/v1/rpc/" in request.url:
                fn = request.url.split("/rest/v1/rpc/")[-1].split("?")[0]
                rpc.append(fn)
                if fn not in ("ck_series_list", "ck_public_lineup", "ck_ticket_map",
                              "ck_recent_draws", "ck_code_check", "ck_code_lookup"):
                    writes.append("RPC " + fn)
                await route.fulfill(status=200, headers=CORS, body=json.dumps(rpc_body(fn, None)))
                return
            if request.method in ("POST", "PATCH", "PUT", "DELETE"):
                writes.append(request.method + " " + request.url)
            await route.fulfill(status=200, headers=CORS, body="[]")

        if not LIVE:
            await pg.route("**/rest/v1/**", route_api)

        await pg.goto(url, wait_until="load")
        await pg.wait_for_timeout(1900)
        await pg.evaluate("() => document.fonts.ready")
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(450)

        # ---------- 버전 ----------
        ver = await pg.evaluate("CONFIG.version")
        assets = await pg.evaluate(
            "[...document.querySelectorAll('script[src],link[rel=stylesheet],link[rel*=icon],link[rel=preload]')]"
            ".map(e=>e.getAttribute('href')||e.getAttribute('src'))")
        footdim = (await pg.inner_text("#scHome .foot-dim")).strip()
        man = await pg.evaluate("fetch('manifest.webmanifest').then(r=>r.text())")
        check(f"CONFIG.version {VER}", ver == VER, ver)
        check(f"자산 토큰 ?v={VER} 일관", all(f"v={VER}" in (a or "") for a in assets),
              [a for a in assets if f"v={VER}" not in (a or "")])
        check(f"manifest 아이콘 ?v={VER}", f"v={VER}" in man, (man or "")[:0])
        check(f"푸터 표기 v{VER}", f"v{VER}" in footdim, footdim)

        # ---------- 1-1. 홈 회귀 (카드 4장) ----------
        cards = await pg.evaluate("() => document.querySelectorAll('.scard').length")
        check("홈 시리즈 카드 4장 회귀 없음", cards == 4, cards)

        # ---------- 2. 배너 ----------
        await pg.evaluate("() => { const b = document.querySelector('#installBanner'); if (b) b.scrollIntoView({block:'center'}); }")
        await pg.wait_for_timeout(500)
        ban = await pg.evaluate(BANNER_JS)
        check("배너 존재·노출", ban and not ban["hidden"], ban and ban["hidden"])
        check("배너 문구(신상 오픈·실시간 잔여수량)", ban and "신상 오픈" in ban["text"] and "실시간 잔여수량" in ban["text"], ban and ban["text"])
        check("배너 메인 문구(홈 화면에 포코코드 앱 추가)", ban and "홈 화면에" in (ban["main"]["t"] or ""), ban and ban["main"])
        check("배너 우측 '방법 보기'", ban and "방법 보기" in (ban["go"]["t"] or ""), ban and ban["go"])
        check("배너 아이콘 로드", ban and ban["icon"] and ban["iconLoaded"], ban and ban["iconLoaded"])
        check("배너 텍스트 잘림 0", ban and not ban["sub"]["cut"] and not ban["main"]["cut"] and not ban["go"]["cut"],
              ban and [ban["sub"], ban["main"], ban["go"]])
        check("배너 위치: 정품 검수 안내 아래 · 이용 안내 위",
              ban and ban["afterSealNote"] and ban["beforeGuide"] and ban["beforeFooter"], ban and (ban["afterSealNote"], ban["beforeGuide"]))
        check("배너 폭이 화면 안", ban and ban["rect"]["w"] <= width - 20 and ban["rect"]["x"] >= 10,
              ban and ban["rect"])
        check("배너 aria-controls=installModal", ban and ban["aria"] == "installModal", ban and ban["aria"])
        print(f"      배너 {ban['rect']['w']}×{ban['rect']['h']} · sub {ban['sub']['fs']} · main {ban['main']['fs']}")

        stem = f"{width}" if not kakao else f"{width}-kakao"
        shot_banner = os.path.join(OUT, f"home-banner-{stem}.png")
        await pg.screenshot(path=shot_banner)
        shots["banner"] = shot_banner
        el = await pg.query_selector("#installBanner")
        if el:
            await el.screenshot(path=os.path.join(OUT, f"banner-only-{stem}.png"))

        # ---------- 3. 배너 탭 → 모달 ----------
        await pg.click("#installBanner")
        await pg.wait_for_timeout(500)
        md = await pg.evaluate(MODAL_JS)
        check("배너 탭 → 설치 안내 모달 열림", md["open"], md["open"])
        check("모달 제목·본문", "10초" in (md["title"] or "") and "앱처럼 바로 열려" in (md["lead"] or ""),
              (md["title"], md["lead"]))
        check("기종별 2단계 안내(아이폰/안드로이드)", len(md["steps"]) == 2 and len(md["osNames"]) == 2,
              md["osNames"])
        check("iPhone Safari 경로(공유 → 홈 화면에 추가 → 추가)",
              "공유" in md["steps"][0] and "홈 화면에 추가" in md["steps"][0] and "추가" in md["steps"][0], md["steps"][0])
        check("Android 경로(⋮ → 홈 화면에 추가/앱 설치)",
              "홈 화면에 추가" in md["steps"][1] and "앱 설치" in md["steps"][1], md["steps"][1])
        is_ios = "iPhone" in ua or "iPad" in ua
        check("현재 기종 하이라이트 (iPhone)" if is_ios else "현재 기종 하이라이트 (Android)",
              md["iosOn"] == is_ios and md["aosOn"] != is_ios, f'ios {md["iosOn"]} / aos {md["aosOn"]}')
        check("푸시 알림 약속 없음 — '알림은 오지 않아요' 명시",
              "자동 알림" in (md["note"] or "") and "오지 않아요" in (md["note"] or ""), md["note"])
        check("확인 버튼·× 버튼 존재", (md["ok"] or "").strip() == "확인" and md["hasX"], (md["ok"], md["hasX"]))
        check("모달 창이 화면 안(상하 여백 ≥8)", md["top"] >= 8 and md["bottom"] <= md["vh"] - 8,
              (md["top"], md["bottom"], md["vh"]))
        check("모달 뒤 배경 스크롤 잠금", md["bodyLocked"], md["bodyLocked"])
        mfont = await pg.evaluate(MINFONT_JS, "#installModal")
        check("모달 11px 미만 텍스트 0", len(mfont["under11"]) == 0, mfont["under11"][:5] or f'min {mfont["min"]}px')
        # 카톡 인앱이면 상단 팁
        if "KAKAOTALK" in ua:
            check("카톡 인앱 팁 노출·문구", md["tipOn"] and "카카오톡" in (md["tipTitle"] or ""), (md["tipOn"], md["tipTitle"]))
            check("카톡 팁: 기본 브라우저로 열기 안내", "기본 브라우저" in (md["tipText"] or ""), md["tipText"])
        else:
            check("일반 브라우저: 인앱 팁 숨김", not md["tipOn"], md["tipOn"])

        shot_modal = os.path.join(OUT, f"install-modal-{stem}.png")
        await pg.screenshot(path=shot_modal)
        shots["modal"] = shot_modal

        # ---------- 5. 닫기 4종 ----------
        await pg.click("#installOk")
        await pg.wait_for_timeout(300)
        check("확인 → 모달 닫힘", not await pg.is_visible("#installModal"))
        check("닫은 뒤 스크롤 잠금 해제", not await pg.evaluate("() => getComputedStyle(document.body).position === 'fixed'"))

        await pg.click("#installBanner"); await pg.wait_for_timeout(300)
        await pg.click("#installClose"); await pg.wait_for_timeout(250)
        check("× → 모달 닫힘", not await pg.is_visible("#installModal"))

        await pg.click("#installBanner"); await pg.wait_for_timeout(300)
        await pg.mouse.click(6, height // 2); await pg.wait_for_timeout(300)
        check("배경 클릭 → 모달 닫힘", not await pg.is_visible("#installModal"))

        await pg.click("#installBanner"); await pg.wait_for_timeout(300)
        await pg.keyboard.press("Escape"); await pg.wait_for_timeout(300)
        check("ESC → 모달 닫힘", not await pg.is_visible("#installModal"))

        # ---------- 7. 최소 글자·가로 넘침 ----------
        await pg.evaluate("() => window.scrollTo(0,0)")
        await pg.wait_for_timeout(300)
        m = await pg.evaluate(MINFONT_JS, "#scHome")
        check("홈 11px 미만 텍스트 0", len(m["under11"]) == 0, m["under11"][:5] or f'min {m["min"]}px')
        check("홈 가로 넘침 0", not m["overX"], m["overX"])
        print(f"      홈 텍스트 {m['total']}개 · 최소 {m['min']}px")

        await pg.screenshot(path=os.path.join(OUT, f"full-{stem}.png"), full_page=True)

        check("콘솔·페이지 오류 0", not logs, logs[:4])
        check("HTTP 4xx/5xx 0", not bad, bad[:5])
        await b.close()

    npm.update({"rpc": sorted(set(rpc)), "writes": writes})
    return res, shots


async def standalone_run(width, height, base, tag):
    """홈 화면 앱(standalone)으로 실행 중이면 배너를 숨긴다"""
    from playwright.async_api import async_playwright
    res = []

    def check(name, ok, detail=""):
        res.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": width, "height": height}, device_scale_factor=2,
                                  locale="ko-KR", timezone_id="Asia/Seoul", user_agent=IPHONE_UA)
        await ctx.add_init_script("""
          const mm = window.matchMedia.bind(window);
          window.matchMedia = q => (/display-mode:\\s*standalone/.test(q))
            ? { matches: true, media: q, addEventListener(){}, removeEventListener(){}, addListener(){}, removeListener(){}, onchange: null }
            : mm(q);
          Object.defineProperty(window.navigator, 'standalone', { get: () => true, configurable: true });
        """)
        pg = await ctx.new_page()

        async def route_rpc(route, request):
            fn = request.url.split("/rest/v1/rpc/")[-1].split("?")[0]
            await route.fulfill(status=200, headers=CORS, body=json.dumps(rpc_body(fn, None)))

        if not LIVE:
            await pg.route("**/rest/v1/rpc/**", route_rpc)
        await pg.goto(base, wait_until="load")
        await pg.wait_for_timeout(1600)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(400)
        st = await pg.evaluate("""() => ({
          standalone: !!(window.matchMedia('(display-mode: standalone)').matches || navigator.standalone),
          bannerHidden: (() => { const b = document.querySelector('#installBanner');
            if (!b) return null; return b.hidden || getComputedStyle(b).display === 'none'; })()
        })""")
        check("standalone 감지", st["standalone"], st["standalone"])
        check("standalone 실행 시 배너 숨김", st["bannerHidden"] is True, st["bannerHidden"])
        await pg.screenshot(path=os.path.join(OUT, f"standalone-{width}.png"))
        await b.close()
    return res


async def main():
    import threading
    base = LIVE
    if not base:
        threading.Thread(target=serve, daemon=True).start()
        await wait_port()
        base = f"http://127.0.0.1:{PORT}/index.html"
    print("대상:", base, "\n스크린샷:", OUT)
    results, allshots, npm = [], {}, {}
    runs = [(390, 844, IPHONE_UA, "390x844"), (360, 640, ANDROID_UA, "360x640")]
    for w, h, ua, tag in runs:
        r, sh = await run(w, h, ua, tag, base, "", npm)
        results += r
        allshots.update({f"{w}": sh})
    # 카톡 인앱 (390) — 팁 노출 확인
    r, sh = await run(390, 700, KAKAO_UA, "390x700-kakao", base, "", npm, kakao=True)
    results += r
    allshots["kakao"] = sh
    # standalone
    results += await standalone_run(390, 844, base, "standalone-390")

    passed = sum(1 for x in results if x[2])
    print("\n" + "=" * 62)
    print(f"결과: {passed}/{len(results)} PASS")
    for x in results:
        if not x[2]:
            print(f"  FAIL [{x[0]}] {x[1]} :: {x[3]}")
    print("RPC:", npm.get("rpc"))
    print("쓰기 시도:", npm.get("writes") or "0회")
    print("스크린샷:", json.dumps(allshots, ensure_ascii=False, indent=1))
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump({"passed": passed, "total": len(results),
                   "fail": [x for x in results if not x[2]],
                   "rpc": npm.get("rpc"), "writes": npm.get("writes"),
                   "shots": allshots}, f, ensure_ascii=False, indent=1)
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
