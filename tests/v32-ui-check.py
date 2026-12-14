#!/usr/bin/env python3
"""포코코드 v32 로컬 UI 검증 — 360×640 / 390×844 스샷 + 콘솔·HTTP 오류 + 플로우 확인.

· 로컬 정적 서버(127.0.0.1)로 work/kuji-code 를 띄우고 Playwright(Chromium)로 본다.
· 읽기 RPC(시리즈·라인업·번호판·최근 당첨)는 실제 DB로 그대로 보낸다.
· ck_redeem / ck_draw 는 네트워크 단계에서 가짜 응답으로 바꾼다 —
  실제 재고·당첨 기록을 절대 만들지 않기 위해서다. (서버 로직은 v32-test.sql 이 검증)
· 관리자 화면은 POKO_ADMIN_PIN 환경변수가 있을 때만 로그인해 찍는다(PIN 은 파일에 쓰지 않는다).
"""
import asyncio, json, os, sys, threading, functools, http.server, socketserver, datetime, urllib.request, urllib.error

# Chromium 이 요구하는 공유 라이브러리(작업공간에 받아 둔 deb 해제본)를 먼저 잡아 준다
if not os.environ.get("PW_LIBS_READY"):
    os.environ["LD_LIBRARY_PATH"] = ":".join(filter(None, [
        "/workspace/.locallibs", "/workspace/.libs/usr/lib/x86_64-linux-gnu",
        "/workspace/work/.pw-libs/so", os.environ.get("LD_LIBRARY_PATH", "")]))
    os.environ["PW_LIBS_READY"] = "1"
    if os.environ.get("_PW_REEXEC") != "1":
        os.environ["_PW_REEXEC"] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.abspath(os.path.join(BASE, "..", "..", "downloads", "pokocode-v32"))
PORT = 8899
ROOT = BASE
SB = "https://upkwqbooknasjqdjmjhb.supabase.co"
ANON = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InVwa3dxYm9v"
        "a25hc2pxZGptamhiIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTU3OTkzMTIsImV4cCI6MjExMTM3NTMxMn0."
        "-pjM_D-mCs7JP88f2v-diApkl33GMHErG6l4JGPu0zQ")
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}


def iso(seconds):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return t.isoformat().replace("+00:00", "+00:00")


def fake_redeem(code):
    """UI 검증용 코드 확인 응답 — 코드 끝자리로 시나리오를 나눈다."""
    if code.endswith("0004"):          # 만료된 코드(딥링크 진입 → 모달 자동 오픈)
        return {"ok": False, "reason": "expired", "code": code, "series_id": "kyoto",
                "series_vol": 1, "series_short": "모구모구 교토", "tickets": 3, "used": 1,
                "left": 2, "expires_at": iso(-3600), "protected": False}
    if code.endswith("0002"):          # 만료 직전 1순위 보호 시나리오
        return {"ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
                "series_short": "모구모구 교토", "tickets": 3, "used": 1, "left": 2,
                "expires_at": iso(7), "series_remaining": 98,
                "queue": None, "queue_reason": None, "queue_active": False}
    return {"ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
            "series_short": "모구모구 교토", "tickets": 1, "used": 0, "left": 1,
            "expires_at": iso(72 * 3600), "series_remaining": 98,
            "queue": None, "queue_reason": None, "queue_active": False}


def fake_results(code):
    return {"ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
            "series_short": "모구모구 교토", "tickets": 1, "used": 1, "left": 0,
            "drawn_count": 1,
            "drawn": [{"ticket_no": 17, "grade": "B", "prize_name": "마이코 마스코트 치이카와",
                       "img_url": "assets/ky-03-b-maiko-chiikawa.webp", "is_last": False,
                       "drawn_at": iso(-3600)}]}


def fake_expiring():
    """관리자 만료·환불 탭 표시 확인용 — 만료·미환불 코드 1건(환불 대상 2회)."""
    row = {"code": "POKO-TEST-EX01", "series_id": "kyoto", "series_vol": 1,
           "series_short": "모구모구 교토", "tickets": 3, "used": 1,
           "refundable_count": 2, "expires_at": iso(-3600), "buyer_name": "테스트",
           "shop_order_no": "TEST-0001", "created_at": iso(-4 * 86400),
           "refund_done": False, "refund_done_at": None}
    return {"ok": True, "soon": [], "expired_pending": [row], "refunded": [],
            "server_now": iso(0)}


