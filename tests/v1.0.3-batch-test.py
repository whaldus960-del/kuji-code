#!/usr/bin/env python3
"""포코코드 1.0.3 — 여러 장 연속 뽑기 결과 한눈에 모아보기 + 「내 뽑기」 다건 표시 검증.

검증 (390×844 · 360×640 두 화면)
  1) 버전 토큰 1.0.3 (CONFIG.version · styles/app.js/아이콘 ?v= · 푸터)
  2) 1장짜리 코드 10개를 연속으로 뽑는 동안에는 모아보기 버튼이 뜨지 않는다
  3) 마지막(10번째) 결과 모달에 「이번에 뽑은 10개 모아보기」 버튼이 뜬다
  4) 모달: 제목·부제·등급 요약 칩(I상1 J상1 K상1 L상5 M상2)·2열 카드 10장·#번호 표시
  5) [전체 결과 이미지 저장] → PNG 다운로드 오류 0건 (파일 크기 확인, PNG 시그니처)
  6) LAST 보너스가 있으면 그리드에 한 장 더(LAST+ 배지) 붙고 개수 표기는 티켓 수(10)
  7) 「내 뽑기」: 이 기기 기록 10건 → 마지막 1건이 아니라 10건 모아보기 모달
     (+ [전체 결과 이미지 저장] · [다른 코드로 결과 조회하기])
  8) 「내 뽑기」: 기록 0건 → 코드 입력(조회) 모달 / 1건 → 그 1건만
  9) 다시 보기(#histModal)에 2건 이상이면 [모아보기] → 같은 그리드
 10) 콘솔·페이지·HTTP 오류 0건

ck_redeem / ck_draw / ck_code_results 는 네트워크 단계에서 가짜 응답으로 바꾼다 — 실DB 무변화.
"""
import asyncio, json, os, sys, threading, functools, http.server, socketserver, datetime

if not os.environ.get("PW_LIBS_READY"):
    os.environ["LD_LIBRARY_PATH"] = ":".join(filter(None, [
        "/workspace/.locallibs", "/workspace/.libs/usr/lib/x86_64-linux-gnu",
        "/workspace/work/.pw-libs/so", os.environ.get("LD_LIBRARY_PATH", "")]))
    os.environ["PW_LIBS_READY"] = "1"
    if os.environ.get("_PW_REEXEC") != "1":
        os.environ["_PW_REEXEC"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.0.3"))
PORT = 8913
ROOT = BASE
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

CODES = [f"POKO-TS03-{i:04d}" for i in range(1, 11)]
MSG = ("[포코코드] 주문하신 실물 뽑기 교환코드 10개를 보내드립니다.\n\n"
       + "\n".join(f"{i+1}. {c}" for i, c in enumerate(CODES))
       + "\n\nhttps://code.pokokuji.kr 에서 [코드 입력하기] → [전체 메시지 붙여넣기]를 눌러 주세요.")

GRADES = ["I", "J", "K", "L", "L", "L", "L", "L", "M", "M"]
PRIZES = [
    ("I", "와후쿠 쿠리만쥬 인형", "assets/ky-10-i-wafuku-kurimanju.webp"),
    ("J", "와후쿠 라코 인형", "assets/ky-11-j-wafuku-rakko.webp"),
    ("K", "아크릴 스탠드", "assets/ky-12-k-acrylic-stand.webp"),
    ("L", "아크릴 키홀더", "assets/ky-13-l-acrylic-keychain.webp"),
    ("L", "아크릴 키홀더", "assets/ky-13-l-acrylic-keychain.webp"),
    ("L", "아크릴 키홀더", "assets/ky-13-l-acrylic-keychain.webp"),
    ("L", "아크릴 키홀더", "assets/ky-13-l-acrylic-keychain.webp"),
    ("L", "아크릴 키홀더", "assets/ky-13-l-acrylic-keychain.webp"),
    ("M", "스티커 컬렉션", "assets/ky-14-m-sticker-collection.webp"),
    ("M", "스티커 컬렉션", "assets/ky-14-m-sticker-collection.webp"),
]
DRAW = {"n": 0}


def iso(seconds):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return t.isoformat().replace("+00:00", "+00:00")


def fake_redeem(code):
    """모든 코드가 1장짜리 — 10개를 한 번에 확인해 10회를 연속으로 뽑는다."""
    return {"ok": True, "status": "ok", "protected": False, "code": code, "series_id": "kyoto",
            "series_vol": 1, "series_short": "모구모구 교토", "tickets": 1, "used": 0,
            "left": 1, "expires_at": iso(72 * 3600), "series_remaining": 88,
            "queue": None, "queue_reason": None, "queue_active": False}


def fake_draw(code):
    i = DRAW["n"]
    DRAW["n"] = i + 1
    grade, name, img = PRIZES[min(i, len(PRIZES) - 1)]
    return {"ok": True, "draw_id": "00000000-0000-4000-8000-000000000000", "code": code,
            "series_id": "kyoto", "series_vol": 1, "series_short": "모구모구 교토",
            "ticket_no": 12 + i, "ticket_total": 99, "grade": grade,
            "prize_name": name, "name": name, "img": img, "value_krw": 0,
            "series_remaining": 87 - i, "queue": None, "bonus": None, "left": 0}


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), handler) as httpd:
        httpd.serve_forever()


