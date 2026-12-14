#!/usr/bin/env python3
"""포코코드 1.0.2 — '확인만 한 코드가 사용 완료로 저장되던' 버그 회귀 검증 (390×844).

시나리오 (기획서 그대로)
  1) #code=POKO-TS01-0001 딥링크로 진입 → 자동 확인만 하고 뽑지는 않은 상태
     → localStorage kujicode.used.v2 에 그 코드가 들어가면 안 된다 (핵심 버그)
  2) [코드 입력하기] → [전체 메시지 붙여넣기] 로 POKO-TS01-0001~0010 (10개) 붙여넣기
     → CODE1 누락 없이 1~10칸에 10개 모두 들어간다
  3) CODE1 을 실제로 뽑기 완료(left=0)한 뒤 다시 10개를 붙여넣기
     → CODE1 은 빠지고 9개만 들어가며 "이미 사용한 코드 1개는 빼고 9개를 넣었어요."
  4) 입력칸에 이미 있는 코드만 겹칠 때는 "이미 입력된 코드 N개는 빼고" 로 구분해 안내
  5) 버전 토큰 1.0.2 (styles.css·app.js·아이콘·CONFIG.version·푸터)
  6) 콘솔·요청 오류 0건

ck_redeem / ck_draw 는 네트워크 단계에서 가짜 응답으로 바꾼다 — 실DB·재고·당첨 기록을 만들지 않는다.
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
OUT = os.path.abspath(os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.0.2"))
PORT = 8912
ROOT = BASE
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

CODES = [f"POKO-TS01-{i:04d}" for i in range(1, 11)]
FIRST = CODES[0]
MSG = ("[포코코드] 주문하신 실물 뽑기 교환코드 10개를 보내드립니다.\n\n"
       + "\n".join(f"{i+1}. {c}" for i, c in enumerate(CODES))
       + "\n\nhttps://code.pokokuji.kr 에서 [코드 입력하기] → [전체 메시지 붙여넣기]를 눌러 주세요.\n감사합니다.")
# CODE1(사용 완료)이 빠진 메시지 — '입력칸 중복'만 따로 확인할 때 쓴다
MSG_UNUSED = ("[포코코드] 교환코드 9개를 보내드립니다.\n\n"
              + "\n".join(f"{i+2}. {c}" for i, c in enumerate(CODES[1:]))
              + "\n\n[전체 메시지 붙여넣기]를 눌러 주세요.")


def iso(seconds):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return t.isoformat().replace("+00:00", "+00:00")


def fake_redeem(code):
    """left 는 서버가 준 남은 횟수. CODE1 만 1회짜리로 두고, 뽑으면 0이 된다."""
    left = 1
    return {"ok": True, "status": "ok", "protected": False, "code": code, "series_id": "kyoto",
            "series_vol": 1, "series_short": "모구모구 교토", "tickets": 1, "used": 0,
            "left": left, "expires_at": iso(72 * 3600), "series_remaining": 97,
            "queue": None, "queue_reason": None, "queue_active": False}


def fake_draw(code):
    """이 코드로 마지막 1회를 뽑은 응답 — 남은 횟수 0."""
    return {"ok": True, "draw_id": "00000000-0000-4000-8000-000000000000", "code": code,
            "series_id": "kyoto", "series_vol": 1, "series_short": "모구모구 교토",
            "ticket_no": 12, "ticket_total": 99, "grade": "B",
            "prize_name": "마이코 마스코트 치이카와", "name": "마이코 마스코트 치이카와",
            "img": "assets/ky-03-b-maiko-chiikawa.webp", "value_krw": 0,
            "series_remaining": 97, "queue": None, "bonus": None, "left": 0}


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


async def run(width, height, results):
    from playwright.async_api import async_playwright

    tag = f"{width}x{height}"
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, reqfail = [], []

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
            await pg.wait_for_timeout(500)

    async def paste_msg(pg, text):
        """[전체 메시지 붙여넣기] 버튼을 누른다 — 클립보드는 테스트용 텍스트로 바꿔 둔다."""
        await pg.evaluate("(t)=>{ window.__pasteText = t; }", text)
        await tap(pg, "#btnPasteMsg")
        await pg.wait_for_timeout(450)

    async def code_state(pg):
        return await pg.evaluate("""() => ({
            vals: [...document.querySelectorAll('#codeFields input')].map(i => i.value),
            msg: document.querySelector('#codeMsg').hidden ? '' : document.querySelector('#codeMsg').innerText.replace(/\\s+/g,' ').trim(),
            used2: (() => { try { return JSON.parse(localStorage.getItem('kujicode.used.v2') || '[]'); } catch(e) { return ['PARSE_ERR']; } })(),
            used1: (() => { try { return JSON.parse(localStorage.getItem('kujicode.used.v1') || '[]'); } catch(e) { return []; } })()
        })""")

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(
            viewport={"width": width, "height": height}, device_scale_factor=2,
            locale="ko-KR", timezone_id="Asia/Seoul",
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
            elif "ck_queue_status" in u:
                await route.fulfill(status=200, headers=CORS, body=json.dumps(
                    {"active": False, "remaining": 0, "joined": False, "turn": False, "ahead": 0,
                     "pos": 0, "waiting": 0, "expires_in": 0, "deadline": None, "turns": 0}))
            else:
                await route.continue_()

        await pg.route("**/rest/v1/rpc/**", route_rpc)

        # ---------- 0. 버전 토큰 ----------
        await pg.goto(url)
        await pg.wait_for_timeout(2200)
        await close_notice(pg)
        assets = await pg.evaluate("""() => ({
            css: [...document.querySelectorAll('link[rel=stylesheet]')].map(e => e.getAttribute('href')),
            js:  [...document.querySelectorAll('script[src]')].map(e => e.getAttribute('src')),
            icon:[...document.querySelectorAll('link[rel*=icon]')].map(e => e.getAttribute('href'))})""")
        check("styles.css?v=1.0.2", all("styles.css?v=1.0.2" in x for x in assets["css"]), assets["css"])
        check("app.js?v=1.0.2", all("app.js?v=1.0.2" in x for x in assets["js"]), assets["js"])
        check("아이콘 ?v=1.0.2", all("v=1.0.2" in x for x in assets["icon"]) and len(assets["icon"]) >= 3, assets["icon"])
        ver = await pg.evaluate("CONFIG.version")
        check("CONFIG.version = 1.0.2", ver == "1.0.2", ver)
        foot = await pg.inner_text(".foot-dim")
        check("푸터 v1.0.2 표기", "v1.0.2" in foot, foot)
        old = await pg.evaluate("document.documentElement.outerHTML.includes('?v=1.0.1')")
        check("옛 토큰 ?v=1.0.1 없음", old is False, old)
        key = await pg.evaluate("USED_CODES_KEY")
        check("localStorage 키 = kujicode.used.v2", key == "kujicode.used.v2", key)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-01-home.png"))

        # ---------- 1. 딥링크 자동 확인만(뽑기 X) → used.v2 에 저장되면 안 된다 ----------
        await pg.goto(url + "#code=" + FIRST)
        await pg.reload()
        await pg.wait_for_timeout(2600)
        await close_notice(pg)
        await pg.wait_for_timeout(2200)
        st = await pg.evaluate("""() => ({
            sid: state.sid, view: state.view,
            redeemed: state.redeemed && state.redeemed.left,
            stage: !document.querySelector('#stage').hidden
        })""")
        check("딥링크 자동 확인 성공(남은 1회)", st["redeemed"] == 1 and st["stage"], st)
        cs = await code_state(pg)
        check("[버그] 확인만 한 코드는 used.v2 에 없다", FIRST not in cs["used2"], cs["used2"])
        check("used.v2 는 비어 있다", cs["used2"] == [], cs["used2"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-02-deeplink-verified.png"), full_page=True)

        # ---------- 2. [코드 입력하기] → [전체 메시지 붙여넣기] 10개 ----------
        # 확인이 끝난 뒤에는 상세 하단 바 대신 홈의 [코드 입력하기]로 다시 연다 (실제 동선)
        await pg.evaluate("goHome({ push: false })")
        await pg.wait_for_timeout(700)
        await tap(pg, "#btnHomeCode")
        await pg.wait_for_timeout(600)
        if not await pg.is_visible("#codeModal"):
            await tap(pg, "#btnHomeCode")
            await pg.wait_for_timeout(600)
        # 지우기(X) 로 입력칸을 비운 뒤 붙여넣기 — 딥링크로 들어온 코드가 남아 있지 않게
        if await pg.is_visible("#codeClear"):
            await pg.click("#codeClear")
            await pg.wait_for_timeout(250)
        await paste_msg(pg, MSG)
        cs = await code_state(pg)
        check("10개 붙여넣기 → 10칸 모두 채워짐", len(cs["vals"]) == 10 and all(cs["vals"]), cs["vals"])
        check("CODE1(POKO-TS01-0001) 누락 없음", FIRST in cs["vals"], cs["vals"])
        check("CODE1~CODE10 순서 그대로", cs["vals"] == CODES, cs["vals"])
        check("안내 '교환코드 10개를 넣었어요'", "교환코드 10개" in cs["msg"], cs["msg"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-03-paste10.png"))

        # ---------- 3. CODE1 실제 뽑기 완료(left=0) → 그 뒤 붙여넣기는 9개 ----------
        # 확인 → 동의 → 번호 선택 → 뽑기 (입력한 10개 그대로 [코드 확인하고 뽑기 시작])
        await tap(pg, "#btnVerify")
        await pg.wait_for_timeout(2600)
        await close_notice(pg)
        await tap(pg, "#agreeBox .agree-mark")
        await pg.wait_for_timeout(250)
        await pg.click("#numgrid .n:not(.taken)")
        await pg.wait_for_timeout(300)
        drew = await pg.evaluate("""() => ({disabled: document.querySelector('#btnDraw').disabled,
                                           left: state.redeemed && state.redeemed.left})""")
        check("뽑기 버튼 활성(CODE1 남은 1회)", drew["disabled"] is False, drew)
        await tap(pg, "#btnDraw")
        await pg.wait_for_timeout(3200)
        cs = await code_state(pg)
        check("뽑기 완료 → used.v2 에 CODE1 기록", FIRST in cs["used2"], cs["used2"])
        check("used.v2 에는 뽑은 1개만", cs["used2"] == [FIRST], cs["used2"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-04-drawn.png"), full_page=True)

        # 결과 모달을 닫고 같은 메시지를 다시 붙여넣는다
        await pg.evaluate("closeResult && closeResult()")
        await pg.wait_for_timeout(500)
        await pg.goto(url)
        await pg.wait_for_timeout(2200)
        await close_notice(pg)
        await tap(pg, "#btnHomeCode")
        await pg.wait_for_timeout(500)
        if await pg.is_visible("#codeClear"):
            await pg.click("#codeClear")
            await pg.wait_for_timeout(250)
        used_after_reload = await pg.evaluate("usedCodes()")
        check("새로고침 후에도 used.v2 유지", used_after_reload == [FIRST], used_after_reload)
        await paste_msg(pg, MSG)
        cs = await code_state(pg)
        check("다시 붙여넣기 → CODE1 빠지고 9개", len(cs["vals"]) == 9 and FIRST not in cs["vals"], cs["vals"])
        check("들어간 9개 = CODE2~CODE10", cs["vals"] == CODES[1:], cs["vals"])
        check("안내 '이미 사용한 코드 1개는 빼고 9개를 넣었어요.'",
              "이미 사용한 코드 1개는 빼고 9개를 넣었어요." in cs["msg"], cs["msg"])
        check("안내에 뭉뚱그린 '이미 입력했거나 사용한' 없음", "이미 입력했거나" not in cs["msg"], cs["msg"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-05-paste-after-draw.png"))

        # ---------- 4. 입력칸 중복만 있을 때는 '이미 입력된 코드'로 구분 ----------
        await pg.evaluate("resetCodeInputs()")
        await pg.wait_for_timeout(200)
        await pg.evaluate("(c)=>{ document.querySelector('#codeInput').value = c; }", CODES[1])
        await pg.wait_for_timeout(200)
        await paste_msg(pg, MSG_UNUSED)
        cs = await code_state(pg)
        check("입력칸 중복만 → '이미 입력된 코드 1개는 빼고'",
              "이미 입력된 코드 1개는 빼고" in cs["msg"], cs["msg"])
        check("입력칸 중복만 → '이미 사용한' 문구 없음", "이미 사용한" not in cs["msg"], cs["msg"])
        check("입력칸 중복 케이스도 칸을 잃지 않음(9칸)", len(cs["vals"]) == 9 and cs["vals"][0] == CODES[1], cs["vals"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-06-dup-in-input.png"))

        # ---------- 4b. 둘 다 있을 때는 두 가지를 나눠 안내 ----------
        await pg.evaluate("resetCodeInputs()")
        await pg.wait_for_timeout(200)
        await pg.evaluate("(c)=>{ document.querySelector('#codeInput').value = c; }", CODES[1])
        await paste_msg(pg, MSG)
        cs = await code_state(pg)
        check("중복+사용 완료 함께 → 두 문구 모두",
              "이미 입력된 코드 1개" in cs["msg"] and "이미 사용한 코드 1개" in cs["msg"], cs["msg"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-07-both.png"))


        # ---------- 5. used 가 비어도 '내 뽑기'는 이 기기 기록으로 찾아간다 ----------
        await pg.evaluate("""() => {
            localStorage.removeItem('kujicode.used.v2');
            localStorage.setItem('kujicode.results.v1', JSON.stringify([{
                code: 'POKO-TS01-0003', series_id: 'kyoto', series_vol: 1,
                series_short: '모구모구 교토', ticket_no: 33, grade: 'B',
                prize_name: '마이코 마스코트 치이카와', img_url: '',
                is_last: false, drawn_at: new Date().toISOString()
            }]));
        }""")
        await pg.goto(url)
        await pg.wait_for_timeout(2200)
        await close_notice(pg)
        await tap(pg, "#btnMyDraw")
        await pg.wait_for_timeout(900)
        my = await pg.evaluate("""() => ({
            hist: !document.querySelector('#histModal').hidden,
            sub: (document.querySelector('#histSub') || {}).textContent || '',
            used2: (() => { try { return JSON.parse(localStorage.getItem('kujicode.used.v2') || '[]'); } catch(e) { return ['ERR']; } })(),
            codeModal: !document.querySelector('#codeModal').hidden
        })""")
        check("used.v2 비어도 '내 뽑기'가 기록으로 찾아감", my["hist"] and "POKO-TS01-0003" in my["sub"], my)
        check("내 뽑기 열람이 used.v2 를 오염시키지 않음", my["used2"] == [], my["used2"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-08-my-draw.png"))

        await b.close()

    errs = [x for x in logs if x[0] == "pageerror" or (x[0] == "console" and x[1] == "error")]
    check("콘솔·페이지 오류 0건", len(errs) == 0, errs[:3])
    real_fail = [r for r in reqfail if "ERR_ABORTED" not in str(r[1])]
    check("요청 실패 0건(탭 전환 중단 제외)", len(real_fail) == 0, real_fail[:3])
    return errs, reqfail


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
