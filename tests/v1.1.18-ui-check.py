#!/usr/bin/env python3
"""포코코드 v1.1.18 — 2탄 클리닉 크리스마스 특가 UI 3종 보완(모바일 검수 피드백) 검증.

확인 항목 (390×844 · 360×800 · 320×568)
 · 버전: CONFIG.version 1.1.18 · index.html/manifest 의 ?v= 전부 1.1.18 (1.1.17 잔재 0)
 · ① 특가 종료 가드: saleWasOf 는 price_krw < SALE_WAS 일 때만 정가를 돌려준다
   — ck_series_list 를 가로채 clinic price_krw=10900(원복) 이면 취소선·「특가」 배지가 모두 사라지고
     `10,900원 / 회` 만 남는다 (홈·상세). price_krw=9000 이면 그대로 취소선·배지가 보인다.
 · ② 좁은 화면 줄바꿈 방지: 홈 카드 「…원 / 회」 · 상세 「…원 / 회 | 남은 99장」이
   390·360·320 모두 한 줄 (회·남은 99장이 다음 줄로 꺾이지 않음 · 넘침 0)
 · ③ 취소선 대비·간격: 취소선 10,900원 색상 rgb(111, 122, 140) (#6f7a8c) · 홈 취소선↔현재가 간격 6px
 · 홈 카드 4장 원순서·높이 균일 · 2탄만 특가 배지·취소선 · 경품 모달 `1회 가격` = 9,900원 / 회
 · 11px 미만 텍스트 0 · 콘솔/페이지/HTTP 오류 0 · 쓰기 RPC 서버 전송 0

읽기 전용: ck_track 은 로컬 200 으로 가로채 서버 전송 0, ck_redeem·ck_draw·ck_queue_*·
ck_admin_* 같은 쓰기 RPC 는 호출돼도 로컬에서 막는다(서버 전송 0).

  python3 tests/v1.1.18-ui-check.py                 # 로컬(정적 서버 + 실DB 읽기 RPC)
  BASE_URL=https://code.pokokuji.kr/ SHOT_DIR=... python3 tests/v1.1.18-ui-check.py   # 라이브
"""
import asyncio, os, re, sys, threading, http.server, socketserver, urllib.request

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
    os.path.join(BASE, "..", "..", "downloads", f"pokocode-v1.1.18-{TAG}"))
PORT = int(os.environ.get("PORT") or 8980)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)

PASS, FAIL = [], []
WRITES, READS, FAILED_REQ = [], [], []
SMALL_EXCLUDE = ("#fairModal", "#legalModal", "#adminScreen")
DESKTOP_GT = 390

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

MEASURE_HOME = r"""() => {
  const cards = [...document.querySelectorAll('#seriesList .scard')].map(c => {
    const r = c.getBoundingClientRect();
    const pr = c.querySelector('.pr'), stop = c.querySelector('.stop'), lft = c.querySelector('.lft');
    const sb = c.querySelector('.salebadge'), was = c.querySelector('.pr .was'), rb = c.querySelector('.recbadge');
    const b = c.querySelector('.pr b');
    const cs = el => el ? getComputedStyle(el) : null;
    const clip = el => el ? {sw: el.scrollWidth, cw: el.clientWidth, sh: el.scrollHeight, ch: el.clientHeight} : null;
    const rect = el => el ? (() => { const q = el.getBoundingClientRect(); return {l:+q.left.toFixed(1), r:+q.right.toFixed(1), w:+q.width.toFixed(1), h:+q.height.toFixed(1), top:+q.top.toFixed(1)}; })() : null;
    /* 「 / 회」 텍스트 노드가 실제로 몇 줄로 그려졌는지 */
    let tail = null;
    if (b && b.nextSibling && b.nextSibling.nodeType === 3) {
      const rng = document.createRange(); rng.selectNodeContents(b.nextSibling);
      const qs = [...rng.getClientRects()].filter(q => q.width > 0);
      tail = {lines: qs.length, right: qs.length ? +Math.max(...qs.map(q => q.right)).toFixed(1) : null};
    }
    return {
      sid: c.dataset.sid, vol: c.querySelector('.vol').textContent, h: +r.height.toFixed(1), w: +r.width.toFixed(1),
      prText: pr.innerText.replace(/\s+/g, ' ').trim(), pr: clip(pr), stop: clip(stop), lft: clip(lft),
      lftKids: lft.children.length, prb: b ? {text: b.textContent, fs: cs(b).fontSize, color: cs(b).color, rect: rect(b)} : null,
      badge: sb ? {text: sb.textContent, fs: cs(sb).fontSize, h: +sb.getBoundingClientRect().height.toFixed(1), rect: rect(sb),
                   bg: cs(sb).backgroundImage, sw: sb.scrollWidth, cw: sb.clientWidth} : null,
      rec: rb ? {text: rb.textContent, fs: cs(rb).fontSize, h: +rb.getBoundingClientRect().height.toFixed(1)} : null,
      was: was ? {text: was.textContent, fs: cs(was).fontSize, deco: cs(was).textDecorationLine,
                  color: cs(was).color, mr: cs(was).marginRight, rect: rect(was)} : null,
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
  return {cards, scrollW: doc.scrollWidth, clientW: doc.clientWidth, small};
}"""

