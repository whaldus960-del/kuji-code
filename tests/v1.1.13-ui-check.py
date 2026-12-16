#!/usr/bin/env python3
"""포코코드 v1.1.13 — 홈 '시리즈 선택' 카드 가격 오름차순 정렬(4탄 8,500 → 2탄 10,900 → 1탄 11,900 → 3탄 12,900) +
v1.1.12 화면 회귀(조작불가·정품검수 2칸 버튼 · SHA-256 배정표 잠금 배지 · 실시간 당첨 피드 ·
PRIZE INFO 배지(#pzIdx) 잘림 · 옛 localStorage 기록 자동 정리) 검증 (로컬 정적 서버).

 · 실DB 쓰기 0회: ck_track(pageview)은 네트워크 단계에서 가짜 응답으로 막고,
   ck_redeem / ck_draw / ck_queue_join / ck_queue_leave 이 호출되면 실패로 기록한다.
 · 읽기 RPC(ck_series_list·ck_public_lineup·ck_ticket_map·ck_recent_draws·ck_allocation·
   ck_alloc_list·ck_codes_exist)는 **실서버 그대로** 통과시켜 실제 값으로 검증한다.

  python3 tests/v1.1.13-ui-check.py
  SHOT_DIR=... PORT=8972 python3 tests/v1.1.13-ui-check.py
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

from playwright.async_api import async_playwright

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.1.13-order"))
PORT = int(os.environ.get("PORT") or 8972)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)

SEAL_SUB = "정품 미개봉만 취급합니다. 가품 판정 시 상품가 200% 보상!"
SEAL_ONE = "공식 매장·공식몰에서 구매한 정품만 취급하며, 내용물을 뜯지 않고 겉포장 상태만 확인한 뒤 그대로 발송합니다."

PASS, FAIL = [], []


def ok(name, cond, detail=""):
    (PASS if cond else FAIL).append(name + ((" — " + str(detail)) if detail and not cond else ""))
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def serve():
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), functools.partial(Handler, directory=ROOT))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


async def dismiss_notice(page):
    """첫 진입 필독 안내가 떠 있으면 닫는다(클릭을 가로막음)."""
    try:
        if await page.evaluate("!!(document.querySelector('#noticeModal') && !document.querySelector('#noticeModal').hidden)"):
            await page.click("#noticeOk")
            await page.wait_for_timeout(350)
    except Exception:
        pass


async def main():
    httpd = serve()
    url = f"http://127.0.0.1:{PORT}/"
    console_errors, http_errors, write_calls, read_calls = [], [], [], []

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                                  is_mobile=True, has_touch=True, timezone_id="Asia/Seoul",
                                  locale="ko-KR",
                                  user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"))
        page = await ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append(str(e)))
        page.on("response", lambda r: http_errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)

        async def route(rt):
            u = rt.request.url
            m = re.search(r"/rest/v1/rpc/([a-z_]+)", u)
            name = m.group(1) if m else ""
            if name in ("ck_track",):
                write_calls.append(name)
                return await rt.fulfill(status=200, content_type="application/json", body="{}")
            if name in ("ck_redeem", "ck_draw", "ck_queue_join", "ck_queue_leave"):
                write_calls.append(name)
                return await rt.fulfill(status=200, content_type="application/json", body='{"ok":false,"reason":"blocked_in_test"}')
            if name:
                read_calls.append(name)
            return await rt.continue_()

        await ctx.route("**/rest/v1/rpc/*", route)

        # ---------- A. 첫 진입(데스크톱과 같은 홈) ----------
        await page.goto(url + "?utm_source=v112local", wait_until="networkidle")
        await page.wait_for_selector(".scard", timeout=15000)
        await page.wait_for_timeout(600)
        await dismiss_notice(page)

        ver = await page.evaluate("CONFIG.version")
        ok("A1 CONFIG.version 1.1.13", ver == "1.1.13", ver)
        foot = await page.inner_text("#scHome .foot .foot-dim")
        ok("A2 푸터 v1.1.13", "v1.1.13" in foot, foot)
        srcs = await page.evaluate("""Array.from(document.querySelectorAll('link[href],script[src]'))
            .map(e=>e.getAttribute('href')||e.getAttribute('src')).filter(v=>v&&v.includes('?v='))""")
        ok("A3 자산 ?v=1.1.13 (옛 1.1.12 없음)",
           len(srcs) > 0 and all("?v=1.1.13" in s for s in srcs) and not any("1.1.12" in s for s in srcs), srcs[:4])

        # ---------- A-2. 홈 '시리즈 선택' 카드 = 가격 오름차순 (v1.1.13) ----------
        ORDER_EXPECT = [("usagi", "4탄", "우사기천국", "8,500원", "199 / 199"),
                        ("clinic", "2탄", "치이카와 클리닉", "10,900원", "99 / 99"),
                        ("kyoto", "1탄", "모구모구 교토", "11,900원", "99 / 99"),
                        ("enima", "3탄", "에니마이", "12,900원", "120 / 120")]
        cards = await page.evaluate("""(() => Array.from(document.querySelectorAll('#seriesList .scard')).map(c => {
            const r = c.getBoundingClientRect();
            return { sid: c.dataset.sid, vol: c.querySelector('.vol').textContent.trim(),
              nm: c.querySelector('.nm').innerText.replace(/\\n/g, ' ').trim(), price: c.querySelector('.pr').innerText.trim(),
              left: c.querySelector('.ga-v').innerText.trim(), w: +r.width.toFixed(1), h: +r.height.toFixed(1),
              img: (c.querySelector('.cv img') || {}).getAttribute ? c.querySelector('.cv img').getAttribute('src') : '',
              clip: Array.from(c.querySelectorAll('.vol, .ln1, .ln2, .pr, .ga-v')).filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.className || e.tagName),
              ovf: document.documentElement.scrollWidth - window.innerWidth };
        }))()""")
        ok("A4 카드 4장", len(cards) == 4, len(cards))
        ok("A5 카드 순서 = 4탄→2탄→1탄→3탄", [c["sid"] for c in cards] == [e[0] for e in ORDER_EXPECT], [c["sid"] for c in cards])
        ok("A6 카드 탄 표기 = 4탄·2탄·1탄·3탄", [c["vol"] for c in cards] == [e[1] for e in ORDER_EXPECT], [c["vol"] for c in cards])
        ok("A7 카드별 이름·가격·잔여 = 우사기천국 8,500 / 클리닉 10,900 / 교토 11,900 / 에니마이 12,900",
           all(e[2] in c["nm"] and c["price"].replace(" ", "") == e[3] + "/회" and c["left"] == e[4] for c, e in zip(cards, ORDER_EXPECT)), cards)
        nums = [int(re.sub(r"[^0-9]", "", c["price"])) for c in cards]
        ok("A8 카드 가격 숫자 오름차순", nums == sorted(nums), nums)
        ok("A9 카드 텍스트 잘림·넘침 0", all(not c["clip"] for c in cards) and all(c["ovf"] <= 0 for c in cards), [c["clip"] for c in cards])
        ok("A10 카드 4장 높이 같음 · 표지 이미지 연결", max(c["h"] for c in cards) - min(c["h"] for c in cards) <= 1 and all(c["img"] for c in cards), [c["h"] for c in cards])
        st = await page.evaluate("state.series.map(s => [s.vol, s.id, s.vol + '|' + (STORE_URLS[s.vol] || '')])")
        EXP_STORE = {
            "usagi": "4|https://smartstore.naver.com/mongsine/products/13950363070",
            "clinic": "2|https://smartstore.naver.com/mongsine/products/13951581168",
            "kyoto": "1|https://smartstore.naver.com/mongsine/products/13949496477",
            "enima": "3|https://smartstore.naver.com/mongsine/products/13951565605",
        }
        ok("A12 vol·STORE_URLS 매핑 그대로 (카드 순서와 무관)", all(EXP_STORE[r[1]] == r[2] for r in st), st)
        urls = await page.evaluate("state.series.map(s => seriesStoreUrl(seriesOf(s.id)))")
        ok("A13 각 카드의 스마트스토어 URL = 그 탄 상품", urls == ["https://smartstore.naver.com/mongsine/products/13950363070",
           "https://smartstore.naver.com/mongsine/products/13951581168",
           "https://smartstore.naver.com/mongsine/products/13949496477",
           "https://smartstore.naver.com/mongsine/products/13951565605"], urls)
        sid0 = await page.evaluate("state.sid")
        ok("A11 기본 선택 시리즈 = usagi(4탄)", sid0 == "usagi", sid0)
        await page.screenshot(path=os.path.join(OUT, "series-order-390x844.png"))
        await page.evaluate("document.querySelector('#seriesList').scrollIntoView({block:'center'})")
        await page.wait_for_timeout(350)
        await page.screenshot(path=os.path.join(OUT, "series-order-cards-closeup-390x844.png"))
        await page.evaluate("window.scrollTo(0, 0)")
        await page.wait_for_timeout(250)

        # ---------- B. 상단 2칸 버튼 ----------
        hb = await page.evaluate("""(() => {
          const sealp = document.querySelector('.sealp');
          const brand = document.querySelector('#scHome .brand');
          const a = document.querySelector('#btnFairHome'), b = document.querySelector('#btnSeal');
          const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(), rs = sealp.getBoundingClientRect();
          const rbr = brand.getBoundingClientRect();
          return { aText: a.textContent.trim(), bText: b.textContent.trim(),
            aH: ra.height, bH: rb.height, pillH: rs.height,
            right: Math.round(window.innerWidth - rs.right), gap: Math.round(rs.left - rbr.right),
            oneLine: Math.abs(ra.top - rb.top) < 2 && ra.top === ra.top,
            wrap: a.scrollWidth > a.clientWidth + 1 || b.scrollWidth > b.clientWidth + 1,
            ovf: document.documentElement.scrollWidth - window.innerWidth,
            fontSize: getComputedStyle(a).fontSize, disp: getComputedStyle(sealp).display };
        })()""")
        ok("B1 좌측 버튼 라벨 '조작불가'", hb["aText"] == "조작불가", hb["aText"])
        ok("B2 우측 버튼 라벨 '정품검수'", hb["bText"] == "정품검수", hb["bText"])
        ok("B3 한 줄·겹침 없음 (로고와 여백 >= 8px)", hb["oneLine"] and hb["gap"] >= 8, hb)
        ok("B4 두 칸 높이 같고 pill 40px · 줄바꿈 없음", abs(hb["aH"] - hb["bH"]) < 1 and abs(hb["pillH"] - 40) < 1.5 and not hb["wrap"], hb)
        ok("B5 가로 넘침 0", hb["ovf"] <= 0, hb["ovf"])
        await page.screenshot(path=os.path.join(OUT, "01-home-header-390x844.png"))

        # ---------- C. 조작불가 → 해시 모달(홈 · 전 탄 요약) ----------
        await page.click("#btnFairHome")
        await page.wait_for_selector("#fairModal:not([hidden])")
        await page.wait_for_timeout(500)
        home_m = await page.evaluate("""(() => {
          const rows = Array.from(document.querySelectorAll('#fxList li')).map(li => li.innerText.replace(/\\n/g,' | '));
          return { title: document.querySelector('#fairTitle2').textContent.trim(),
            sub: document.querySelector('.fair-sub').textContent.trim(),
            oneHidden: document.querySelector('#fxOne').hidden,
            listShown: !document.querySelector('#fxListBox').hidden,
            n: document.querySelector('#fxListN').textContent.trim(),
            rows, steps: document.querySelectorAll('.hx-list li').length,
            note: document.querySelector('.hx-note b').textContent.trim(),
            inView: (() => { const r = document.querySelector('#fairModal .sheet').getBoundingClientRect();
              return r.top >= -1 && r.bottom <= window.innerHeight + 1 && r.width <= window.innerWidth + 1; })() };
        })()""")
        ok("C1 모달 제목 '조작 불가 · 해시 검증'", home_m["title"] == "조작 불가 · 해시 검증", home_m["title"])
        ok("C2 홈 모드 = 전 탄 목록(단일 해시 숨김)", home_m["listShown"] and home_m["oneHidden"], home_m)
        ok("C3 오픈 4개 탄 고정 해시 요약", len(home_m["rows"]) == 4 and all("잠김" in r for r in home_m["rows"]), home_m["rows"])
        ok("C4 검증 원리 3단계", home_m["steps"] == 3, home_m["steps"])
        ok("C5 시트가 화면 안", home_m["inView"], home_m["inView"])
        await page.screenshot(path=os.path.join(OUT, "02-home-hash-modal-390x844.png"))
        await page.click("#fairClose")
        await page.wait_for_timeout(250)

        # ---------- D. 정품검수 → 검수·공정성 안내 ----------
        await page.click("#btnSeal")
        await page.wait_for_selector("#sealModal:not([hidden])")
        await page.wait_for_timeout(300)
        seal = await page.evaluate("""(() => {
          const lis = Array.from(document.querySelectorAll('#sealModal .seal-list li'));
          return { title: document.querySelector('#sealTitle').textContent.trim(),
            sub: document.querySelector('#sealModal .seal-sub').textContent.trim(),
            one: lis[0].querySelector('span').textContent.trim(),
            oneB: lis[0].querySelector('b').textContent.trim(),
            three: lis[2].querySelector('span').textContent.trim(),
            oldSub: document.body.innerHTML.includes('티켓이 열리는 순간까지') };
        })()""")
        ok("D1 부제 = 확정 문구", seal["sub"] == SEAL_SUB, seal["sub"])
        ok("D2 옛 부제 사라짐", not seal["oldSub"], seal["oldSub"])
        ok("D3 1번 항목 본문 = 확정 문구", seal["one"] == SEAL_ONE, seal["one"])
        ok("D4 서버 배정 방식 = SHA-256 잠금 배정표", "SHA-256" in seal["three"] and "잠근 배정표" in seal["three"], seal["three"])
        await page.screenshot(path=os.path.join(OUT, "03-seal-modal-390x844.png"))
        await page.click("#sealClose")
        await page.wait_for_timeout(250)

        # ---------- E. 상세 진입 · 배정표 배지 + 피드 ----------
        await page.click(".scard")
        await page.wait_for_selector("#scDetail:not([hidden])")
        await page.wait_for_selector("#fairBadge:not([hidden])", timeout=10000)
        await page.wait_for_timeout(700)
        first = await page.evaluate("({sid: state.sid, dVol: document.querySelector('#dVol').textContent.trim(), stage: document.querySelector('#stageSeries').textContent.trim(), dName: document.querySelector('#dName').textContent.trim()})")
        ok("E0 첫 카드 = 4탄 우사기천국 상세 진입", first["sid"] == "usagi" and first["dVol"] == "4탄" and first["stage"] == "4탄" and "우사기천국" in first["dName"], first)
        det = await page.evaluate("""(() => {
          const b = document.querySelector('#fairBadge');
          return { hash: document.querySelector('#fairHashShort').textContent.trim(),
            total: document.querySelector('#fairTotal') ? document.querySelector('#fairTotal').textContent.trim() : '',
            note: b.querySelector('.fair-note').innerText.replace(/\\n/g,' '),
            chip: document.querySelector('#fairLockChip').textContent.trim(),
            feedTitle: document.querySelector('#feedTitle').textContent.trim(),
            feedEmpty: document.querySelector('#feedEmpty').hidden ? '' : document.querySelector('#feedEmpty b').textContent.trim(),
            feedRows: document.querySelectorAll('#feedList li').length,
            feedSub: document.querySelector('#feedSub').innerText.trim(),
            feedNote: document.querySelector('#feedNote').hidden ? '' : document.querySelector('#feedNote').innerText.trim(),
            previewChip: !!document.querySelector('.fd-tag'),
            fdListShown: !document.querySelector('#feedList').hidden };
        })()""")
        ok("E1 배지 해시 = 실DB ck_allocs 앞8…뒤4", re.match(r"^[0-9a-f]{8}…[0-9a-f]{4}$", det["hash"]) is not None, det["hash"])
        ok("E2 배지 장수 199", "199장" in det["note"], det["total"] or det["note"])
        ok("E3 배지 문구 = 판 시작 전 암호화 완료·조작 불가", "판 시작 전 199장 배정표 암호화 완료" in det["note"] and "운영자 조작 불가" in det["note"], det["note"])
        ualloc = await page.evaluate("rpc('ck_allocation', {p_series: 'usagi'})")
        exp_uh = ualloc["hash"][:8] + "…" + ualloc["hash"][-4:]
        ok("E3b 배지 해시 = 실DB ck_allocation(usagi) 앞8…뒤4", det["hash"] == exp_uh, (det["hash"], exp_uh))
        ok("E4 잠김 칩", det["chip"] == "잠김", det["chip"])
        ok("E5 피드 제목 '방금 누가 뽑았을까?'", det["feedTitle"] == "방금 누가 뽑았을까?", det["feedTitle"])
        ok("E6 0건 = '첫 번째 당첨자를 기다리고 있어요'", det["feedEmpty"] == "첫 번째 당첨자를 기다리고 있어요" and not det["fdListShown"], det)
        ok("E7 '미리보기 예시' 칩 제거", not det["previewChip"], det["previewChip"])
        ok("E8 옛 '이름은 가려서' 안내 제거", "이름은 개인정보 보호를 위해" not in (await page.content()), det.get("feedNote"))
        await page.screenshot(path=os.path.join(OUT, "04-detail-fair-badge-390x844.png"))
        await page.evaluate("document.querySelector('#fairBadge').scrollIntoView({block:'center'})")
        await page.wait_for_timeout(400)
        await page.screenshot(path=os.path.join(OUT, "05-detail-fair-badge-closeup.png"))
        await page.evaluate("document.querySelector('#fairFeed').scrollIntoView({block:'center'})")
        await page.wait_for_timeout(400)
        await page.screenshot(path=os.path.join(OUT, "06-detail-feed-empty-390x844.png"))

        # ---------- E-2. 피드 행 표기(실데이터 모양) ----------
        #   실DB 에 당첨 기록이 0건이므로 ck_recent_draws 응답만 가짜로 바꿔 행 표기를 확인한다.
        FEED = json.dumps([
            {"grade": "B", "prize_name": "마이코 마스코트 치이카와", "ticket_no": 37, "drawn_at": "2026-12-16T05:22:00+00:00"},
            {"grade": "A", "prize_name": "마이코 마스코트 하치와레", "ticket_no": 12, "drawn_at": "2026-12-16T05:19:00+00:00"},
            {"grade": "last", "prize_name": "게이코 마스코트 우사기", "ticket_no": None, "drawn_at": "2026-12-16T05:07:00+00:00"},
        ], ensure_ascii=False)

        async def feed_route(rt):
            await rt.fulfill(status=200, content_type="application/json", body=FEED)

        await ctx.route("**/rest/v1/rpc/ck_recent_draws", feed_route)
        await page.evaluate("loadRecent(state.sid).then(() => renderFeed())")
        await page.wait_for_timeout(800)
        feed = await page.evaluate("""(() => {
          const rows = Array.from(document.querySelectorAll('#feedList li')).map(li =>
            Array.from(li.children).map(c => c.textContent.trim()).join(' | '));
          return { n: rows.length, rows,
            sub: document.querySelector('#feedSub').innerText.trim(),
            listShown: !document.querySelector('#feedList').hidden,
            empty: document.querySelector('#feedEmpty').hidden,
            note: document.querySelector('#feedNote').hidden ? '' : document.querySelector('#feedNote').innerText.trim(),
            who: document.querySelector('#feedList').innerText.includes('**') };
        })()""")
        ok("E9 피드 3행 · '12/16 14:22 | 37번 티켓 | B상 | 상품명' 형식",
           feed["n"] == 3 and feed["rows"][0] == "12/16 14:22 | 37번 티켓 | B상 | 마이코 마스코트 치이카와", feed["rows"])
        ok("E10 LAST 보너스 행은 번호 대신 '보너스'", "보너스" in feed["rows"][2] and "LAST" in feed["rows"][2], feed["rows"][2:])
        ok("E11 피드에 이름(가림 표기·** 없음)", not feed["who"], feed["rows"])
        ok("E12 피드 부제 = 최근 3건", "최근 당첨" in feed["sub"] and "3건" in feed["sub"], feed["sub"])
        await page.evaluate("document.querySelector('#fairFeed').scrollIntoView({block:'center'})")
        await page.wait_for_timeout(300)
        await page.screenshot(path=os.path.join(OUT, "06b-detail-feed-rows-390x844.png"))
        await ctx.unroute("**/rest/v1/rpc/ck_recent_draws")
        await page.evaluate("loadRecent(state.sid).then(() => renderFeed())")
        await page.wait_for_timeout(500)

        # ---------- F. 상세 → 검증 해시 모달(64자리) ----------
        await page.click("#btnFairHashDet")
        await page.wait_for_selector("#fairModal:not([hidden])")
        await page.wait_for_timeout(400)
        dm = await page.evaluate("""(() => {
          const a = document.querySelector('#fxHashA').textContent.trim();
          const b = document.querySelector('#fxHashB').textContent.trim();
          return { a, b, len: (a + b).replace(/\\s/g,'').length,
            hex: /^[0-9a-f]+$/.test((a + b).replace(/\\s/g,'')),
            state: document.querySelector('#fxState').textContent.trim(),
            lockAt: document.querySelector('#fxLockAt').textContent.trim(),
            reveal: document.querySelector('#fxReveal').textContent.trim(),
            oneShown: !document.querySelector('#fxOne').hidden,
            listHidden: document.querySelector('#fxListBox').hidden,
            okHidden: document.querySelector('#fxOk').hidden };
        })()""")
        ok("F1 64자리 해시 두 줄 표시", dm["len"] == 64 and dm["hex"], dm["len"])
        ok("F2 고정 시각·원본 공개 전", re.match(r"^\d{1,2}/\d{1,2} \d{2}:\d{2}$", dm["lockAt"]) and dm["state"] == "원본 공개 전" and dm["reveal"] == "판 종료 후", dm)
        ok("F3 상세 모드 = 단일 해시만", dm["oneShown"] and dm["listHidden"], dm)
        await page.screenshot(path=os.path.join(OUT, "07-detail-hash-modal-390x844.png"))
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(300)

        # ---------- G. PRIZE INFO #pzIdx 잘림 ----------
        # 2장 갤러리 상품(K상) 카드 열기
        await page.evaluate("""(() => { const el = Array.from(document.querySelectorAll('#prizeGrid .pline'))
            .find(e => e.querySelector('.g').textContent.trim() === 'K상'); el.scrollIntoView({block:'center'}); el.click(); })()""")
        await page.wait_for_selector("#prizeModal:not([hidden])")
        await page.wait_for_timeout(800)
        g1 = await page.evaluate("""(() => {
          const gal = document.querySelector('#pzGal').getBoundingClientRect();
          const idx = document.querySelector('#pzIdx').getBoundingClientRect();
          const cs = getComputedStyle(document.querySelector('#pzIdx'));
          return { hidden: document.querySelector('#pzIdx').hidden, text: document.querySelector('#pzIdx').textContent,
            top: +(idx.top - gal.top).toFixed(1), right: +(gal.right - idx.right).toFixed(1),
            w: +idx.width.toFixed(1), h: +idx.height.toFixed(1),
            z: cs.zIndex, inside: idx.left >= gal.left - .5 && idx.right <= gal.right + .5 && idx.top >= gal.top - .5 && idx.bottom <= gal.bottom + .5 };
        })()""")
        await page.screenshot(path=os.path.join(OUT, "08-prize-slide1-390x844.png"))
        await page.click("#pzNext")
        await page.wait_for_timeout(700)
        g2 = await page.evaluate("""(() => {
          const gal = document.querySelector('#pzGal').getBoundingClientRect();
          const idx = document.querySelector('#pzIdx').getBoundingClientRect();
          const imgs = document.querySelectorAll('#pzTrack img');
          return { text: document.querySelector('#pzIdx').textContent,
            top: +(idx.top - gal.top).toFixed(1), right: +(gal.right - idx.right).toFixed(1),
            w: +idx.width.toFixed(1), h: +idx.height.toFixed(1),
            imgs: imgs.length, seg: getComputedStyle(document.querySelector('.pz-track')).transform,
            inside: idx.left >= gal.left - .5 && idx.right <= gal.right + .5 && idx.top >= gal.top - .5 && idx.bottom <= gal.bottom + .5 };
        })()""")
        await page.screenshot(path=os.path.join(OUT, "09-prize-slide2-390x844.png"))
        # 배지 영역만 확대(잘림 확인용)
        gbox = await page.evaluate("""(() => { const r = document.querySelector('#pzIdx').getBoundingClientRect();
            return { x: r.left, y: r.top, w: r.width, h: r.height }; })()""")
        await page.screenshot(path=os.path.join(OUT, "10-prize-slide2-idx-crop.png"), clip={
            "x": max(0, gbox["x"] - 26), "y": max(0, gbox["y"] - 26), "width": gbox["w"] + 52, "height": gbox["h"] + 52})
        ok("G1 슬라이드1 배지 = 갤러리 안쪽(위/오른쪽 10px)", g1["inside"] and abs(g1["top"] - 10) < 1.5 and abs(g1["right"] - 10) < 1.5 and g1["text"] == "1 / 2", g1)
        ok("G2 슬라이드2 배지 = 갤러리 안쪽(위/오른쪽 10px)", g2["inside"] and abs(g2["top"] - 10) < 1.5 and abs(g2["right"] - 10) < 1.5 and g2["text"] == "2 / 2", g2)
        ok("G3 이미지 레이어보다 위(z-index 3 · 트랙 0)", g1["z"] == "3", g1["z"])
        ok("G4 배지 크기 정상(잘리지 않은 26x18 내외)", 18 <= g2["w"] <= 60 and 14 <= g2["h"] <= 26, (g2["w"], g2["h"]))
        await page.click("#pzClose")
        await page.wait_for_timeout(250)

        # ---------- H. 옛 localStorage 60건 자동 정리 ----------
        await page.evaluate("""(() => {
          const items = [];
          for (let i = 0; i < 60; i++) items.push({ code: 'POKO-TEST-' + String(1000 + i), series_id: 'kyoto', series_vol: 1,
            series_short: '모구모구 교토', ticket_no: i + 1, grade: 'K', prize_name: '옛 테스트 상품 ' + (i + 1),
            img_url: '', is_last: false, drawn_at: '2026-12-15T10:00:00.000Z' });
          localStorage.setItem('kujicode.results.v1', JSON.stringify(items));
          localStorage.setItem('kujicode.used.v2', JSON.stringify(['POKO-TEST-1000', 'POKO-TEST-1001']));
        })()""")
        before = await page.evaluate("""JSON.parse(localStorage.getItem('kujicode.results.v1')||'[]').length""")
        await page.reload(wait_until="networkidle")
        await page.wait_for_timeout(1200)
        await dismiss_notice(page)
        await page.wait_for_timeout(1800)
        after = await page.evaluate("""({ r: JSON.parse(localStorage.getItem('kujicode.results.v1')||'[]').length,
            u: JSON.parse(localStorage.getItem('kujicode.used.v2')||'[]').length })""")
        ok("H1 옛 기록 60건 저장 확인", before == 60, before)
        ok("H2 서버에 없는 옛 뽑기 기록 자동 삭제", after["r"] == 0, after)
        ok("H3 서버에 없는 옛 사용코드 자동 삭제", after["u"] == 0, after)
        await page.goto(url, wait_until="networkidle")
        await page.wait_for_selector(".scard")
        await dismiss_notice(page)
        await page.wait_for_timeout(400)
        await page.click("#btnMyDraw")
        await page.wait_for_timeout(1400)
        my = await page.evaluate("""({ code: !document.querySelector('#codeModal').hidden,
            batch: !document.querySelector('#batchModal').hidden,
            hist: !document.querySelector('#histModal').hidden })""")
        ok("H4 「내 뽑기」에 옛 60건이 뜨지 않음(코드 조회 안내로)", my["code"] and not my["batch"] and not my["hist"], my)
        await page.screenshot(path=os.path.join(OUT, "11-mydraw-after-prune-390x844.png"))
        await page.click("#codeClose")
        await page.wait_for_timeout(200)

        # ---------- I. 홈 회귀 · 오류/쓰기 0 ----------
        await page.wait_for_timeout(600)
        home = await page.evaluate("""(() => ({ cards: document.querySelectorAll('.scard').length,
            left: Array.from(document.querySelectorAll('.scard .ga-v')).map(e => e.innerText.trim()),
            h: document.documentElement.scrollHeight > 0 }))()""")
        ok("I1 홈 카드 4장 · 가격순 잔여 199/199·99/99·99/99·120/120",
           home["cards"] == 4 and home["left"] == ["199 / 199", "99 / 99", "99 / 99", "120 / 120"], home["left"])
        ok("I2 콘솔·페이지 오류 0", len(console_errors) == 0, console_errors[:3])
        ok("I3 HTTP 오류 0", len(http_errors) == 0, http_errors[:3])
        ok("I4 쓰기 RPC 0회 (ck_track 차단 · ck_redeem/ck_draw/ck_queue 호출 없음)",
           all(w == "ck_track" for w in write_calls), write_calls)
        ok("I5 읽기 RPC만 사용", set(read_calls) <= {"ck_series_list", "ck_public_lineup", "ck_ticket_map",
                                                     "ck_recent_draws", "ck_allocation", "ck_alloc_list", "ck_codes_exist"},
           sorted(set(read_calls)))
        await page.screenshot(path=os.path.join(OUT, "12-home-390x844.png"))

        # 360px 회귀 — 2칸 버튼이 한 줄에 들어가는지
        await page.set_viewport_size({"width": 360, "height": 640})
        await page.wait_for_timeout(500)
        s360 = await page.evaluate("""(() => {
          const s = document.querySelector('.sealp').getBoundingClientRect();
          const br = document.querySelector('#scHome .brand').getBoundingClientRect();
          return { gap: Math.round(s.left - br.right), right: Math.round(window.innerWidth - s.right),
            ovf: document.documentElement.scrollWidth - window.innerWidth,
            vols: Array.from(document.querySelectorAll('#seriesList .scard .vol')).map(e => e.textContent.trim()),
            aWrap: document.querySelector('#btnFairHome').scrollWidth > document.querySelector('#btnFairHome').clientWidth + 1 };
        })()""")
        ok("J1 360px 2칸 버튼 한 줄·넘침 없음", s360["gap"] >= 6 and s360["ovf"] <= 0 and not s360["aWrap"], s360)
        ok("J2 360px 카드 순서 유지 = 4탄·2탄·1탄·3탄", s360["vols"] == ["4탄", "2탄", "1탄", "3탄"], s360["vols"])
        await page.screenshot(path=os.path.join(OUT, "13-home-360x640.png"))
        await page.evaluate("document.querySelector('#seriesList').scrollIntoView({block:'center'})")
        await page.wait_for_timeout(350)
        await page.screenshot(path=os.path.join(OUT, "series-order-360x640.png"))
        await page.evaluate("window.scrollTo(0, 0)")
        await page.wait_for_timeout(200)

        # ---------- K. 서버가 어떤 순서로 줘도 가격 오름차순 · 동가면 vol 오름차순 ----------
        ctx2 = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                   timezone_id="Asia/Seoul", locale="ko-KR")
        pg2 = await ctx2.new_page()
        mock = [
          {"id": "kyoto", "vol": 1, "name": "A", "short": "A", "cover": "", "price_krw": 11900, "remaining": 1, "total": 1},
          {"id": "tie9", "vol": 9, "name": "T9", "short": "T9", "cover": "", "price_krw": 8500, "remaining": 1, "total": 1},
          {"id": "usagi", "vol": 4, "name": "B", "short": "B", "cover": "", "price_krw": 8500, "remaining": 1, "total": 1},
          {"id": "enima", "vol": 3, "name": "C", "short": "C", "cover": "", "price_krw": 12900, "remaining": 1, "total": 1},
          {"id": "clinic", "vol": 2, "name": "D", "short": "D", "cover": "", "price_krw": 10900, "remaining": 1, "total": 1},
        ]
        async def mock_route(rt):
            u = rt.request.url
            m = re.search(r"/rest/v1/rpc/([a-z_]+)", u)
            name = m.group(1) if m else ""
            if name == "ck_series_list":
                return await rt.fulfill(status=200, content_type="application/json", body=json.dumps(mock, ensure_ascii=False))
            if name == "ck_track":
                return await rt.fulfill(status=200, content_type="application/json", body="{}")
            if name in ("ck_redeem", "ck_draw", "ck_queue_join", "ck_queue_leave"):
                return await rt.fulfill(status=200, content_type="application/json", body='{"ok":false,"reason":"blocked_in_test"}')
            if name:
                return await rt.fulfill(status=200, content_type="application/json", body="[]")
            return await rt.continue_()
        await ctx2.route("**/rest/v1/rpc/*", mock_route)
        await pg2.goto(url + "?utm_source=v113mock", wait_until="networkidle")
        await pg2.wait_for_selector(".scard", timeout=15000)
        await pg2.wait_for_timeout(400)
        mm = await pg2.evaluate("state.series.map(s => s.id)")
        ok("K1 서버 응답이 뒤섞여도 가격 오름차순 · 동가 vol 오름차순", mm == ["usagi", "tie9", "clinic", "kyoto", "enima"], mm)
        await ctx2.close()

        await b.close()
    httpd.shutdown()

    print("\n==== 읽기 RPC:", sorted(set(read_calls)), "| 쓰기 시도:", write_calls)
    print(f"==== PASS {len(PASS)} · FAIL {len(FAIL)}")
    if FAIL:
        print("\n".join("  FAIL · " + f for f in FAIL))
        return 1
    print(f"==== 스크린샷: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