async def _wait_port():
    import socket
    for _ in range(60):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
                return
        except OSError:
            await asyncio.sleep(0.1)


def png_ok(path):
    try:
        with open(path, "rb") as f:
            head = f.read(8)
        return head == b"\x89PNG\r\n\x1a\n" and os.path.getsize(path) > 20000, os.path.getsize(path)
    except Exception as e:
        return False, str(e)


async def run(width, height, results):
    from playwright.async_api import async_playwright

    tag = f"{width}x{height}"
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, reqfail, http_err = [], [], []
    DRAW["n"] = 0

    def check(name, ok, detail=""):
        results.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if not ok else ""))

    async def tap(pg, sel):
        await pg.evaluate("(s)=>{const t=document.querySelector(s); if(t) t.scrollIntoView({block:'center',inline:'nearest'});}", sel)
        await pg.wait_for_timeout(120)
        await pg.click(sel)

    async def close_notice(pg):
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(400)

    async def paste_msg(pg, text):
        await pg.evaluate("(t)=>{ window.__pasteText = t; }", text)
        await tap(pg, "#btnPasteMsg")
        await pg.wait_for_timeout(450)

    async def boot(pg):
        await pg.goto(url)
        await pg.wait_for_timeout(2200)
        await close_notice(pg)

    async def open_code_modal(pg):
        await tap(pg, "#btnHomeCode")
        await pg.wait_for_timeout(600)
        if not await pg.is_visible("#codeModal"):
            await tap(pg, "#btnHomeCode")
            await pg.wait_for_timeout(600)
        if await pg.is_visible("#codeClear"):
            await pg.click("#codeClear")
            await pg.wait_for_timeout(250)

    async def shot(pg, name, full=False):
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-{name}.png"), full_page=full)

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(
            viewport={"width": width, "height": height}, device_scale_factor=2,
            locale="ko-KR", timezone_id="Asia/Seoul", accept_downloads=True,
            user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"))
        await ctx.add_init_script("""
            Object.defineProperty(navigator, 'clipboard', { value: {
              readText: async () => (window.__pasteText || ''),
              writeText: async () => {}
            }, configurable: true });
        """)
        pg = await ctx.new_page()
        pg.on("console", lambda m: logs.append(("console", m.type, m.text)) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        pg.on("requestfailed", lambda r: reqfail.append((r.url, str(r.failure))))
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
            code = body.get("p_code") or ""
            if "ck_draw" in u:
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_draw(code)))
            elif "ck_redeem" in u:
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_redeem(code)))
            elif "ck_code_results" in u:
                await route.fulfill(status=200, headers=CORS,
                                    body=json.dumps({"ok": True, "code": code, "drawn": []}))
            else:
                await route.continue_()

        await pg.route("**/rest/v1/rpc/**", route_rpc)

        # ---------- 1. 버전 토큰 ----------
        await boot(pg)
        assets = await pg.evaluate("""() => ({
            css: [...document.querySelectorAll('link[rel=stylesheet]')].map(e => e.getAttribute('href')),
            js: [...document.querySelectorAll('script[src]')].map(e => e.getAttribute('src')),
            icon: [...document.querySelectorAll('link[rel*=icon]')].map(e => e.getAttribute('href'))})""")
        check("styles.css?v=1.0.3", all("styles.css?v=1.0.3" in x for x in assets["css"]), assets["css"])
        check("app.js?v=1.0.3", all("app.js?v=1.0.3" in x for x in assets["js"]), assets["js"])
        check("아이콘 ?v=1.0.3", all("v=1.0.3" in x for x in assets["icon"]) and len(assets["icon"]) >= 3, assets["icon"])
        ver = await pg.evaluate("CONFIG.version")
        check("CONFIG.version = 1.0.3", ver == "1.0.3", ver)
        foot = await pg.inner_text(".foot-dim")
        check("푸터 v1.0.3 표기", "v1.0.3" in foot, foot)
        await shot(pg, "01-home")

        # ---------- 2. 코드 10개 확인 → 10회 연속 뽑기 ----------
        await open_code_modal(pg)
        await paste_msg(pg, MSG)
        vals = await pg.evaluate("[...document.querySelectorAll('#codeFields input')].map(i=>i.value)")
        check("코드 10개 입력", len(vals) == 10 and all(vals), len([v for v in vals if v]))
        await tap(pg, "#btnVerify")
        await pg.wait_for_timeout(3000)
        await close_notice(pg)
        st = await pg.evaluate("() => ({left: state.redeemed && state.redeemed.left, multi: state.redeemed && state.redeemed.multi, batch: state.sessionBatchDraws.length})")
        check("확인 후 남은 10회 · 배치 기록 0", st["left"] == 10 and st["batch"] == 0, st)

        if not await pg.is_visible("#agreeBox"):
            await pg.evaluate("renderAll()")
            await pg.wait_for_timeout(300)
        await tap(pg, "#agreeBox .agree-mark")
        await pg.wait_for_timeout(250)

        for i in range(10):
            await pg.evaluate("""() => {
                const c = [...document.querySelectorAll('#numgrid .n:not(.taken)')][0];
                if (c) c.click();
            }""")
            await pg.wait_for_timeout(220)
            await pg.click("#btnDraw")
            await pg.wait_for_function("() => !document.querySelector('#resultModal').hidden", timeout=20000)
            await pg.wait_for_timeout(350)
            vis = await pg.evaluate("() => ({b: !document.querySelector('#btnBatch').hidden, tx: document.querySelector('#btnBatchTx').textContent})")
            if i < 9:
                check(f"{i+1}회차에는 모아보기 버튼 없음", vis["b"] is False, vis)
                if await pg.is_visible("#btnAgain"):
                    await pg.click("#btnAgain")
                else:
                    await pg.evaluate("closeResult()")
                await pg.wait_for_timeout(600)
            else:
                check("10회차 결과 모달에 모아보기 버튼 노출", vis["b"] is True, vis)
                check("버튼 문구 '이번에 뽑은 10개 모아보기'", vis["tx"].strip() == "이번에 뽑은 10개 모아보기", vis["tx"])
                await shot(pg, "02-result-last")

        # 결과 모달 하단 버튼 배치 — 겹침/넘침 없음
        geo = await pg.evaluate("""() => {
            const r = document.querySelector('#btnBatch').getBoundingClientRect();
            const s = document.querySelector('#btnSaveImg').getBoundingClientRect();
            const a = document.querySelector('.ractions').getBoundingClientRect();
            const sh = document.querySelector('.result-sheet').getBoundingClientRect();
            return {bT: r.top, bB: r.bottom, bW: r.width, sT: s.top, sB: s.bottom, aB: a.bottom,
                    shW: sh.width, vw: innerWidth, scrollH: document.querySelector('.result-sheet').scrollHeight,
                    clientH: document.querySelector('.result-sheet').clientHeight};
        }""")
        check("모아보기 버튼이 저장 버튼 위·겹치지 않음", geo["bB"] <= geo["sT"] + 1, geo)
        check("모아보기 버튼 폭이 시트 안에 들어옴", geo["bW"] <= geo["shW"] - 20, geo)
        check("모아보기 버튼이 화면 안", geo["bW"] <= geo["vw"], geo)

        # ---------- 3. 모아보기 모달 ----------
        await pg.click("#btnBatch")
        await pg.wait_for_timeout(600)
        bm = await pg.evaluate("""() => {
            const m = document.querySelector('#batchModal');
            const cards = [...document.querySelectorAll('#batchGrid .bcard')];
            const imgs = [...document.querySelectorAll('#batchGrid img')];
            return {
                open: !m.hidden,
                title: document.querySelector('#batchTitle').textContent.trim(),
                sub: document.querySelector('#batchSub').textContent.trim(),
                chips: [...document.querySelectorAll('#batchChips .bchip')].map(c => c.innerText.replace(/\\s+/g,' ').trim()),
                cards: cards.length,
                names: cards.map(c => c.querySelector('.bcard-n').textContent.trim()),
                nos: cards.map(c => c.querySelector('.bcard-no').textContent.trim()),
                badges: cards.map(c => c.querySelector('.bcard-g').innerText.replace(/\\s+/g,' ').trim()),
                imgOk: imgs.filter(i => i.complete && i.naturalWidth > 0).length,
                imgs: imgs.length,
                cardW: cards[0] ? Math.round(cards[0].getBoundingClientRect().width) : 0,
                gridScroll: (() => { const g = document.querySelector('#batchGrid'); return {sh: g.scrollHeight, ch: g.clientHeight}; })(),
                saveTx: document.querySelector('#btnBatchImgTx').textContent.trim(),
                lookupHidden: document.querySelector('#batchLookup').hidden,
                sheetW: Math.round(document.querySelector('.batch-sheet').getBoundingClientRect().width),
                vw: innerWidth
            };
        }""")
        check("모아보기 모달 열림", bm["open"] is True, bm)
        check("제목 '이번에 뽑은 상품 한눈에 보기'", bm["title"] == "이번에 뽑은 상품 한눈에 보기", bm["title"])
        check("부제에 시리즈·총 10개", ("모구모구 교토" in bm["sub"]) and ("총 10개" in bm["sub"]), bm["sub"])
        chips = " ".join(bm["chips"])
        check("등급 요약 칩 I상 1·J상 1·K상 1·L상 5·M상 2",
              all(x in chips for x in ["I상 1", "J상 1", "K상 1", "L상 5", "M상 2"]), chips)
        check("카드 10장", bm["cards"] == 10, bm["cards"])
        check("카드에 상품명·#티켓번호", all(bm["names"]) and all(n.startswith("#") for n in bm["nos"]), bm["nos"][:3])
        check("카드 등급 배지 표시", bm["badges"][0].startswith("I") and bm["badges"][3].startswith("L"), bm["badges"])
        check("상품 이미지 모두 로드", bm["imgs"] == 10 and bm["imgOk"] == 10, f'{bm["imgOk"]}/{bm["imgs"]}')
        check("2열 카드 폭이 화면 안", 120 < bm["cardW"] < bm["vw"] / 2, bm["cardW"])
        check("그리드는 모달 안에서 스크롤", bm["gridScroll"]["ch"] > 0 and bm["gridScroll"]["sh"] >= bm["gridScroll"]["ch"], bm["gridScroll"])
        check("하단 '전체 결과 이미지 저장'", bm["saveTx"] == "전체 결과 이미지 저장", bm["saveTx"])
        check("이번 배치 모달에는 다른 코드 조회 버튼 없음", bm["lookupHidden"] is True, bm["lookupHidden"])
        ov = await pg.evaluate("() => ({sw: document.documentElement.scrollWidth, vw: innerWidth})")
        check("가로 넘침 없음", ov["sw"] <= ov["vw"] + 1, ov)
        await shot(pg, "03-batch-modal")
        await pg.evaluate("() => { document.querySelector('#batchGrid').scrollTop = 99999; }")
        await pg.wait_for_timeout(250)
        await shot(pg, "04-batch-modal-bottom")

        # ---------- 4. 전체 결과 이미지 저장 ----------
        card_n = 0
        fname = ""
        try:
            async with pg.expect_download(timeout=25000) as dl_info:
                await pg.click("#btnBatchImg")
            dl = await dl_info.value
            fname = dl.suggested_filename
            card_n = os.path.join(OUT, f"{tag}-05-batch-image.png")
            await dl.save_as(card_n)
        except Exception as e:
            check("전체 결과 이미지 다운로드", False, str(e))
        if card_n:
            ok, size = png_ok(card_n)
            check("모아보기 PNG 저장(시그니처·20KB 이상)", ok, size)
            check("다운로드 파일명 .png", fname.endswith(".png"), fname)
        toast = await pg.evaluate("() => (document.querySelector('#toast') || {}).innerText || ''")
        check("저장 토스트", "저장" in toast, toast)
        save_btn = await pg.evaluate("() => document.querySelector('#btnBatchImg').disabled")
        check("저장 버튼 다시 활성", save_btn is False, save_btn)

        # 캔버스 크기 확인 (직접 렌더)
        dim = await pg.evaluate("""async () => {
            const blob = await renderBatchCard(batchState.items);
            if (!blob) return null;
            const bmp = await createImageBitmap(blob);
            return {w: bmp.width, h: bmp.height, kb: Math.round(blob.size/1024)};
        }""")
        check("이미지 폭 1080px", dim and dim["w"] == 1080, dim)
        check("이미지 높이(10개 그리드) 충분", dim and dim["h"] > 1000, dim)

        # ---------- 5. LAST 보너스까지 ----------
        bonus = await pg.evaluate("""async () => {
            openBatchModal([
              {grade:'I', name:'와후쿠 쿠리만쥬 인형', img:'assets/ky-10-i-wafuku-kurimanju.webp', ticket_no: 21},
              {grade:'last', name:'게이샤 우사기 인형', img:'assets/ky-01-last-geisha-usagi.webp', ticket_no: 99, is_last: true},
              {grade:'last', name:'LAST 보너스 미니 인형', img:'assets/ky-02-a-maiko-hachiware.webp', is_bonus: true}
            ], {title: '보너스 확인'});
            await new Promise(r => setTimeout(r, 700));
            const cards = [...document.querySelectorAll('#batchGrid .bcard')];
            return {n: cards.length,
                    chips: [...document.querySelectorAll('#batchChips .bchip')].map(c => c.innerText.replace(/\\s+/g,' ').trim()),
                    badges: cards.map(c => c.querySelector('.bcard-g').innerText.replace(/\\s+/g,' ').trim()),
                    nos: cards.map(c => c.querySelector('.bcard-no').textContent.trim()),
                    sub: document.querySelector('#batchSub').textContent.trim()};
        }""")
        check("LAST 보너스 카드까지 3장", bonus["n"] == 3, bonus)
        check("칩에 LAST·LAST+ 강조", any("LAST" in c for c in bonus["chips"]) and any("LAST+" in c for c in bonus["chips"]), bonus["chips"])
        check("보너스 카드 문구 'LAST 보너스'", "LAST 보너스" in bonus["nos"], bonus["nos"])
        check("부제에 보너스 포함 표기", "보너스 포함" in bonus["sub"], bonus["sub"])
        await shot(pg, "06-batch-bonus")
        bdim = await pg.evaluate("""async () => {
            const blob = await renderBatchCard(batchState.items);
            const bmp = await createImageBitmap(blob);
            return {w: bmp.width, h: bmp.height};
        }""")
        check("보너스 포함 이미지도 생성", bdim and bdim["w"] == 1080 and bdim["h"] > 600, bdim)
        await pg.click("#btnBatchClose")
        await pg.wait_for_timeout(400)

        # 결과 모달 닫기 (2단계: 보너스 모달 → 결과 모달)
        if await pg.is_visible("#batchModal"):
            await pg.click("#btnBatchClose")
            await pg.wait_for_timeout(300)
        await pg.evaluate("closeResult()")
        await pg.wait_for_timeout(400)

        # ---------- 6. 「내 뽑기」 — 이 기기 기록 10건 ----------
        recs = await pg.evaluate("localResults().length")
        check("이 기기에 당첨 기록 10건", recs == 10, recs)
        await pg.evaluate("goHome({ push: false })")
        await pg.wait_for_timeout(700)
        await tap(pg, "#btnMyDraw")
        await pg.wait_for_timeout(900)
        my = await pg.evaluate("""() => ({
            batch: !document.querySelector('#batchModal').hidden,
            hist: !document.querySelector('#histModal').hidden,
            title: document.querySelector('#batchTitle').textContent.trim(),
            sub: document.querySelector('#batchSub').textContent.trim(),
            cards: document.querySelectorAll('#batchGrid .bcard').length,
            lookup: !document.querySelector('#batchLookup').hidden,
            saveTx: document.querySelector('#btnBatchImgTx').textContent.trim(),
            chips: [...document.querySelectorAll('#batchChips .bchip')].map(c => c.innerText.replace(/\\s+/g,' ').trim())
        })""")
        check("내 뽑기 → 모아보기 모달(10건)", my["batch"] and my["cards"] == 10, my)
        check("내 뽑기 제목 '내가 뽑은 상품 한눈에 보기'", my["title"] == "내가 뽑은 상품 한눈에 보기", my["title"])
        check("내 뽑기 [전체 결과 이미지 저장]", my["saveTx"] == "전체 결과 이미지 저장", my["saveTx"])
        check("내 뽑기 [다른 코드로 결과 조회하기]", my["lookup"] is True, my["lookup"])
        await shot(pg, "07-my-draw-batch")

        card2 = 0
        try:
            async with pg.expect_download(timeout=25000) as dl2_info:
                await pg.click("#btnBatchImg")
            dl2 = await dl2_info.value
            card2 = os.path.join(OUT, f"{tag}-08-my-draw-image.png")
            await dl2.save_as(card2)
        except Exception as e:
            check("내 뽑기 이미지 다운로드", False, str(e))
        if card2:
            ok2, size2 = png_ok(card2)
            check("내 뽑기 PNG 저장", ok2, size2)

        # 다른 코드로 결과 조회하기 → 코드 입력(조회) 모달
        await pg.click("#batchLookup")
        await pg.wait_for_timeout(700)
        lk = await pg.evaluate("""() => ({
            batch: !document.querySelector('#batchModal').hidden,
            code: !document.querySelector('#codeModal').hidden,
            mode: (typeof codeMode === 'undefined') ? '' : codeMode,
            btn: (document.querySelector('#btnVerifyTx') || {}).textContent || ''
        })""")
        check("조회 버튼 → 코드 입력(조회) 모달", lk["code"] and not lk["batch"], lk)
        check("조회 모드(lookup)로 열림", lk["mode"] == "lookup", lk)
        await pg.click("#codeClose")
        await pg.wait_for_timeout(400)

        # ---------- 7. 다시 보기(#histModal) 2건 이상 → [모아보기] ----------
        await pg.evaluate("""() => {
            localStorage.setItem('kujicode.results.v1', JSON.stringify([
              {code:'POKO-TS03-0001', series_id:'kyoto', series_vol:1, series_short:'모구모구 교토', ticket_no:41, grade:'B', prize_name:'와후쿠 라코 인형', img_url:'assets/ky-11-j-wafuku-rakko.webp', is_last:false, drawn_at:new Date().toISOString()},
              {code:'POKO-TS03-0001', series_id:'kyoto', series_vol:1, series_short:'모구모구 교토', ticket_no:42, grade:'C', prize_name:'아크릴 스탠드', img_url:'assets/ky-12-k-acrylic-stand.webp', is_last:false, drawn_at:new Date().toISOString()},
              {code:'POKO-TS03-0001', series_id:'kyoto', series_vol:1, series_short:'모구모구 교토', ticket_no:43, grade:'D', prize_name:'아크릴 키홀더', img_url:'assets/ky-13-l-acrylic-keychain.webp', is_last:false, drawn_at:new Date().toISOString()}
            ]));
        }""")
        await boot(pg)
        await pg.evaluate("openHistoryFor('POKO-TS03-0001')")
        await pg.wait_for_timeout(800)
        hist = await pg.evaluate("""() => ({
            hist: !document.querySelector('#histModal').hidden,
            hits: document.querySelectorAll('#histList .hit').length,
            batchHidden: document.querySelector('#histBatch').hidden
        })""")
        check("다시 보기 목록 3건", hist["hist"] and hist["hits"] == 3, hist)
        check("2건 이상이면 [모아보기] 노출", hist["batchHidden"] is False, hist)
        await shot(pg, "09-hist-with-batch")
        await pg.click("#histBatch")
        await pg.wait_for_timeout(700)
        hb = await pg.evaluate("""() => ({
            batch: !document.querySelector('#batchModal').hidden,
            cards: document.querySelectorAll('#batchGrid .bcard').length,
            title: document.querySelector('#batchTitle').textContent.trim()
        })""")
        check("다시 보기 [모아보기] → 그리드 3장", hb["batch"] and hb["cards"] == 3, hb)
        await shot(pg, "10-hist-batch")
        await pg.click("#btnBatchClose")
        await pg.wait_for_timeout(300)
        # 닫으면 다시 보기 목록으로 돌아온다
        back = await pg.evaluate("() => ({hist: !document.querySelector('#histModal').hidden, batch: !document.querySelector('#batchModal').hidden})")
        check("모아보기 닫으면 다시 보기로 복귀", back["hist"] and not back["batch"], back)
        await pg.click("#histClose")
        await pg.wait_for_timeout(300)

        # ---------- 8. 기록 1건 → 그 1건만 ----------
        await pg.evaluate("""() => {
            localStorage.setItem('kujicode.results.v1', JSON.stringify([
              {code:'POKO-TS03-0002', series_id:'kyoto', series_vol:1, series_short:'모구모구 교토', ticket_no:51, grade:'B', prize_name:'와후쿠 라코 인형', img_url:'assets/ky-11-j-wafuku-rakko.webp', is_last:false, drawn_at:new Date().toISOString()}
            ]));
            localStorage.removeItem('kujicode.used.v2');
        }""")
        await boot(pg)
        await tap(pg, "#btnMyDraw")
        await pg.wait_for_timeout(800)
        one = await pg.evaluate("""() => ({
            batch: !document.querySelector('#batchModal').hidden,
            hist: !document.querySelector('#histModal').hidden,
            hits: document.querySelectorAll('#histList .hit').length,
            batchHidden: document.querySelector('#histBatch').hidden
        })""")
        check("기록 1건 → 그 1건만 보여 줌", one["hist"] and one["hits"] == 1, one)
        check("1건일 때 [모아보기] 없음", one["batchHidden"] is True, one)
        await shot(pg, "11-single-record")
        await pg.click("#histClose")
        await pg.wait_for_timeout(300)

        # ---------- 9. 1개만 뽑았을 때는 버튼 없음 ----------
        one_draw = await pg.evaluate("""() => {
            state.sessionBatchDraws = [{grade:'L', name:'아크릴 키홀더', img:'assets/ky-13-l-acrylic-keychain.webp', ticket_no:7, code:'POKO-TS03-0009', series_id:'kyoto', series_vol:1, series_short:'모구구토 교토'.replace('구토','구모구'), is_last:false, is_bonus:false}];
            showResult({code:'POKO-TS03-0009', series_id:'kyoto', series_vol:1, series_short:'모구모구 교토', grade:'L', name:'아크릴 키홀더', img:'assets/ky-13-l-acrylic-keychain.webp', ticket_no:7, left:0, series_remaining:40});
            return {hidden: document.querySelector('#btnBatch').hidden};
        }""")
        check("1개만 뽑았을 때 모아보기 버튼 없음", one_draw["hidden"] is True, one_draw)
        await pg.evaluate("closeResult()")
        await pg.wait_for_timeout(300)

        # ---------- 10. 기록 0건 → 코드 입력(조회) ----------
        await pg.evaluate("""() => {
            localStorage.removeItem('kujicode.results.v1');
            localStorage.removeItem('kujicode.used.v2');
        }""")
        await boot(pg)
        await tap(pg, "#btnMyDraw")
        await pg.wait_for_timeout(900)
        zero = await pg.evaluate("""() => ({
            batch: !document.querySelector('#batchModal').hidden,
            code: !document.querySelector('#codeModal').hidden,
            mode: (typeof codeMode === 'undefined') ? '' : codeMode
        })""")
        check("기록 0건 → 코드 입력(조회) 모달", zero["code"] and not zero["batch"], zero)
        check("0건 조회 모드", zero["mode"] == "lookup", zero)
        await shot(pg, "12-empty-record")

        await b.close()

    errs = [x for x in logs if x[0] == "pageerror" or (x[0] == "console" and x[1] == "error")]
    check("콘솔·페이지 오류 0건", len(errs) == 0, errs[:3])
    real_fail = [r for r in reqfail if "ERR_ABORTED" not in str(r[1])]
    check("요청 실패 0건(탭 전환 중단 제외)", len(real_fail) == 0, real_fail[:3])
    check("HTTP 오류 0건", len(http_err) == 0, http_err[:3])


def main():
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    asyncio.run(_wait_port())
    results = []
    for w, h in ((390, 844), (360, 640)):
        asyncio.run(run(w, h, results))
    ok = sum(1 for r in results if r[2])
    bad = [r for r in results if not r[2]]
    print("RESULT: %d/%d PASS" % (ok, len(results)))
    for r in bad:
        print("  FAIL", r)
    print("스크린샷:", OUT)
    return 0 if not bad else 2


if __name__ == "__main__":
    raise SystemExit(main())
