#!/usr/bin/env python3
"""포코코드 1.0 로컬 UI 검증 — 390×844 / 360×640 스샷 + 콘솔·HTTP 오류 + 신규 기능 확인.

v32-ui-check.py 를 1.0 릴리스에 맞춰 확장했다.
· 새로 확인하는 것
  1) 버전 토큰 1.0 (css·js·아이콘 ?v=1.0, CONFIG.version, 푸터 표기)
  2) 「내 뽑기」 상단 메뉴 — 4개가 한 줄에 들어가는지, 조회(입력) 모달 문구
  3) 저장된 결과가 있으면 바로 '내 뽑기 결과' 모달
  4) 지우기(X) → 1~10번 칸 전체 초기화
  5) 입력칸 직접 붙여넣기(paste) → 최대 10칸 자동 분할
  6) 사용 완료(used) 화면의 [다음 코드 입력하고 뽑기]
  7) 결과 모달·이용안내의 '코드를 꼭 보관해 주세요' 안내
· 읽기 RPC(시리즈·라인업·번호판·최근 당첨)는 실제 DB 그대로 보낸다.
  ck_redeem / ck_draw / ck_code_results 는 네트워크 단계에서 가짜 응답으로 바꾼다 —
  실제 재고·당첨 기록을 절대 만들지 않기 위해서다.
"""
import asyncio, json, os, sys, threading, functools, http.server, socketserver, datetime, urllib.request

if not os.environ.get("PW_LIBS_READY"):
    os.environ["LD_LIBRARY_PATH"] = ":".join(filter(None, [
        "/workspace/.locallibs", "/workspace/.libs/usr/lib/x86_64-linux-gnu",
        "/workspace/work/.pw-libs/so", os.environ.get("LD_LIBRARY_PATH", "")]))
    os.environ["PW_LIBS_READY"] = "1"
    if os.environ.get("_PW_REEXEC") != "1":
        os.environ["_PW_REEXEC"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.0"))
PORT = 8901
ROOT = BASE
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}


def iso(seconds):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return t.isoformat().replace("+00:00", "+00:00")


def fake_redeem(code):
    """코드 끝자리로 시나리오를 나눈다 — 0001 새 코드 / 0003 사용 완료 / 0004 만료."""
    if code.endswith("0004"):
        return {"ok": False, "reason": "expired", "code": code, "series_id": "kyoto",
                "series_vol": 1, "series_short": "모구모구 교토", "tickets": 2, "used": 2,
                "left": 0, "expires_at": iso(-3600), "protected": False}
    if code.endswith("0003"):
        return {"ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
                "series_short": "모구모구 교토", "tickets": 1, "used": 1, "left": 0,
                "expires_at": iso(3600), "series_remaining": 98,
                "queue": None, "queue_reason": None, "queue_active": False}
    return {"ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
            "series_short": "모구모구 교토", "tickets": 1, "used": 0, "left": 1,
            "expires_at": iso(72 * 3600), "series_remaining": 98,
            "queue": None, "queue_reason": None, "queue_active": False}


def fake_results(code):
    n = 2 if code.endswith("0004") else 1
    drawn = [{"ticket_no": 17 + k, "grade": "B" if k == 0 else "C",
              "prize_name": "마이코 마스코트 치이카와" if k == 0 else "교토 한정 마스코트",
              "img_url": "assets/ky-03-b-maiko-chiikawa.webp", "is_last": False,
              "drawn_at": iso(-3600 - k)} for k in range(n)]
    return {"ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
            "series_short": "모구모구 교토", "tickets": n, "used": n, "left": 0,
            "drawn_count": n, "drawn": drawn}


def fake_draw(code):
    return {"ok": True, "draw_id": "00000000-0000-4000-8000-000000000000",
            "code": code, "series_id": "kyoto", "series_vol": 1,
            "series_short": "모구모구 교토", "ticket_no": 12, "ticket_total": 99,
            "grade": "B", "prize_name": "마이코 마스코트 치이카와",
            "name": "마이코 마스코트 치이카와",
            "img": "assets/ky-03-b-maiko-chiikawa.webp", "value_krw": 0,
            "series_remaining": 98, "queue": None, "bonus": None,
            "left": 0, "expired_code": False}


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    try:
        with socketserver.TCPServer(("127.0.0.1", PORT), handler) as httpd:
            httpd.serve_forever()
    except OSError as e:
        print("local server error:", e, flush=True)