MEASURE_DETAIL = r"""() => {
  const info = document.querySelector('.dinfo').getBoundingClientRect();
  const head = document.querySelector('.dhead').getBoundingClientRect();
  const stats = document.querySelector('.dstats');
  const sr = stats.getBoundingClientRect();
  const sale = document.querySelector('#dSale'), was = document.querySelector('#dWas');
  const cs = el => el ? getComputedStyle(el) : null;
  const vis = el => !!el && !el.hidden && el.getBoundingClientRect().width > 0;
  const rect = el => (() => { const q = el.getBoundingClientRect(); return {l:+q.left.toFixed(1), r:+q.right.toFixed(1), w:+q.width.toFixed(1), h:+q.height.toFixed(1), top:+q.top.toFixed(1)}; })();
  const kids = [...stats.children].filter(e => !e.hidden && e.getBoundingClientRect().width > 0);
  const priceSpan = kids.find(e => e.tagName === 'SPAN' && !e.classList.contains('sep') && e.textContent.includes('/'));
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
    saleVisible: vis(sale), saleText: sale ? sale.textContent : null,
    saleFs: sale ? cs(sale).fontSize : null, saleRect: vis(sale) ? rect(sale) : null,
    wasVisible: vis(was), wasText: was ? was.textContent : null,
    wasFs: was ? cs(was).fontSize : null, wasDeco: was ? cs(was).textDecorationLine : null,
    wasColor: was ? cs(was).color : null,
    wasRect: vis(was) ? rect(was) : null,
    /* 취소선 ↔ 현재가(「9,900원 / 회」) 사이 실제 간격 */
    dwasGap: (vis(was) && priceSpan) ? +(priceSpan.getBoundingClientRect().left - was.getBoundingClientRect().right).toFixed(1) : null,
    statsH: +sr.height.toFixed(1),
    remH: remSpan ? +remSpan.getBoundingClientRect().height.toFixed(1) : null,
    sepVisible: !!sep && sep.getBoundingClientRect().width > 0 && getComputedStyle(sep).display !== 'none',
    statsFs: cs(stats).fontSize, statsSW: stats.scrollWidth, statsCW: stats.clientWidth,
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


def expected_sizes(tag):
    """뷰포트별 기대값 — 390: 기본 / 360: ≤374 미세 조정 / 320: ≤359 한 단계 더 축소."""
    if tag == "390x844":
        return dict(card_was_fs="12px", card_pr_fs="14.5px", card_b_fs="19px",
                    d_was_fs="14px", d_fs="14.5px", d_gap=8.0, d_stats_h=21)
    if tag == "360x800":
        return dict(card_was_fs="12px", card_pr_fs="14.5px", card_b_fs="19px",
                    d_was_fs="12.5px", d_fs="13px", d_gap=6.0, d_stats_h=19)
    return dict(card_was_fs="11px", card_pr_fs="13px", card_b_fs="17px",
                d_was_fs="11px", d_fs="11.5px", d_gap=6.0, d_stats_h=17)


async def main():
    httpd = None if LIVE else serve()
    url = LIVE or f"http://127.0.0.1:{PORT}/"
    print(f"[{TAG}] {url} → {OUT}")
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
        for tag, vw, vh in (("390x844", 390, 844), ("360x800", 360, 800), ("320x568", 320, 568)):
            exp = expected_sizes(tag)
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
            ok(f"[{tag}] CONFIG.version 1.1.18", v == "1.1.18", v)
            assets = await page.evaluate("""() => Array.from(document.querySelectorAll('link[href],script[src]'))
                .map(e => e.getAttribute('href') || e.getAttribute('src'))
                .filter(s => s && s.includes('?v=') && !s.startsWith('assets/'))""")
            ok(f"[{tag}] 자산 ?v= 전부 1.1.18 · 1.1.17 잔재 0",
               len(assets) >= 8 and all("?v=1.1.18" in a for a in assets) and not any("1.1.17" in a for a in assets),
               assets[:4])
            man = await page.evaluate("async () => (await fetch('manifest.webmanifest', {cache:'no-store'})).text()")
            ok(f"[{tag}] manifest 아이콘 ?v= 전부 1.1.18",
               man.count("?v=1.1.18") == 5 and "1.1.17" not in man, man.count("?v=1.1.18"))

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
            ok(f"[{tag}] 2탄 취소선 10,900원 + 9,900원 / 회",
               cards["clinic"]["was"] and cards["clinic"]["was"]["text"] == "10,900원"
               and cards["clinic"]["prText"].replace(" ", "") == "10,900원9,900원/회"
               and cards["clinic"]["prb"]["text"] == "9,900원", cards["clinic"]["prText"])
            w = cards["clinic"]["was"]
            ok(f"[{tag}] 2탄 취소선 스타일 (line-through · {exp['card_was_fs']} · #6f7a8c)",
               bool(w) and w["deco"] == "line-through" and w["fs"] == exp["card_was_fs"]
               and w["color"] == "rgb(111, 122, 140)",
               cards["clinic"]["was"])
            ok(f"[{tag}] 2탄 취소선↔현재가 간격 6px",
               bool(w) and w["mr"] == "6px"
               and abs((cards["clinic"]["prb"]["rect"]["l"] - w["rect"]["r"]) - 6.0) <= 0.6,
               (w and w["mr"], w and (cards["clinic"]["prb"]["rect"]["l"] - w["rect"]["r"])))
            ok(f"[{tag}] 홈 가격 한 줄 ('회' 줄바꿈 0) · 취소선·현재가 같은 줄",
               all(c["tail"] and c["tail"]["lines"] == 1 and c["pr"]["ch"] <= 22 for c in m["cards"])
               and abs(w["rect"]["top"] - cards["clinic"]["prb"]["rect"]["top"]) <= 6
               and cards["clinic"]["pr"]["ch"] <= 22,
               [(c["sid"], c["tail"], c["pr"]["ch"]) for c in m["cards"]])
            ok(f"[{tag}] 2탄 현재가 {exp['card_b_fs']} · 회 단위 {exp['card_pr_fs']}",
               cards["clinic"]["prb"]["fs"] == exp["card_b_fs"]
               and cards["kyoto"]["prb"]["fs"] == exp["card_b_fs"], cards["clinic"]["prb"]["fs"])
            sb = cards["clinic"]["badge"]
            ok(f"[{tag}] 2탄 빨간 '특가' 배지 (11px · 18px · 레드 그라데이션)",
               bool(sb) and sb["text"] == "특가" and sb["fs"] == "11px" and sb["h"] == 18
               and sb["sw"] <= sb["cw"] and "linear-gradient" in sb["bg"],
               cards["clinic"]["badge"])
            ok(f"[{tag}] 2탄만 특가 배지·취소선 (1·3·4탄 없음)",
               all(cards[s]["badge"] is None and cards[s]["was"] is None for s in ("kyoto", "enima", "usagi")),
               [cards[s]["badge"] for s in ("kyoto", "enima", "usagi")])
            ok(f"[{tag}] 4탄에만 「입문추천」 배지 (11px · 18px)",
               cards["usagi"]["rec"] and cards["usagi"]["rec"]["text"] == "입문추천"
               and cards["usagi"]["rec"]["fs"] == "11px" and cards["usagi"]["rec"]["h"] == 18
               and all(cards[s]["rec"] is None for s in ("kyoto", "clinic", "enima")),
               cards["usagi"]["rec"])
            ok(f"[{tag}] 3탄 12,900원 / 회 · 4탄 8,500원 / 회",
               cards["enima"]["prText"] == "12,900원 / 회" and cards["usagi"]["prText"] == "8,500원 / 회",
               (cards["enima"]["prText"], cards["usagi"]["prText"]))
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
            await page.goto(url.rstrip("/") + "/?series=clinic", wait_until="networkidle", timeout=60000) \
                if LIVE else await page.goto(f"http://127.0.0.1:{PORT}/?series=clinic", wait_until="networkidle")
            await page.wait_for_selector(".pline", timeout=20000)
            await page.wait_for_timeout(1000)
            d = await page.evaluate(MEASURE_DETAIL)
            ok(f"[{tag}] 2탄 상세 헤더: 2탄 · 9,900원 · 남은 99장",
               d["dVol"] == "2탄" and d["dPrice"] == "9,900" and d["dLeft"] == "99" and "클리닉" in d["dName"],
               (d["dVol"], d["dPrice"], d["dLeft"], d["dName"]))
            ok(f"[{tag}] 2탄 상세 「특가」 배지 표시 (11px · 18px)",
               d["saleVisible"] and d["saleText"] == "특가" and d["saleFs"] == "11px" and d["saleRect"]["h"] == 18,
               (d["saleVisible"], d["saleText"], d["saleFs"], d["saleRect"]))
            ok(f"[{tag}] 2탄 상세 취소선 10,900원 (line-through · {exp['d_was_fs']} · #6f7a8c)",
               d["wasVisible"] and d["wasText"] == "10,900원" and d["wasFs"] == exp["d_was_fs"]
               and d["wasDeco"] == "line-through" and d["wasColor"] == "rgb(111, 122, 140)",
               (d["wasVisible"], d["wasText"], d["wasFs"], d["wasDeco"], d["wasColor"]))
            ok(f"[{tag}] 2탄 상세 헤더 한 줄 ('| 남은 99장' 줄바꿈 0)",
               d["statsH"] <= 24 and d["remH"] <= 24 and d["sepVisible"]
               and d["statsFs"] == exp["d_fs"] and abs(d["statsH"] - exp["d_stats_h"]) <= 1.5,
               (d["statsH"], d["remH"], d["statsFs"], d["sepVisible"]))
            ok(f"[{tag}] 2탄 상세 취소선↔현재가 간격 {exp['d_gap']:g}px",
               d["dwasGap"] is not None and abs(d["dwasGap"] - exp["d_gap"]) <= 0.6, d["dwasGap"])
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
            ok(f"[{tag}] 2탄 경품 모달 1회 가격 = 9,900원 / 회",
               pz["open"] and pz["price"] == "9,900원 / 회" and "클리닉" in pz["brand"], pz)
            await page.screenshot(path=os.path.join(OUT, f"{TAG}-{tag}-prize-clinic.png"))
            await page.click("#pzClose")
            await page.wait_for_timeout(300)

            # ---------- 다른 탄 상세: 배지·취소선 숨김 ----------
            for sid, vol, price in (("kyoto", "1탄", "11,900"), ("usagi", "4탄", "8,500")):
                await page.goto((url.rstrip("/") + f"/?series={sid}") if LIVE else f"http://127.0.0.1:{PORT}/?series={sid}",
                                wait_until="networkidle", timeout=60000)
                await page.wait_for_selector(".pline", timeout=20000)
                await page.wait_for_timeout(700)
                dd = await page.evaluate(MEASURE_DETAIL)
                ok(f"[{tag}] {vol} 상세: 특가 배지·취소선 숨김 · {price}",
                   (not dd["saleVisible"]) and (not dd["wasVisible"]) and dd["dVol"] == vol and dd["dPrice"] == price,
                   (dd["saleVisible"], dd["wasVisible"], dd["dVol"], dd["dPrice"]))

            ok(f"[{tag}] 콘솔·페이지 오류 0", not errs, errs[:3])
            ok(f"[{tag}] HTTP 4xx/5xx 0", not http_errs, http_errs[:3])
            await ctx.close()

        # ---------- ① 특가 종료 가드 (ck_series_list 응답만 가로채 가격 시나리오) ----------
        # 실DB 읽기 RPC(ck_series_list)를 한 번 받아 두고, 응답의 clinic price_krw 만 바꿔 돌려준다.
        import json as _json
        ctx0 = await b.new_context(viewport={"width": 390, "height": 844})
        pg0 = await ctx0.new_page()
        await ctx0.route("**/rest/v1/rpc/ck_track", lambda rt: rt.fulfill(status=200, content_type="application/json", body="{}"))
        await pg0.goto(url, wait_until="domcontentloaded", timeout=60000)
        await pg0.wait_for_function("() => typeof state !== 'undefined' && state.series && state.series.length > 0", timeout=20000)
        series_json = await pg0.evaluate("() => JSON.stringify(state.series)")
        await ctx0.close()

        for scenario, price, show_sale in (("원복 10,900원", 10900, False), ("할인 9,000원", 9000, True)):
            ctx = await b.new_context(viewport={"width": 360, "height": 800}, device_scale_factor=2,
                                      is_mobile=True, has_touch=True, timezone_id="Asia/Seoul",
                                      locale="ko-KR", user_agent=UA)
            page = await ctx.new_page()
            await ctx.route("**/rest/v1/rpc/ck_track", lambda rt: rt.fulfill(status=200, content_type="application/json", body="{}"))

            data = _json.loads(series_json)
            for row in data:
                if row.get("id") == "clinic":
                    row["price_krw"] = price

            _body = _json.dumps(data)

            def make_override(body):
                async def _handler(rt):
                    await rt.fulfill(status=200, content_type="application/json",
                                     headers={"access-control-allow-origin": "*"}, body=body)
                return _handler

            await ctx.route("**/rest/v1/rpc/ck_series_list*", make_override(_body))
            await page.goto(url, wait_until="networkidle", timeout=60000)
            await page.wait_for_selector("#seriesList .scard", timeout=20000)
            await page.wait_for_timeout(800)
            await page.evaluate("""() => { const el = document.querySelector('#seriesSection') || document.querySelector('#seriesList');
                window.scrollTo(0, Math.round(el.getBoundingClientRect().top + scrollY - 70)); }""")
            await page.wait_for_timeout(300)
            m = await page.evaluate(MEASURE_HOME)
            await page.screenshot(path=os.path.join(OUT, f"{TAG}-guard-{price}-home.png"))
            clinic = next(c for c in m["cards"] if c["sid"] == "clinic")
            if show_sale:
                ok(f"[가드] clinic price_krw={price:,} → 취소선·특가 배지 유지 · 현재가 {price:,}원",
                   clinic["was"] is not None and clinic["badge"] is not None and clinic["prb"]["text"] == "9,000원",
                   clinic)
            else:
                ok(f"[가드] clinic price_krw={price:,} 원복 → 취소선·특가 배지 없음 · '10,900원 / 회'",
                   clinic["was"] is None and clinic["badge"] is None and clinic["prText"] == "10,900원 / 회",
                   (clinic["was"], clinic["badge"], clinic["prText"]))
            await page.goto(url.rstrip("/") + "/?series=clinic", wait_until="networkidle", timeout=60000)
            await page.wait_for_selector(".pline", timeout=20000)
            await page.wait_for_timeout(700)
            d = await page.evaluate(MEASURE_DETAIL)
            await page.screenshot(path=os.path.join(OUT, f"{TAG}-guard-{price}-detail.png"))
            if show_sale:
                ok(f"[가드] 상세 clinic price_krw={price:,} → 취소선·특가 배지 유지 · {price:,}원",
                   d["wasVisible"] and d["saleVisible"] and d["dPrice"] == "9,000", (d["wasVisible"], d["saleVisible"], d["dPrice"]))
            else:
                ok(f"[가드] 상세 clinic price_krw={price:,} 원복 → 취소선·특가 배지 숨김 · 10,900원",
                   (not d["wasVisible"]) and (not d["saleVisible"]) and d["dPrice"] == "10,900",
                   (d["wasVisible"], d["saleVisible"], d["dPrice"]))
            await ctx.close()

        # ---------- saleWasOf 단위 확인 ----------
        ctx = await b.new_context(viewport={"width": 390, "height": 844})
        page = await ctx.new_page()
        await ctx.route("**/rest/v1/rpc/ck_track", lambda rt: rt.fulfill(status=200, content_type="application/json", body="{}"))
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        vals = await page.evaluate("""() => ({
            sale: saleWasOf({id:'clinic', price_krw:9900}),
            same: saleWasOf({id:'clinic', price_krw:10900}),
            higher: saleWasOf({id:'clinic', price_krw:12000}),
            other: saleWasOf({id:'kyoto', price_krw:5000}),
            zero: saleWasOf({id:'clinic', price_krw:0}),
            none: saleWasOf(null),
            nop: saleWasOf({id:'clinic'}) })""")
        ok("[가드] saleWasOf: 9,900 → 10900 · 10,900/12,000/0/타시리즈/null → 0",
           vals == {"sale": 10900, "same": 0, "higher": 0, "other": 0, "zero": 0, "none": 0, "nop": 0}, vals)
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
