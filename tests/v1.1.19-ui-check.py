#!/usr/bin/env python3
"""포코코드 v1.1.19 — 2탄 클리닉 크리스마스 특가 UI 원복(정가 10,900원) 검증.

확인 항목 (390×844 · 360×800 · 320×568)
 · 버전: CONFIG.version 1.1.19 · index.html/manifest 의 ?v= 전부 1.1.19 (1.1.17·1.1.18 잔재 0)
 · 특가 코드 제거: SALE_WAS·saleWasOf 없음 · .salebadge/.was/.dwas/#dSale/#dWas 없음 · styles.css 에 특가 규칙 없음
 · 홈 카드: 1탄 11,900 · 2탄 10,900 · 3탄 12,900 · 4탄 8,500원 / 회 (취소선·「특가」 배지 없음, 4탄만 「입문추천」)
 · 2탄 상세: 2탄 · 10,900원 · 남은 99장 (특가 배지·취소선 요소 자체가 없음) · 경품 모달 1회 가격 10,900원 / 회
 · 홈·상세 가격 한 줄 · 카드 높이 균일 · 넘침 0 · 11px 미만 텍스트 0 · 콘솔/페이지/HTTP 오류 0 · 쓰기 RPC 서버 전송 0

읽기 전용: ck_track 은 로컬 200 으로 가로채 서버 전송 0, ck_redeem·ck_draw·ck_queue_*·
ck_admin_* 같은 쓰기 RPC 는 호출돼도 로컬에서 막는다(서버 전송 0).

  python3 tests/v1.1.19-ui-check.py                 # 로컬(정적 서버 + 실DB 읽기 RPC)
  BASE_URL=https://code.pokokuji.kr/ SHOT_DIR=... python3 tests/v1.1.19-ui-check.py   # 라이브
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
LIVE = os.environ.get("BASE_URL")
TAG = "live" if LIVE else "local"
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(BASE, "..", "..", "downloads", f"pokocode-v1.1.19-{TAG}"))
PORT = int(os.environ.get("PORT") or 8981)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)

PASS, FAIL = [], []
WRITES, READS, FAILED_REQ = [], [], []

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

MEASURE_HOME = r"""() => {
  const cards = [...document.querySelectorAll('#seriesList .scard')].map(c => {
    const r = c.getBoundingClientRect();
    const pr = c.querySelector('.pr'), stop = c.querySelector('.stop'), lft = c.querySelector('.lft');
    const rb = c.querySelector('.recbadge'), b = c.querySelector('.pr b');
    const cs = el => el ? getComputedStyle(el) : null;
    const clip = el => el ? {sw: el.scrollWidth, cw: el.clientWidth, sh: el.scrollHeight, ch: el.clientHeight} : null;
    let tail = null;
    if (b && b.nextSibling && b.nextSibling.nodeType === 3) {
      const rng = document.createRange(); rng.selectNodeContents(b.nextSibling);
      const qs = [...rng.getClientRects()].filter(q => q.width > 0);
      tail = {lines: qs.length};
    }
    return {
      sid: c.dataset.sid, vol: c.querySelector('.vol').textContent, h: +r.height.toFixed(1),
      prText: pr.innerText.replace(/\s+/g, ' ').trim(), pr: clip(pr), stop: clip(stop), lft: clip(lft),
      prb: b ? {text: b.textContent, fs: cs(b).fontSize} : null,
      saleCount: c.querySelectorAll('.salebadge, .was, s, .dwas').length,
      saleText: c.innerText.includes('특가'),
      rec: rb ? {text: rb.textContent, fs: cs(rb).fontSize, h: +rb.getBoundingClientRect().height.toFixed(1)} : null,
      tail
    };
  });
  const doc = document.documentElement;
  const small = [];
  document.querySelectorAll('#scHome *').forEach(el => {
    if (el.closest('#fairModal,#legalModal,#adminScreen')) return;
    const txt = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).length;
    if (!txt) return;
    const rc = el.getBoundingClientRect();
    if (!rc.width || !rc.height) return;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    if (fs < 11) small.push((el.className || el.tagName) + ' ' + fs + 'px');
  });
  return {cards, scrollW: doc.scrollWidth, clientW: doc.clientWidth, small,
          saleNodes: document.querySelectorAll('.salebadge,.was,.dwas,#dSale,#dWas').length};
}"""

MEASURE_DETAIL = r"""() => {
  const info = document.querySelector('.dinfo').getBoundingClientRect();
  const head = document.querySelector('.dhead').getBoundingClientRect();
  const stats = document.querySelector('.dstats');
  const sr = stats.getBoundingClientRect();
  const kids = [...stats.children].filter(e => !e.hidden && e.getBoundingClientRect().width > 0);
  const remSpan = kids.find(e => e.textContent.includes('남은'));
  const sep = stats.querySelector('.sep');
  const doc = document.documentElement;
  const small = [];
  document.querySelectorAll('#scDetail *').forEach(el => {
    if (el.closest('#fairModal,#legalModal,#adminScreen,#prizeModal,#codeModal')) return;
    const txt = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).length;
    if (!txt) return;
    const rc = el.getBoundingClientRect();
    if (!rc.width || !rc.height) return;
    const fs = parseFloat(getComputedStyle(el).fontSize);
    if (fs < 11) small.push((el.className || el.tagName) + ' ' + fs + 'px');
  });
  return {
    dVol: document.querySelector('#dVol').textContent, dName: document.querySelector('#dName').textContent,
    dPrice: document.querySelector('#dPrice').textContent, dLeft: document.querySelector('#dLeft').textContent,
    saleEl: !!document.querySelector('#dSale'), wasEl: !!document.querySelector('#dWas'),
    saleNodes: document.querySelectorAll('.salebadge,.was,.dwas,#dSale,#dWas').length,
    saleText: document.querySelector('#scDetail').innerText.includes('특가'),
    strikeNodes: document.querySelectorAll('#scDetail s, #scDetail [style*="line-through"]').length,
    statsH: +sr.height.toFixed(1), remH: remSpan ? +remSpan.getBoundingClientRect().height.toFixed(1) : null,
    sepVisible: !!sep && sep.getBoundingClientRect().width > 0 && getComputedStyle(sep).display !== 'none',
    statsFs: getComputedStyle(stats).fontSize, statsSW: stats.scrollWidth, statsCW: stats.clientWidth,
    infoW: +info.width.toFixed(1), dheadH: +head.height.toFixed(1),
    scrollW: doc.scrollWidth, clientW: doc.clientWidth, small
  };
}"""


def ok(name, cond, detail=""):
    (PASS if cond else FAIL).append(name + ((" — " + str(detail)) if detail and not cond else ""))
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail and not cond else ""))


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
    name = (re.search(r"/rest/v1/rpc/([a-z_]+)", rt.request.url) or [None, ""])[1]
    if name == "ck_track":
        WRITES.append(name)
        return await rt.fulfill(status=200, content_type="application/json", body="{}")
    if name in ("ck_redeem", "ck_draw", "ck_queue_join", "ck_queue_leave") or name.startswith("ck_admin_"):
        WRITES.append(name)
        return await rt.fulfill(status=200, content_type="application/json",
                                body='{"ok":false,"reason":"blocked_in_test"}')
    if name:
        READS.append(name)
    return await rt.continue_()


async def main():
    httpd = None if LIVE else serve()
    url = LIVE or f"http://127.0.0.1:{PORT}/"
    print(f"[{TAG}] {url} → {OUT}")
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
        for tag, vw, vh in (("390x844", 390, 844), ("360x800", 360, 800), ("320x568", 320, 568)):
            ctx = await b.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True, timezone_id="Asia/Seoul",
                                      locale="ko-KR", user_agent=UA)
            page = await ctx.new_page()
            errs, http_errs = [], []

            def on_resp(r):
                if r.status >= 400:
                    http_errs.append(f"{r.status} {r.url}")
                    FAILED_REQ.append(f"{r.status} {r.url}")
            page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("response", on_resp)
            await ctx.route("**/rest/v1/rpc/*", rpc_route)

            # ---------- 홈 ----------
            await page.goto(url, wait_until="networkidle", timeout=60000)
            await page.wait_for_selector("#seriesList .scard", timeout=20000)
            await page.wait_for_timeout(900)

            v = await page.evaluate("() => CONFIG.version")
            ok(f"[{tag}] CONFIG.version 1.1.19", v == "1.1.19", v)
            assets = await page.evaluate("""() => Array.from(document.querySelectorAll('link[href],script[src]'))
                .map(e => e.getAttribute('href') || e.getAttribute('src'))
                .filter(s => s && s.includes('?v=') && !s.startsWith('assets/'))""")
            ok(f"[{tag}] 자산 ?v= 전부 1.1.19 · 1.1.17/18 잔재 0",
               len(assets) >= 8 and all("?v=1.1.19" in a for a in assets)
               and not any(("1.1.17" in a) or ("1.1.18" in a) for a in assets), assets[:4])
            man = await page.evaluate("async () => (await fetch('manifest.webmanifest', {cache:'no-store'})).text()")
            ok(f"[{tag}] manifest 아이콘 ?v= 전부 1.1.19",
               man.count("?v=1.1.19") == 5 and "1.1.17" not in man and "1.1.18" not in man,
               man.count("?v=1.1.19"))
            css = await page.evaluate("async () => (await fetch('styles.css?v=1.1.19', {cache:'no-store'})).text()")
            ok(f"[{tag}] styles.css 에 특가 규칙(.salebadge·.dwas·.pr .was) 0",
               (".salebadge" not in css) and (".dwas" not in css) and (".pr .was" not in css),
               (".salebadge" in css, ".dwas" in css, ".pr .was" in css))
            gone = await page.evaluate("""() => ({
                sale: typeof SALE_WAS, fn: typeof saleWasOf,
                ids: document.querySelectorAll('#dSale,#dWas').length })""")
            ok(f"[{tag}] SALE_WAS·saleWasOf·#dSale/#dWas 없음",
               gone == {"sale": "undefined", "fn": "undefined", "ids": 0}, gone)

            await page.evaluate("""() => { const el = document.querySelector('#seriesSection') || document.querySelector('#seriesList');
                window.scrollTo(0, Math.round(el.getBoundingClientRect().top + scrollY - 70)); }""")
            await page.wait_for_timeout(350)
            m = await page.evaluate(MEASURE_HOME)
            cards = {c["sid"]: c for c in m["cards"]}
            order = [c["sid"] for c in m["cards"]]
            ok(f"[{tag}] 홈 카드 순서 원순서 (1→2→3→4탄)", order == ["kyoto", "clinic", "enima", "usagi"], order)
            ok(f"[{tag}] 홈 카드 탄 표기 1·2·3·4",
               [c["vol"] for c in m["cards"]] == ["1탄", "2탄", "3탄", "4탄"], [c["vol"] for c in m["cards"]])
            ok(f"[{tag}] 1탄 11,900원 / 회", cards["kyoto"]["prText"] == "11,900원 / 회", cards["kyoto"]["prText"])
            ok(f"[{tag}] 2탄 정가 복귀 10,900원 / 회 (취소선 없음)",
               cards["clinic"]["prText"] == "10,900원 / 회" and cards["clinic"]["prb"]["text"] == "10,900원"
               and cards["clinic"]["saleCount"] == 0, (cards["clinic"]["prText"], cards["clinic"]["saleCount"]))
            ok(f"[{tag}] 3탄 12,900원 / 회 · 4탄 8,500원 / 회",
               cards["enima"]["prText"] == "12,900원 / 회" and cards["usagi"]["prText"] == "8,500원 / 회",
               (cards["enima"]["prText"], cards["usagi"]["prText"]))
            ok(f"[{tag}] 홈 카드에 특가 배지·취소선 0 (전 카드)",
               all(c["saleCount"] == 0 and not c["saleText"] for c in m["cards"]) and m["saleNodes"] == 0,
               [(c["sid"], c["saleCount"], c["saleText"]) for c in m["cards"]])
            ok(f"[{tag}] 4탄에만 「입문추천」 배지 (11px · 18px)",
               cards["usagi"]["rec"] and cards["usagi"]["rec"]["text"] == "입문추천"
               and cards["usagi"]["rec"]["fs"] == "11px" and cards["usagi"]["rec"]["h"] == 18
               and all(cards[s]["rec"] is None for s in ("kyoto", "clinic", "enima")),
               cards["usagi"]["rec"])
            ok(f"[{tag}] 홈 가격 한 줄 ('회' 줄바꿈 0)",
               all(c["tail"] and c["tail"]["lines"] == 1 and c["pr"]["ch"] <= 22 for c in m["cards"]),
               [(c["sid"], c["tail"], c["pr"]["ch"]) for c in m["cards"]])
            ok(f"[{tag}] 카드 4장 높이 균일", max(c["h"] for c in m["cards"]) - min(c["h"] for c in m["cards"]) <= 0.6,
               [c["h"] for c in m["cards"]])
            ok(f"[{tag}] 가격·배지 줄 넘침 0",
               all(c["pr"]["sw"] <= c["pr"]["cw"] + 1 and c["stop"]["sw"] <= c["stop"]["cw"] + 1
                   and c["lft"]["sw"] <= c["lft"]["cw"] + 1 for c in m["cards"]),
               [(c["sid"], c["pr"], c["stop"], c["lft"]) for c in m["cards"]])
            ok(f"[{tag}] 홈 가로 넘침 0", m["scrollW"] <= m["clientW"] + 1, (m["scrollW"], m["clientW"]))
            ok(f"[{tag}] 홈 11px 미만 텍스트 0", not m["small"], m["small"][:5])
            await page.screenshot(path=os.path.join(OUT, f"{TAG}-{tag}-home-cards.png"))

            # ---------- 2탄 상세 ----------
            detail_url = (url.rstrip("/") + "/?series=clinic") if LIVE else f"http://127.0.0.1:{PORT}/?series=clinic"
            await page.goto(detail_url, wait_until="networkidle", timeout=60000)
            await page.wait_for_selector(".pline", timeout=20000)
            await page.wait_for_timeout(1000)
            d = await page.evaluate(MEASURE_DETAIL)
            ok(f"[{tag}] 2탄 상세 헤더: 2탄 · 10,900원 · 남은 99장",
               d["dVol"] == "2탄" and d["dPrice"] == "10,900" and d["dLeft"] == "99" and "클리닉" in d["dName"],
               (d["dVol"], d["dPrice"], d["dLeft"], d["dName"]))
            ok(f"[{tag}] 2탄 상세 특가 배지·취소선 요소 없음 (#dSale/#dWas 없음)",
               (not d["saleEl"]) and (not d["wasEl"]) and d["saleNodes"] == 0 and d["strikeNodes"] == 0
               and not d["saleText"],
               (d["saleEl"], d["wasEl"], d["saleNodes"], d["strikeNodes"], d["saleText"]))
            ok(f"[{tag}] 2탄 상세 헤더 한 줄 ('| 남은 99장' 줄바꿈 0)",
               d["statsH"] <= 24 and d["remH"] <= 24 and d["sepVisible"] and d["statsFs"] == "14.5px",
               (d["statsH"], d["remH"], d["statsFs"], d["sepVisible"]))
            ok(f"[{tag}] 2탄 상세 헤더 넘침 0",
               d["statsSW"] <= d["statsCW"] + 1 and d["scrollW"] <= d["clientW"] + 1 and d["dheadH"] <= 150,
               (d["statsSW"], d["statsCW"], d["scrollW"], d["clientW"], d["dheadH"]))
            ok(f"[{tag}] 2탄 상세 11px 미만 텍스트 0", not d["small"], d["small"][:5])
            await page.screenshot(path=os.path.join(OUT, f"{TAG}-{tag}-detail-clinic.png"))

            # ---------- 경품 모달 ----------
            await page.locator(".pline").first.click()
            await page.wait_for_timeout(700)
            pz = await page.evaluate("""() => ({
                open: !document.querySelector('#prizeModal').hidden,
                price: document.querySelector('#pzPrice').textContent,
                brand: document.querySelector('#pzBrand').textContent,
                name: document.querySelector('#pzName').textContent })""")
            ok(f"[{tag}] 2탄 경품 모달 1회 가격 = 10,900원 / 회",
               pz["open"] and pz["price"] == "10,900원 / 회" and "클리닉" in pz["brand"], pz)
            await page.screenshot(path=os.path.join(OUT, f"{TAG}-{tag}-prize-clinic.png"))
            await page.click("#pzClose")
            await page.wait_for_timeout(300)

            # ---------- 다른 탄 상세 ----------
            for sid, vol, price in (("kyoto", "1탄", "11,900"), ("enima", "3탄", "12,900"), ("usagi", "4탄", "8,500")):
                du = (url.rstrip("/") + f"/?series={sid}") if LIVE else f"http://127.0.0.1:{PORT}/?series={sid}"
                await page.goto(du, wait_until="networkidle", timeout=60000)
                await page.wait_for_selector(".pline", timeout=20000)
                await page.wait_for_timeout(700)
                dd = await page.evaluate(MEASURE_DETAIL)
                ok(f"[{tag}] {vol} 상세: 특가 요소 없음 · {price}원",
                   dd["dVol"] == vol and dd["dPrice"] == price and dd["saleNodes"] == 0 and not dd["saleText"],
                   (dd["dVol"], dd["dPrice"], dd["saleNodes"], dd["saleText"]))

            ok(f"[{tag}] 콘솔·페이지 오류 0", not errs, errs[:3])
            ok(f"[{tag}] HTTP 4xx/5xx 0", not http_errs, http_errs[:3])
            await ctx.close()
        await b.close()
    if httpd:
        httpd.shutdown()

    ok(f"[{TAG}] 쓰기 RPC 서버 전송 0 (가로챈 호출: {sorted(set(WRITES)) or '없음'})",
       all(w in ("ck_track", "ck_redeem", "ck_draw", "ck_queue_join", "ck_queue_leave") or w.startswith("ck_admin_")
           for w in WRITES) and not FAILED_REQ)
    print(f"\n결과: PASS {len(PASS)} / FAIL {len(FAIL)}  · 읽기 RPC: {sorted(set(READS))}  · 가로챈 쓰기 RPC: {sorted(set(WRITES)) or '없음'}")
    if FAIL:
        for f in FAIL:
            print("  FAIL:", f)
    sys.exit(0 if not FAIL else 1)


asyncio.run(main())