def db_draw_count():
    """실데이터 보호용 지킴이 — 실행 전후 ck_draws 건수가 같아야 한다."""
    try:
        pat = open("/workspace/.secrets/supabase-pat.txt").read().strip()
        req = urllib.request.Request(
            "https://api.supabase.com/v1/projects/upkwqbooknasjqdjmjhb/database/query",
            data=json.dumps({"query": "select count(*)::int as c from ck_draws"}).encode(),
            headers={"Authorization": "Bearer " + pat, "Content-Type": "application/json"},
            method="POST")
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode())[0]["c"]
    except Exception as e:
        print("draw count check skipped:", e)
        return None


PASTE_MSG = ("[포코코드] 주문 확인 완료! 교환코드 3개를 보내드립니다.\n"
             "사용기한은 72시간입니다.\n"
             " 1) POKO-A1B2-C3D4\n 2) poko e5f6 g7h8\n 3) POKO-9J8K-7L6M\n"
             "문의는 스마트스토어 톡톡으로 주세요.")


async def run(width, height):
    from playwright.async_api import async_playwright

    tag = f"{width}x{height}"
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, reqfail = [], []
    report = {"viewport": tag, "checks": [], "console": logs, "http_fail": reqfail}

    def check(name, ok, detail=""):
        report["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)})

    async def tap(pg, sel):
        await pg.evaluate(
            "(sel) => { const t = document.querySelector(sel); if (t) t.scrollIntoView({block:'center', inline:'nearest'}); }",
            sel)
        await pg.wait_for_timeout(120)
        await pg.click(sel)

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(
            viewport={"width": width, "height": height}, device_scale_factor=2,
            locale="ko-KR", timezone_id="Asia/Seoul",
            user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"))
        pg = await ctx.new_page()
        pg.on("console", lambda m: logs.append(("console", m.type, m.text)) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        pg.on("requestfailed", lambda r: reqfail.append((r.url, str(r.failure))))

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
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_results(code)))
            else:
                await route.continue_()

        await pg.route("**/rest/v1/rpc/**", route_rpc)

        # ---------- 1. 홈 · 버전 토큰 ----------
        await pg.goto(url)
        await pg.wait_for_timeout(2200)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(400)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-01-home.png"), full_page=True)

        assets = await pg.evaluate("""() => ({
            css: [...document.querySelectorAll('link[rel=stylesheet]')].map(e => e.getAttribute('href')),
            js:  [...document.querySelectorAll('script[src]')].map(e => e.getAttribute('src')),
            icon: [...document.querySelectorAll('link[rel*=icon]')].map(e => e.getAttribute('href'))
        })""")
        check("styles.css?v=1.0", any("styles.css?v=1.0" in x for x in assets["css"]), assets["css"])
        check("app.js?v=1.0", any("app.js?v=1.0" in x for x in assets["js"]), assets["js"])
        check("아이콘 ?v=1.0", all("v=1.0" in x for x in assets["icon"]) and len(assets["icon"]) >= 3, assets["icon"])
        ver = await pg.evaluate("CONFIG.version")
        check("CONFIG.version = 1.0", ver == "1.0", ver)
        foot = await pg.inner_text(".foot-dim")
        check("푸터 v1.0 표기", "v1.0" in foot, foot)
        no_old = await pg.evaluate("document.documentElement.outerHTML.includes('20261214-32')")
        check("옛 버전 토큰(20261214-32) 없음", no_old is False, no_old)

        # ---------- 2. 상단 「내 뽑기」 메뉴 ----------
        tnav = await pg.evaluate("""() => {
            const n = document.querySelector('.tnav');
            const items = [...n.querySelectorAll('.tn')].map(e => e.textContent.trim());
            const tops = [...n.querySelectorAll('.tn')].map(e => Math.round(e.getBoundingClientRect().top));
            return {items, h: Math.round(n.getBoundingClientRect().height), tops,
                    sw: n.scrollWidth, cw: n.clientWidth};
        }""")
        check("상단 메뉴 4개(내 뽑기 포함)", len(tnav["items"]) == 4 and any("내 뽑기" in x for x in tnav["items"]), tnav["items"])
        check("상단 메뉴 한 줄(높이 33px·같은 top)", tnav["h"] <= 34 and len(set(tnav["tops"])) == 1, tnav)
        check("상단 메뉴 가로 넘침 없음", tnav["sw"] <= tnav["cw"] + 1, [tnav["sw"], tnav["cw"]])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-03-home-top.png"))

        # ---------- 3. 「내 뽑기」 → 저장된 결과 없음 → 조회(입력) 모달 ----------
        await pg.evaluate("localStorage.clear()")
        await pg.reload()
        await pg.wait_for_timeout(1900)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(300)
        await pg.click("#btnMyDraw")
        await pg.wait_for_timeout(500)
        check("내 뽑기(기록 없음) → 코드 입력 모달", await pg.is_visible("#codeModal"))
        t = await pg.inner_text("#codeTitle")
        check("조회 모드 제목 '내 뽑기 결과 확인'", "내 뽑기 결과 확인" in t, t)
        sub = await pg.inner_text("#codeSub")
        check("조회 모드 안내 문구", "당첨된 결과를 다시" in sub, sub)
        intro = await pg.inner_text("#codeIntro")
        check("조회 모드 안내 '언제든 다시 확인'", "언제든 다시 확인" in intro, intro)
        vtx = await pg.inner_text("#btnVerifyTx")
        check("조회 모드 버튼 '내 결과 확인하기'", "내 결과 확인하기" in vtx, vtx)
        addvis = await pg.is_visible("#btnAddCode")
        check("조회 모드에서는 '코드 추가' 숨김", addvis is False, addvis)
        tip = await pg.inner_text("#codeGateTip")
        check("조회 모드 '코드를 꼭 보관해 주세요'", "보관" in tip, tip)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-04-lookup-modal.png"))

        # ---------- 4. 지우기(X) 전체 초기화 ----------
        await pg.click("#codeClose")
        await pg.wait_for_timeout(250)
        await pg.click("#btnHomeCode")
        await pg.wait_for_timeout(400)
        for _ in range(9):
            await tap(pg, "#btnAddCode")
            await pg.wait_for_timeout(30)
        n_fields = await pg.eval_on_selector_all("#codeFields input", "els => els.length")
        check("입력칸 10개", n_fields == 10, n_fields)
        await pg.evaluate("""() => {
            document.querySelectorAll('#codeFields input').forEach((inp, i) => {
                inp.value = 'POKO-AAAA-000' + i;
                inp.dispatchEvent(new Event('input', {bubbles: true}));
            });
        }""")
        await pg.wait_for_timeout(200)
        filled = await pg.eval_on_selector_all("#codeFields input", "els => els.filter(e=>e.value).length")
        check("10칸 모두 채움", filled == 10, filled)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-05-ten-filled.png"))
        await tap(pg, "#codeClear")
        await pg.wait_for_timeout(350)
        after = await pg.evaluate("""() => ({
            n: document.querySelectorAll('#codeFields input').length,
            v1: document.querySelector('#codeInput').value,
            vals: [...document.querySelectorAll('#codeFields input')].map(e => e.value),
            ct: document.querySelector('#addCodeCt').textContent.trim(),
            clearHidden: document.querySelector('#codeClear').hidden,
            addDisabled: document.querySelector('#btnAddCode').disabled,
            msgHidden: document.querySelector('#codeMsg').hidden,
            rows: document.querySelectorAll('#codeFields .field').length
        })""")
        check("지우기 → 입력칸 1개만 남음", after["n"] == 1 and after["rows"] == 1, after)
        check("지우기 → 모든 칸 빈 값", all(v == "" for v in after["vals"]), after["vals"])
        check("지우기 → '1 / 10' 표시", after["ct"] == "1 / 10", after["ct"])
        check("지우기 → X 숨김·코드 추가 활성", after["clearHidden"] and not after["addDisabled"], after)
        check("지우기 → 안내 문구 초기화", after["msgHidden"], after["msgHidden"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-06-cleared.png"))

        # ---------- 5. 입력칸 직접 붙여넣기 → 자동 분할 ----------
        res = await pg.evaluate("""(msg) => {
            const inp = document.querySelector('#codeInput');
            inp.focus();
            const dt = new DataTransfer();
            dt.setData('text/plain', msg);
            const ev = new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true});
            inp.dispatchEvent(ev);
            return ev.defaultPrevented;
        }""", PASTE_MSG)
        await pg.wait_for_timeout(350)
        splitted = await pg.eval_on_selector_all("#codeFields input", "els => els.map(e => e.value)")
        check("paste 이벤트 기본동작 차단", res is True, res)
        check("붙여넣기 → 3칸 자동 분할", len(splitted) == 3, splitted)
        check("붙여넣기 → 코드 정규화 추출",
              splitted == ["POKO-A1B2-C3D4", "POKO-E5F6-G7H8", "POKO-9J8K-7L6M"], splitted)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-07-paste-split.png"))

        # 떨어져 나온 3칸도 X 한 번에 다시 1칸
        await tap(pg, "#codeClear")
        await pg.wait_for_timeout(350)
        n2 = await pg.eval_on_selector_all("#codeFields input", "els => els.length")
        check("붙여넣은 뒤 지우기 → 1칸으로 복귀", n2 == 1, n2)

        # ---------- 6. 코드 확인 → 뽑기 → 결과 모달 ----------
        await pg.goto(url + "#code=POKO-UI01-0001")
        await pg.reload()
        await pg.wait_for_timeout(2800)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(2200)
        check("코드 확인 → 티켓 열림", await pg.is_visible("#stage"))
        tk = await pg.inner_text("#tkCode")
        check("티켓 카드에 코드 표시", "POKO-UI01-0001" in tk, tk)

        await tap(pg, "#agreeBox .agree-mark")
        await pg.wait_for_timeout(200)
        await pg.click("#numgrid .n:not(.taken)")
        await pg.wait_for_timeout(300)
        await pg.click("#btnDraw")
        await pg.wait_for_timeout(2800)
        check("결과 모달 열림", await pg.is_visible("#resultModal"))
        keep = await pg.inner_text("#resKeep") if await pg.is_visible("#resKeep") else ""
        check("결과 모달 '코드 꼭 보관' 안내", "보관" in keep, keep)
        saved = await pg.evaluate("JSON.parse(localStorage.getItem('kujicode.results.v1') || '[]')")
        check("당첨 결과 로컬 저장(kujicode.results.v1)", len(saved) >= 1, saved[:1])
        check("저장된 기록에 코드·상품명",
              bool(saved and saved[-1].get("code") and saved[-1].get("prize_name")),
              saved[-1] if saved else "")
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-08-result.png"))

        # ---------- 7. 사용 완료 티켓 → [다음 코드 입력하고 뽑기] ----------
        await pg.click("#btnHome")
        await pg.wait_for_timeout(700)
        used_btn = await pg.is_visible("#btnNextCode")
        check("사용 완료 화면 [다음 코드 입력하고 뽑기]", used_btn)
        if used_btn:
            bt = await pg.inner_text("#btnNextCode")
            check("버튼 문구", "다음 코드 입력하고 뽑기" in bt, bt)
            await pg.evaluate("document.querySelector('#btnNextCode').scrollIntoView({block:'center'})")
            await pg.wait_for_timeout(250)
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-09-used-next.png"), full_page=True)
            await tap(pg, "#btnNextCode")
            await pg.wait_for_timeout(600)
            check("다음 코드 → 입력 모달 열림", await pg.is_visible("#codeModal"))
            st = await pg.evaluate("""() => ({
                n: document.querySelectorAll('#codeFields input').length,
                vals: [...document.querySelectorAll('#codeFields input')].map(e=>e.value),
                title: document.querySelector('#codeTitle').textContent.trim(),
                tx: document.querySelector('#btnVerifyTx').textContent.trim()
            })""")
            check("다음 코드 → 칸 비어 있음", st["n"] == 1 and all(v == "" for v in st["vals"]), st)
            check("다음 코드 → 기본(뽑기) 모드", "교환코드 입력" in st["title"] and "코드 확인하고" in st["tx"], st)
            await pg.click("#codeClose")
            await pg.wait_for_timeout(250)

        # ---------- 8. 「내 뽑기」 → 저장된 결과 바로 열기 ----------
        await pg.click("#btnBackHome")
        await pg.wait_for_timeout(900)
        check("홈으로 복귀", await pg.is_visible("#btnMyDraw"))
        await pg.click("#btnMyDraw")
        await pg.wait_for_timeout(800)
        check("내 뽑기 → 결과 모달 바로 열림", await pg.is_visible("#histModal"))
        hits = await pg.eval_on_selector_all("#histList .hit", "els => els.length")
        check("내 뽑기 결과 목록", hits >= 1, hits)
        hsub = await pg.inner_text("#histSub") if await pg.is_visible("#histSub") else ""
        check("결과 목록 부제(시리즈·코드)", "탄" in hsub and "CODE" in hsub, hsub)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-10-mydraw.png"))
        await pg.click("#histList .hit")
        await pg.wait_for_timeout(900)
        check("내 뽑기 → 결과 카드 재열람", await pg.is_visible("#resultModal"))
        if await pg.is_visible("#resultModal"):
            await pg.click("#btnHome")
            await pg.wait_for_timeout(300)

        # ---------- 9. 사용 완료 코드를 입력하면 바로 결과 ----------
        await pg.click("#btnHomeCode")
        await pg.wait_for_timeout(400)
        await pg.evaluate("""() => {
            localStorage.removeItem('kujicode.results.v1');   // 서버 기록 경로도 확인
            const inp = document.querySelector('#codeInput');
            inp.value = 'POKO-UI03-0003';
            inp.dispatchEvent(new Event('input', {bubbles: true}));
        }""")
        await pg.wait_for_timeout(200)
        await tap(pg, "#btnVerify")
        await pg.wait_for_timeout(1400)
        check("사용 완료 코드 확인 → 결과 모달", await pg.is_visible("#histModal"))
        hk = await pg.inner_text("#histModal")
        check("'코드를 꼭 보관' 안내(결과 목록)", "보관" in hk, hk.replace("\n", " ")[:100])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-11-used-code-history.png"))
        await pg.click("#histClose")
        await pg.wait_for_timeout(300)

        # ---------- 10. 약관·이용안내·FAQ 문구 ----------
        await pg.goto(url)
        await pg.wait_for_timeout(1800)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(300)
        await pg.click("[data-legal='guide']")
        await pg.wait_for_timeout(500)
        g = await pg.inner_text("#legalBody")
        check("이용안내 '결과 다시 보기'/내 뽑기", "결과 다시 보기" in g and "내 뽑기" in g)
        check("이용안내 '코드를 꼭 보관해 주세요'", "코드를 꼭 보관해 주세요" in g)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-12-guide.png"))
        await pg.click("#legalClose")
        await pg.wait_for_timeout(250)
        await pg.click("[data-legal='faq']")
        await pg.wait_for_timeout(450)
        f = await pg.inner_text("#legalBody")
        check("FAQ '뽑은 결과를 다시 볼 수 있나요'", "뽑은 결과를 다시 볼 수 있나요" in f)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-13-faq.png"))
        await pg.click("#legalClose")
        await pg.wait_for_timeout(250)

        # 홈 이용안내 아코디언에도 결과 다시보기
        acc = await pg.inner_text("#guideHome")
        check("홈 이용안내 '뽑은 결과를 다시 볼 수 있나요'", "뽑은 결과를 다시 볼 수 있나요" in acc)

        sw = await pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        check("가로 스크롤 없음(홈)", sw[0] <= sw[1] + 1, sw)

        await b.close()

    return report


def main():
    os.makedirs(OUT, exist_ok=True)
    before = db_draw_count()
    threading.Thread(target=serve, daemon=True).start()

    async def all_runs():
        return [await run(390, 844), await run(360, 640)]

    reports = asyncio.run(all_runs())
    ok = True
    for rep in reports:
        print(f"\n===== {rep['viewport']} =====")
        for c in rep["checks"]:
            print(("  PASS  " if c["ok"] else "  FAIL  ") + c["name"] + ("" if c["ok"] else f"  → {c['detail']}"))
            ok = ok and c["ok"]
        if rep["console"]:
            print("  콘솔 오류:", rep["console"])
        if rep["http_fail"]:
            print("  요청 실패:", rep["http_fail"])
    after = db_draw_count()
    if before is not None and after is not None:
        same = before == after
        print(f"\n실데이터 지킴이: ck_draws {before} → {after}", "OK" if same else "변경됨!")
        ok = ok and same
    print("\nUI RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