def fake_draw(code):
    base = {"ok": True, "draw_id": "00000000-0000-4000-8000-000000000000",
            "code": code, "series_id": "kyoto", "series_vol": 1,
            "series_short": "모구모구 교토", "ticket_no": 12, "ticket_total": 99,
            "grade": "B", "prize_name": "마이코 마스코트 치이카와",
            "name": "마이코 마스코트 치이카와",
            "img": "assets/ky-03-b-maiko-chiikawa.webp", "value_krw": 0,
            "series_remaining": 98, "queue": None, "bonus": None}
    if code.endswith("0002"):
        base.update({"grade": "B", "name": "마이코 마스코트 치이카와",
                     "left": 2, "expired_code": True})
    else:
        base.update({"left": 0, "expired_code": False})
    return base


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
    except Exception as e:      # 지킴이가 없어도 UI 검증은 계속한다
        print("draw count check skipped:", e)
        return None


async def run(width, height, pin):
    from playwright.async_api import async_playwright

    tag = f"{width}x{height}"
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, reqfail = [], []
    report = {"viewport": tag, "checks": [], "console": logs, "http_fail": reqfail}

    def check(name, ok, detail=""):
        report["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)})

    async def tap(pg, sel):
        """sticky 헤더에 가리지 않게 요소를 화면 가운데로 옮긴 뒤 누른다."""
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
        pg.on("console", lambda m: logs.append(("console", m.type, m.text)) if m.type in ("error",) else None)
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
            elif "ck_admin_expiring" in u:
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_expiring()))
            else:
                await route.continue_()

        await pg.route("**/rest/v1/rpc/**", route_rpc)

        # ---------- 1. 홈 ----------
        await pg.goto(url)
        await pg.wait_for_timeout(2200)
        if await pg.is_visible("#noticeModal"):
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-00-notice.png"))
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(300)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-01-home.png"), full_page=True)
        cards = await pg.eval_on_selector_all(".scard", "els => els.length")
        check("홈 시리즈 카드 4장", cards == 4, cards)
        sw = await pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        check("가로 스크롤 없음(홈)", sw[0] <= sw[1] + 1, sw)

        # ---------- 2. 코드 입력 모달 ----------
        await pg.click("#btnHomeCode")
        await pg.wait_for_timeout(500)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-02-code-modal.png"))
        check("모달 열림", await pg.is_visible("#codeModal"))
        n_chk = await pg.eval_on_selector_all("#codeModal input[type=checkbox]", "els => els.length")
        check("입력 모달 엔 체크박스 없음(동의는 뽑기 직전 1곳)", n_chk == 0, n_chk)
        gate = await pg.eval_on_selector("#btnVerify", "e => ({disabled: e.disabled, bg: getComputedStyle(e).backgroundColor})")
        check("동의 전에도 코드 확인 버튼 열림", gate["disabled"] is False, gate)

        await tap(pg, "#codeMore summary")
        await pg.wait_for_timeout(300)
        await pg.evaluate("document.querySelector('#codeMore').scrollIntoView({block:'center'})")
        await pg.wait_for_timeout(200)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-03-code-accordion.png"))
        cm = await pg.eval_on_selector(".code-more .cm-row p",
                                       "e => ({fs: getComputedStyle(e).fontSize, lh: getComputedStyle(e).lineHeight})")
        check("아코디언 본문 ≥14px", float(cm["fs"].replace("px", "")) >= 14, cm)
        lh = float(cm["lh"].replace("px", "")) / float(cm["fs"].replace("px", ""))
        check("아코디언 행간 ≥1.5", lh >= 1.5, round(lh, 2))
        await tap(pg, "#codeMore summary")      # 다시 접기

        # 10칸 입력 → 스크롤해도 제목·닫기 고정
        for _ in range(9):
            await tap(pg, "#btnAddCode")
            await pg.wait_for_timeout(40)
        n_fields = await pg.eval_on_selector_all("#codeFields input", "els => els.length")
        check("입력칸 10개까지", n_fields == 10, n_fields)
        await pg.eval_on_selector("#codeModal .sheet", "e => { e.scrollTop = e.scrollHeight; }")
        await pg.wait_for_timeout(450)
        head = await pg.eval_on_selector("#codeTitle", "e => { const r = e.getBoundingClientRect(); return {top: Math.round(r.top), vis: r.bottom > 0 && r.top < window.innerHeight}; }")
        xbtn = await pg.eval_on_selector("#codeClose", "e => { const r = e.getBoundingClientRect(); return {top: Math.round(r.top), vis: r.bottom > 0 && r.top < window.innerHeight}; }")
        check("모달 상단 제목 고정(스크롤 후에도 보임)", head["vis"], head)
        check("닫기(X)도 고정", xbtn["vis"], xbtn)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-04-code-long.png"))
        check("입력 모달 가로 넘침 없음", (await pg.evaluate("[document.querySelector('#codeModal .sheet').scrollWidth, document.querySelector('#codeModal .sheet').clientWidth]"))[0]
              <= (await pg.evaluate("[document.querySelector('#codeModal .sheet').scrollWidth, document.querySelector('#codeModal .sheet').clientWidth]"))[1] + 1)

        # ---------- 3. 오류 문구 ----------
        await pg.reload()
        await pg.wait_for_timeout(1800)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(300)
        await pg.click("#btnHomeCode")
        await pg.wait_for_timeout(400)
        await pg.fill("#codeInput", "POKO-AAAA")
        await pg.wait_for_timeout(120)
        gate2 = await pg.eval_on_selector("#btnVerify", "e => e.disabled")
        check("동의 없이 바로 코드 확인 진행", gate2 is False, gate2)
        await tap(pg, "#btnVerify")
        await pg.wait_for_timeout(800)
        msg = await pg.eval_on_selector("#codeMsg", "e => ({fs: getComputedStyle(e).fontSize, txt: e.innerText, visible: !e.hidden})")
        check("오류 문구 노출", msg["visible"], msg["txt"][:60])
        check("오류 문구 ≥11px", float(msg["fs"].replace("px", "")) >= 11, msg["fs"])
        await pg.evaluate("document.querySelector('#codeMsg').scrollIntoView({block:'center'})")
        await pg.wait_for_timeout(200)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-05-code-error.png"))
        await pg.click("#codeClose")
        await pg.wait_for_timeout(200)

        # ---------- 4. #code= 딥링크 ----------
        await pg.goto(url + "#code=POKO-UI01-0001")
        await pg.reload()                    # 생생한 진입(부트스트랩이 다시 돈다)
        await pg.wait_for_timeout(2600)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(2400)
        href = pg.url
        check("#code= 딥링크: 주소에서 코드 제거", "#code=" not in href and "code=POKO" not in href, href)
        stage_open = await pg.is_visible("#stage")
        check("딥링크 코드 확인 후 티켓 열림", stage_open)
        tk = await pg.inner_text("#tkCode") if stage_open else "-"
        check("티켓 카드에 코드 표시", "POKO-UI01-0001" in tk, tk)
        tno = await pg.inner_text("#tkNo") if stage_open else "-"
        check("티켓 카드 회차 표기(1회차 / 1회)", "회차" in tno and "No." not in tno, tno)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-06-detail-stage.png"), full_page=True)

        # ---------- 4-1. 만료된 코드 딥링크 → 입력 모달 자동 오픈 ----------
        await pg.goto(url + "#code=POKO-UI04-0004")
        await pg.reload()
        await pg.wait_for_timeout(3000)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(2400)
        check("만료 딥링크 → 코드 입력 모달 자동 오픈", await pg.is_visible("#codeModal"))
        emsg = await pg.inner_text("#codeMsg") if await pg.is_visible("#codeMsg") else ""
        check("만료 딥링크 → 만료 안내 표시", "사용기한이 지나" in emsg, emsg.replace("\n", " ")[:80])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-06a-expired-deeplink.png"))
        await pg.click("#codeClose")
        await pg.wait_for_timeout(250)

        # ---------- 5. 옛 ?code= 링크 하위 호환 ----------
        await pg.goto(url + "?code=CHII-UI01-0001")
        await pg.wait_for_timeout(2600)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(2400)
        check("?code= 링크도 확인됨", await pg.is_visible("#stage"), pg.url)
        check("?code= 주소에서 제거", "code=" not in pg.url, pg.url)

        # ---------- 6. 전체 플로우: 동의 → 번호 선택 → 뽑기(가짜 응답) ----------
        agree_tx = await pg.inner_text("#agreeBox")
        check("뽑기 직전 동의 1곳 문구(만 19세·약관·확정/제한)",
              ("만 19세 이상" in agree_tx and "이용약관" in agree_tx and "단순 변심 취소" in agree_tx),
              agree_tx.replace("\n", " ")[:90])
        check("동의 문구에 '모든 회차에 적용'", "모든 회차에 적용" in agree_tx, agree_tx.replace("\n", " ")[:100])
        agree_h = await pg.eval_on_selector("#agreeBox", "e => Math.round(e.getBoundingClientRect().height)")
        check("동의 터치 영역 ≥44px", agree_h >= 44, agree_h)
        await tap(pg, "#agreeBox .agree-mark")
        await pg.wait_for_timeout(250)
        await pg.click("#numgrid .n:not(.taken)")
        await pg.wait_for_timeout(400)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-07-picked.png"), full_page=True)
        await pg.click("#btnDraw")
        await pg.wait_for_timeout(2800)
        res_vis = await pg.is_visible("#resultModal")
        check("결과 모달 열림", res_vis)
        if res_vis:
            grade = await pg.inner_text("#resGrade")
            name = await pg.inner_text("#resName")
            check("결과 카드 내용", bool(grade and name), f"{grade.strip()} / {name}")
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-08-result.png"))
            masked = await pg.evaluate("maskCode('POKO-7J9J-T6T3')")
            check("결과 이미지 코드 마스킹", masked == "POKO-7J9J-****", masked)
            stok = await pg.inner_text("#resStock") if await pg.is_visible("#resStock") else ""
            check("결과 모달 이 등급 잔여 한 줄", "잔여" in stok, stok[:60])
            save_cls = await pg.eval_on_selector("#btnSaveImg", "e => e.className")
            check("결과 이미지 저장이 주 버튼", "primary" in save_cls, save_cls)
            check("남은 횟수 0 → 다른 시리즈 보기",
                  (await pg.is_visible("#btnSeries")) and not (await pg.is_visible("#btnAgain")))
            await pg.click("#btnHome")
            await pg.wait_for_timeout(600)
            tx_after = await pg.inner_text("#btnDrawTx")
            exp_after = await pg.inner_text("#tkExp")
            check("다 쓴 코드 티켓 카드 '사용 완료'", "사용 완료" in exp_after and "남음" not in exp_after,
                  exp_after.replace("\n", " "))
            check("다 쓴 코드 버튼 문구", "사용 완료" in tx_after, tx_after)
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-08b-used-card.png"), full_page=True)

        # ---------- 7-1. 다 쓴 코드 붙여넣기 → 바로 '내 당첨 결과 보기' ----------
        ok_hist = await pg.evaluate(
            "async () => { rememberUsedCodes(['POKO-UI03-0003']); applyPastedCodes(['POKO-UI03-0003']); "
            "await new Promise(r => setTimeout(r, 900)); return !document.querySelector('#histModal').hidden; }")
        check("다 쓴 코드 붙여넣기 → 결과 다시 보기 열림", ok_hist)
        if ok_hist:
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-09a-history.png"))
            has_go = await pg.eval_on_selector_all("#histList .hit .hit-go", "els => els.length")
            check("다시 보기 목록 — 결과마다 재열람·저장 버튼", has_go >= 1, has_go)
            await pg.click("#histList .hit")
            await pg.wait_for_timeout(900)
            check("다시 보기 → 결과 모달 재열람", await pg.is_visible("#resultModal"))
            check("다시 보기 결과에서 이미지 저장 가능", await pg.is_visible("#btnSaveImg"))
            if await pg.is_visible("#resultModal"):
                await pg.screenshot(path=os.path.join(OUT, f"{tag}-09b-history-result.png"))
                await pg.click("#btnHome")
                await pg.wait_for_timeout(300)

        # ---------- 7. 만료 보호 뽑기 뒤 '한 번 더 뽑기' → 만료 차단 ----------
        await pg.goto(url + "#code=POKO-UI02-0002")
        await pg.wait_for_timeout(2600)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(2400)
        check("만료 임박 코드 티켓 열림", await pg.is_visible("#stage"))
        await tap(pg, "#agreeBox .agree-mark")
        await pg.wait_for_timeout(200)
        await pg.click("#numgrid .n:not(.taken)")
        await pg.wait_for_timeout(300)
        await pg.click("#btnDraw")
        await pg.wait_for_timeout(3000)
        after1 = await pg.is_visible("#resultModal")
        check("보호 뽑기 결과 열림", after1)
        again = await pg.is_visible("#btnAgain")
        check("'한 번 더 뽑기' 노출(남은 2회)", again)
        if again:
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-09-protected-result.png"))
            await pg.wait_for_timeout(6000)            # 사용기한(7초)이 지나게
            await pg.click("#btnAgain")
            await pg.wait_for_timeout(800)
            tx = await pg.inner_text("#btnDrawTx")
            hint = await pg.inner_text("#stageHint")
            check("만료 후 재시도 차단(버튼 문구)", "사용기한 만료" in tx, tx)
            check("만료 안내 문구 표시", ("환불" in hint), hint.replace("\n", " ")[:90])
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-10-expired-after-protect.png"), full_page=True)

        # ---------- 8. 약관·이용안내·FAQ 문구 ----------
        await pg.goto(url)
        await pg.wait_for_timeout(1800)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(300)
        await pg.click("#btnHomeCode")
        await pg.wait_for_timeout(400)
        intro = await pg.inner_text(".code-intro")
        check("입력칸 위 안내 한 줄", "상품 확인 코드(교환코드)를 입력해 주세요" in intro, intro)
        await pg.click("#codeClose")
        await pg.wait_for_timeout(200)
        await pg.click("[data-legal='terms']")
        await pg.wait_for_timeout(500)
        body = await pg.inner_text("#legalBody")
        check("약관: 운영정책상 만 19세", "운영정책상 만 19세 이상만 구매·이용" in body)
        check("약관: '결제하신 금액' 삭제", "결제하신 금액" not in body)
        check("약관: 발급 단위 문장", "구매 수량 1개당 상품 확인 코드 1개가 발송됩니다" in body)
        check("약관: 판매 가능 수량 10장 이하 기준", "판매 가능 수량" in body)
        check("약관: 무료배송 기준 배송비 문구", "무료배송 기준(50,000원) 미만" in body)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-11-terms.png"))
        await pg.click("#legalClose")
        await pg.wait_for_timeout(250)

        await pg.click("[data-legal='guide']")
        await pg.wait_for_timeout(450)
        guide = await pg.inner_text("#legalBody")
        check("이용안내: 개봉 영상 완화 문구", "영상이 없는 경우에도" in guide and "끊김 없는 개봉 영상" not in guide)
        check("이용안내: 전액 환불 문구", "배송비를 포함한 결제금액 전액을 환불" in guide)
        check("이용안내: 판매 가능 수량 기준", "판매 가능 수량" in guide)
        check("이용안내: 무료배송 기준 배송비 문구", "무료배송 기준(50,000원) 미만" in guide)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-12-guide.png"))
        await pg.click("#legalClose")
        await pg.wait_for_timeout(250)
        await pg.click("[data-legal='faq']")
        await pg.wait_for_timeout(450)
        faq = await pg.inner_text("#legalBody")
        check("FAQ: 미사용 회차 환불 문구", "미사용 회차" in faq)
        check("FAQ: 판매 가능 수량 기준", "판매 가능 수량" in faq)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-13-faq.png"))
        await pg.click("#legalClose")

        # ---------- 9. 안내문(필독) 7번 문구 ----------
        await pg.evaluate("localStorage.removeItem('kujicode.notice.skip.v1')")
        await pg.reload()
        await pg.wait_for_timeout(1500)
        if await pg.is_visible("#noticeModal"):
            nt = await pg.inner_text("#noticeBody")
            check("필독 안내: 판매 가능 수량 기준", "판매 가능 수량" in nt)
            check("필독 안내: '결제하신 금액' 삭제", "결제하신 금액" not in nt)
            await pg.screenshot(path=os.path.join(OUT, f"{tag}-14-notice.png"))
            await pg.click("#noticeOk")

        # ---------- 10. 관리자 ----------
        if pin:
            await pg.goto(url + "?admin=1")
            await pg.wait_for_timeout(1400)
            await pg.fill("#adminPw", pin)
            await pg.click("#btnGate")
            await pg.wait_for_timeout(2600)
            panel = await pg.is_visible("#adminPanel")
            check("관리자 로그인", panel)
            if panel:
                await pg.click(".atab[data-tab='expiry']")
                await pg.wait_for_timeout(1800)
                txt = await pg.inner_text("#panelExpiry")
                check("관리자: '실제 환불을 실행하지 않습니다' 안내", "실제 환불을 실행하지 않습니다" in txt)
                check("관리자: 네이버 재고 복구 수량 표시", "네이버 재고 +2" in txt, txt.replace('\n', ' ')[:140])
                check("관리자: 버튼 문구", "스마트스토어 환불 처리 완료 표시" in txt)
                await pg.screenshot(path=os.path.join(OUT, f"{tag}-15-admin-expiry.png"), full_page=True)

        await b.close()

    return report


