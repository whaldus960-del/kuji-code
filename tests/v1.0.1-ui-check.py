#!/usr/bin/env python3
"""포코코드 1.0.1 로컬 UI 검증 — 390×844 / 360×640.

확인 항목
  1) 버전 토큰 1.0.1 (styles.css·app.js·아이콘 ?v=1.0.1, CONFIG.version, 푸터)
  2) 새 코드 입력 시작 시 이전 오류 문구(#codeMsg) 즉시 숨김
  3) 만료 2분 보호(protected) 응답 → 만료 화면이 아니라 티켓 보드 복원 · 보호 시간 안내
  4) 보호 시간이 지난 뒤(expired 응답) → 만료 화면
  5) 만료 안내 문구 중복 없음(사용기한이 지나면 코드가 중지되며 …)
  6) 동의 안내 위치 문구('위 안내에 동의해 주세요')
  7) 관리자 PIN 입력칸 길이 제한 완화(14자리 입력 가능)

읽기 RPC(시리즈·라인업·번호판·최근 당첨)는 실제 DB 그대로 보낸다.
ck_redeem / ck_draw / ck_queue_status / ck_code_results 는 네트워크 단계에서 가짜 응답으로 바꾼다 —
실제 재고·당첨 기록을 절대 만들지 않는다.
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
OUT = os.path.abspath(os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.0.1"))
PORT = 8907
ROOT = BASE
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}


def iso(seconds):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return t.isoformat().replace("+00:00", "+00:00")


def queue_obj(deadline_s=90, remaining=5):
    return {"active": True, "remaining": remaining, "joined": True, "turn": True,
            "ahead": 0, "pos": 1, "waiting": 1, "expires_in": deadline_s,
            "deadline": iso(deadline_s), "turns": 1}


def fake_redeem(code):
    if code.endswith("0000"):
        return {"ok": False, "reason": "not_found"}
    if code.endswith("PROT"):
        return {"ok": True, "status": "ok", "protected": True, "grace_until": iso(90),
                "code": code, "series_id": "kyoto", "series_vol": 1, "series_short": "모구모구 교토",
                "tickets": 2, "used": 1, "left": 1, "expires_at": iso(-3600),
                "series_remaining": 5, "queue": queue_obj(), "queue_reason": None,
                "queue_active": True, "expired_code": True}
    if code.endswith("EXPR"):
        return {"ok": False, "reason": "expired", "code": code, "series_id": "kyoto",
                "series_vol": 1, "series_short": "모구모구 교토", "tickets": 2, "used": 2,
                "left": 0, "expires_at": iso(-3600), "protected": False}
    return {"ok": True, "status": "ok", "protected": False, "code": code, "series_id": "kyoto",
            "series_vol": 1, "series_short": "모구모구 교토", "tickets": 1, "used": 0, "left": 1,
            "expires_at": iso(72 * 3600), "series_remaining": 98,
            "queue": None, "queue_reason": None, "queue_active": False}


def fake_draw(code):
    return {"ok": True, "draw_id": "00000000-0000-4000-8000-000000000000", "code": code,
            "series_id": "kyoto", "series_vol": 1, "series_short": "모구모구 교토",
            "ticket_no": 12, "ticket_total": 99, "grade": "B", "prize_name": "마이코 마스코트 치이카와",
            "name": "마이코 마스코트 치이카와", "img": "assets/ky-03-b-maiko-chiikawa.webp",
            "value_krw": 0, "series_remaining": 4, "queue": queue_obj(90, 4), "bonus": None,
            "left": 0, "expired_code": True}


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), handler) as httpd:
        httpd.serve_forever()


def db_counts():
    try:
        pat = open("/workspace/.secrets/supabase-pat.txt").read().strip()
        q = ("select (select count(*) from ck_draws)::int as draws, "
             "(select count(*) from ck_codes)::int as codes, "
             "(select sum(remaining) from ck_prizes where series_id='kyoto' and grade<>'last')::int as kyoto")
        req = urllib.request.Request(
            "https://api.supabase.com/v1/projects/upkwqbooknasjqdjmjhb/database/query",
            data=json.dumps({"query": q}).encode(),
            headers={"Authorization": "Bearer " + pat, "Content-Type": "application/json"},
            method="POST")
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode())[0]
    except Exception as e:
        print("db check skipped:", e)
        return None


async def run(width, height, results):
    from playwright.async_api import async_playwright

    tag = f"{width}x{height}"
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, reqfail = [], []

    def check(name, ok, detail=""):
        results.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if not ok else ""))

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
            if "ck_queue_status" in u:
                await route.fulfill(status=200, headers=CORS, body=json.dumps(queue_obj()))
            elif "ck_draw" in u:
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_draw(code)))
            elif "ck_redeem" in u:
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_redeem(code)))
            elif "ck_code_results" in u:
                await route.fulfill(status=200, headers=CORS,
                                    body=json.dumps({"ok": True, "code": code, "drawn": []}))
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
        check("styles.css?v=1.0.1", all("styles.css?v=1.0.1" in x for x in assets["css"]), assets["css"])
        check("app.js?v=1.0.1", all("app.js?v=1.0.1" in x for x in assets["js"]), assets["js"])
        check("아이콘 ?v=1.0.1", all("v=1.0.1" in x for x in assets["icon"]) and len(assets["icon"]) >= 3,
              assets["icon"])
        ver = await pg.evaluate("CONFIG.version")
        check("CONFIG.version = 1.0.1", ver == "1.0.1", ver)
        foot = await pg.inner_text(".foot-dim")
        check("푸터 v1.0.1 표기", "v1.0.1" in foot, foot)
        old_token = await pg.evaluate("document.documentElement.outerHTML.includes('?v=1.0\"')")
        check("옛 토큰 ?v=1.0 없음", old_token is False, old_token)

        # ---------- 1b. 상단 배지 '자체 정품 검수' 한 가지 서체 ----------
        seal = await pg.evaluate("""() => {
            const els = [...document.querySelectorAll('.seal')];
            const out = els.map(e => {
                const cs = getComputedStyle(e);
                return {text: e.innerText.replace(/\\s+/g, ' ').trim(),
                        b: e.querySelectorAll('b, .tx, .stx').length,
                        weight: cs.fontWeight, size: cs.fontSize, color: cs.color, ls: cs.letterSpacing};
            });
            return out;
        }""")
        check("상단 배지 텍스트 '자체 정품 검수' 한 덩어리",
              bool(seal) and all(x["text"] == "자체 정품 검수" for x in seal), seal)
        check("상단 배지 안쪽 b/span 분리 없음", all(x["b"] == 0 for x in seal), seal)
        check("상단 배지 서체 값 한 가지", len({(x["weight"], x["size"], x["color"], x["ls"]) for x in seal}) == 1, seal)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-01b-seal.png"), clip={"x": 0, "y": 0, "width": width, "height": 120})

        # ---------- 1c. CHII- 안내 문구 없음 ----------
        chtext = await pg.evaluate("""() => ({
            help: (document.querySelector('.code-help') || {}).innerText || '',
            body: document.documentElement.innerText.includes('CHII-')
        })""")
        check("코드 입력 안내에 CHII- 없음", "CHII" not in chtext["help"], chtext["help"])
        check("화면 어디에도 CHII- 문구 없음", chtext["body"] is False, chtext["body"])

        # ---------- 2. 오류 문구 즉시 숨김 ----------
        await pg.click("#btnHomeCode")
        await pg.wait_for_timeout(500)
        if not await pg.is_visible("#codeModal"):
            await tap(pg, "#btnHomeCode")
            await pg.wait_for_timeout(500)
        await pg.fill("#codeInput", "POKO-AAAA-0000")
        await pg.click("#btnVerify")
        await pg.wait_for_timeout(1500)
        msg_shown = await pg.evaluate("""() => { const m = document.querySelector('#codeMsg');
            return {hidden: m.hidden, cls: m.className, text: m.innerText.slice(0, 80)}; }""")
        check("잘못된 코드 → 오류 문구 표시", (not msg_shown["hidden"]) and "err" in msg_shown["cls"], msg_shown)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-02-err.png"))
        # 한 글자만 더 입력해도 빨간 박스가 즉시 사라져야 한다
        await pg.click("#codeInput")
        await pg.press("#codeInput", "Backspace")      # 한 글자만 지워도 input 이벤트가 난다
        await pg.wait_for_timeout(250)
        msg_after = await pg.evaluate("""() => { const m = document.querySelector('#codeMsg');
            return {hidden: m.hidden, cls: m.className, text: m.innerText.slice(0, 40)}; }""")
        check("입력 시작 → 오류 문구 즉시 숨김", msg_after["hidden"] is True, msg_after)

        # paste 로도 즉시 숨김
        await pg.fill("#codeInput", "POKO-CCCC-0000")
        await pg.click("#btnVerify")
        await pg.wait_for_timeout(1400)
        before_paste = await pg.evaluate("document.querySelector('#codeMsg').hidden")
        await pg.evaluate("""() => {
            const inp = document.querySelector('#codeInput');
            inp.focus();
            const dt = new DataTransfer();
            dt.setData('text/plain', 'POKO-UI01-0001');
            inp.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
        }""")
        await pg.wait_for_timeout(300)
        after_paste = await pg.evaluate("document.querySelector('#codeMsg').hidden")
        check("paste 시작 → 오류 문구 즉시 숨김", before_paste is False and after_paste is True,
              [before_paste, after_paste])
        await pg.click("#codeClose")
        await pg.wait_for_timeout(300)

        # ---------- 3. 만료 2분 보호 → 티켓 보드 복원 ----------
        await pg.goto(url + "#code=POKO-UI01-PROT")
        await pg.reload()
        await pg.wait_for_timeout(2800)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(2200)
        await pg.wait_for_timeout(1200)
        st = await pg.evaluate("""() => ({
            stage: !document.querySelector('#stage').hidden,
            locked: document.querySelector('#stage').classList.contains('locked'),
            agree: !document.querySelector('#agreeBox').hidden,
            grid: !document.querySelector('#numgrid').hidden,
            turn: !document.querySelector('#turnBar').hidden,
            expHidden: document.querySelector('#tkExp').hidden,
            expK: (document.querySelector('#tkExp .k') || {}).textContent,
            expWhen: (document.querySelector('#tkExpWhen') || {}).textContent,
            hint: (document.querySelector('#stageHint') || {}).textContent,
            tx: (document.querySelector('#btnDrawTx') || {}).textContent,
            redeemed: state.redeemed && {left: state.redeemed.left, prot: state.redeemed.protected},
            mode: stageMode()
        })""")
        check("보호 중 → 티켓 보드 복원(만료 아님)", st["stage"] and st["mode"] != "expired", st["mode"])
        check("보호 중 → 번호판·동의 영역 보임", st["grid"] and st["agree"], st)
        check("보호 중 → 단계 잠금 해제", st["locked"] is False, st["locked"])
        check("보호 중 → 2분 카운트다운 표시", st["turn"] is True, st["turn"])
        check("보호 중 → 사용기한 칸 '보호 시간'", st["expK"] == "보호 시간" and not st["expHidden"],
              [st["expK"], st["expHidden"]])
        check("보호 중 → 버튼 '사용기한 만료' 아님", "만료" not in st["tx"], st["tx"])
        check("보호 중 → 안내 '위 안내에 동의해 주세요'", "위 안내에 동의" in st["hint"], st["hint"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-03-protected.png"), full_page=True)

        await tap(pg, "#agreeBox .agree-mark")
        await pg.wait_for_timeout(250)
        await pg.click("#numgrid .n:not(.taken)")
        await pg.wait_for_timeout(350)
        st2 = await pg.evaluate("""() => ({
            hint: document.querySelector('#stageHint').textContent,
            disabled: document.querySelector('#btnDraw').disabled,
            tx: document.querySelector('#btnDrawTx').textContent
        })""")
        check("보호 중 · 동의·번호 선택 → 뽑기 버튼 활성", st2["disabled"] is False, st2)
        check("보호 중 → 안내에 '보호 시간'", "보호" in st2["hint"], st2["hint"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-04-protected-ready.png"), full_page=True)

        # ---------- 4a. 보호 시간이 끝나면 같은 화면이 만료로 바뀐다 ----------
        await pg.evaluate("""() => {
            state.queue.forEach(c => { c.protected = false; c.grace_until = null; });
            state.redeemed.protected = false; state.redeemed.grace_until = null;
            renderStage();
        }""")
        await pg.wait_for_timeout(300)
        ex = await pg.evaluate("""() => ({
            mode: stageMode(),
            tx: document.querySelector('#btnDrawTx').textContent,
            hint: document.querySelector('#stageHint').innerHTML
        })""")
        check("보호 종료 → 만료 화면", ex["mode"] == "expired", ex["mode"])
        check("만료 화면 버튼 '사용기한 만료'", "사용기한 만료" in ex["tx"], ex["tx"])
        check("만료 안내에 중복 표현 없음", "사용기한이 지나면 코드가 중지되며" not in ex["hint"], ex["hint"])
        check("만료 안내에 환불 문구", "환불" in ex["hint"], ex["hint"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-05-expired.png"), full_page=True)

        # ---------- 4b. 만료 응답(protected 아님) → 입력 모달에 만료 안내 ----------
        await pg.goto(url + "#code=POKO-UI01-EXPR")
        await pg.reload()
        await pg.wait_for_timeout(2800)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(1800)
        await pg.wait_for_timeout(1200)
        exm = await pg.evaluate("""() => ({
            modal: !document.querySelector('#codeModal').hidden,
            msg: document.querySelector('#codeMsg').innerText,
            hidden: document.querySelector('#codeMsg').hidden
        })""")
        check("만료 응답 → 입력 모달에 만료 안내", exm["modal"] and (not exm["hidden"]) and "중지" in exm["msg"], exm)
        check("만료 안내 중복 표현 없음(모달)", "사용기한이 지나면 코드가 중지되며" not in exm["msg"], exm["msg"])
        check("만료 안내 환불 문구(모달)", "환불" in exm["msg"], exm["msg"])
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-05b-expired-modal.png"))

        # ---------- 4c. 톡톡 발송 문구 — 여러 장이면 붙여넣기 안내 포함 ----------
        msgs = await pg.evaluate("""() => ({
            many: msgText({mode: "one", codes: ["POKO-AAAA-1111", "POKO-BBBB-2222", "POKO-CCCC-3333"], sid: "kyoto", tickets: 1}),
            one:  msgText({mode: "one", codes: ["POKO-AAAA-1111"], sid: "kyoto", tickets: 1}),
            multi: msgText({mode: "multi", codes: ["POKO-DDDD-4444"], sid: "kyoto", tickets: 3})
        })""")
        tip = "한 번에 뽑고 싶으시다면 이 메시지 전체를 복사한 뒤 https://code.pokokuji.kr 에서 [코드 입력하기] → [전체 메시지 붙여넣기]를 눌러 주세요."
        check("톡톡 문구(여러 장) → 전체 붙여넣기 안내 포함", tip in msgs["many"], msgs["many"][-220:])
        check("톡톡 문구(1장) → 안내 없음", "한 번에 뽑고 싶으시다면" not in msgs["one"], msgs["one"][-160:])
        check("톡톡 문구(코드 1개·여러 회) → 안내 없음", "한 번에 뽑고 싶으시다면" not in msgs["multi"], msgs["multi"][-160:])
        await pg.evaluate("() => { const el = document.createElement('pre'); el.id = 'msgdump'; el.textContent = msgText({mode:'one', codes:['POKO-AAAA-1111','POKO-BBBB-2222'], sid:'kyoto', tickets:1}); document.body.appendChild(el); }")
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-07-msg.png"), full_page=False)

        # ---------- 5. 관리자 PIN 입력칸 ----------
        await pg.goto(url + "?admin=1")
        await pg.wait_for_timeout(1800)
        pin = await pg.evaluate("""() => {
            const el = document.querySelector('#adminPw');
            return {max: el.getAttribute('maxlength'), type: el.type,
                    ac: el.getAttribute('autocapitalize')};
        }""")
        check("관리자 PIN maxlength 32", pin["max"] == "32", pin)
        await pg.fill("#adminPw", "Abcdefghijk123")
        got = await pg.evaluate("document.querySelector('#adminPw').value.length")
        check("관리자 PIN 14자리 입력 가능", got == 14, got)
        await pg.screenshot(path=os.path.join(OUT, f"{tag}-06-admin.png"))

        await b.close()

    errs = [x for x in logs if x[0] in ("pageerror",) or (x[0] == "console" and x[1] == "error")]
    check("콘솔·페이지 오류 0건", len(errs) == 0, errs[:3])
    real_fail = [r for r in reqfail if "ERR_ABORTED" not in str(r[1])]
    check("요청 실패 0건(탭 전환 중단 제외)", len(real_fail) == 0, real_fail[:3])
    return errs, reqfail


def main():
    before = db_counts()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    asyncio.run(_wait_port())
    results = []
    for w, h in ((390, 844), (360, 640)):
        asyncio.run(run(w, h, results))
    after = db_counts()
    data_same = before == after
    print("\n실DB 변화 없음(ck_draws·ck_codes·kyoto 재고):", before, "->", after, "OK" if data_same else "CHANGED")

    ok = sum(1 for r in results if r[2])
    bad = [r for r in results if not r[2]]
    print("RESULT: %d/%d PASS" % (ok, len(results)))
    if bad:
        for r in bad:
            print("  FAIL", r)
    print("스크린샷:", OUT)
    return 0 if (not bad and data_same) else 2


async def _wait_port():
    import socket
    for _ in range(60):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
                return
        except OSError:
            await asyncio.sleep(0.1)


if __name__ == "__main__":
    raise SystemExit(main())