async def desktop_check(pin):
    """PC 크롬(터치 없음) — 결과 이미지 저장이 공유 시트가 아니라 '파일 다운로드'로 가는지."""
    from playwright.async_api import async_playwright

    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, reqfail = [], []
    report = {"viewport": "desktop-1280x800", "checks": [], "console": logs, "http_fail": reqfail}

    def check(name, ok, detail=""):
        report["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)})

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True,
                                  locale="ko-KR", timezone_id="Asia/Seoul")
        pg = await ctx.new_page()
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))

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

        await pg.goto(url + "#code=POKO-UI01-0001")
        await pg.reload()
        await pg.wait_for_timeout(2600)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(2400)
        touch = await pg.evaluate("(navigator.maxTouchPoints || 0) > 0 && matchMedia('(pointer: coarse)').matches")
        check("PC는 터치 기기가 아님", touch is False, touch)
        await pg.evaluate("document.querySelector('#agreeBox .agree-mark').scrollIntoView({block:'center'})")
        await pg.click("#agreeBox .agree-mark")
        await pg.wait_for_timeout(250)
        await pg.click("#numgrid .n:not(.taken)")
        await pg.wait_for_timeout(300)
        await pg.click("#btnDraw")
        await pg.wait_for_timeout(3000)
        check("PC 결과 모달", await pg.is_visible("#resultModal"))
        try:
            async with pg.expect_download(timeout=15000) as dl_info:
                await pg.click("#btnSaveImg")
            dl = await dl_info.value
            check("PC 저장 = 파일 다운로드", True, dl.suggested_filename)
            await pg.screenshot(path=os.path.join(OUT, "desktop-16-save.png"))
        except Exception as e:
            check("PC 저장 = 파일 다운로드", False, str(e)[:120])
        await b.close()
    return report


def main():
    os.makedirs(OUT, exist_ok=True)
    pin = os.environ.get("POKO_ADMIN_PIN", "").strip()
    before = db_draw_count()
    threading.Thread(target=serve, daemon=True).start()

    async def all_runs():
        out = []
        for w, h in ((360, 640), (390, 844)):
            out.append(await run(w, h, pin))
        out.append(await desktop_check(pin))
        return out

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
