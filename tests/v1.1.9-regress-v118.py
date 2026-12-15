#!/usr/bin/env python3
"""포코코드 v1.1.9 회귀 — v1.1.8 의 '이미 사용한 코드 자동 제외' 동작이 그대로인지 확인.

v1.1.8-ui-check.py 의 기대 버전만 1.1.9 로 바꾼 사본입니다. v1.1.9 는 결과 모달의
CSS·문구만 고쳤으므로 아래 흐름은 전부 그대로여야 합니다.

원본 설명 — 포코코드 v1.1.8 — 여러 코드 중 '이미 사용한 코드'가 섞였을 때 자동 제외 검증.

수정 배경(2026-12-15 요청): 10개 코드를 한 번에 넣었는데 그중 1개가 이미 사용된 코드면
  verifyCode() 가 그 자리에서 openHistoryFor() 를 띄우고 return false 로 전체를 멈춰
  나머지 9개 코드를 확인하지 않고 번호판도 열리지 않던 버그.

검증 (390×844 · 360×640 · 390×660 카톡 인앱)
  A) 버전: CONFIG.version 1.1.9 · 자산 ?v=1.1.9 · 푸터 v1.1.9 · 옛 토큰 ?v=1.1.8 없음
  B) 10개 중 3번째가 사용 완료 → **번호판이 열린다**.
     입력칸 = 사용 완료 코드를 뺀 9개 · state.redeemed.left 9 · codesConfirmed() true ·
     #codeMsg '이미 사용한 코드 1개는 제외하고 남은 9개로 코드를 확인했어요.' ·
     토스트 '이미 사용한 코드 1개는 빼고 9개 코드로 확인했어요' · 번호 선택 → 뽑기 버튼 활성 ·
     used.v2 에는 사용 완료 코드만 기록 · 결과 모달은 열리지 않는다
  C) 입력한 코드가 **전부** 사용 완료 + 결과 기록 있음 → 예전처럼 당첨 결과 다시 보기
  D) 전부 사용 완료 + 결과 기록 없음 → '이미 뽑기가 완료된 코드예요' 안내 + 결과 확인 버튼
  E) 코드 1개만 넣고 그 코드가 사용 완료 → 기존 동작 그대로(결과 다시 보기)
  F) 코드 1개만 넣고 미사용 → 기존 동작 그대로(번호판 열림, 제외 문구 없음)
  G) 다른 시리즈 코드를 섞으면 지금처럼 막고 안내(회귀)
  H) 정상 10개 → '10개 코드 · 총 10회 확인 완료'
  I) 11px 미만 텍스트 0 · 가로 넘침 0 · 콘솔·HTTP 오류 0 · 실제 쓰기 요청 0회

ck_redeem / ck_draw / ck_code_results / ck_queue_status 는 네트워크 단계에서 가짜 응답으로
바꾼다 — 실DB·재고·당첨 기록을 만들지 않는다. 나머지 RPC 는 공개 데이터 읽기만 그대로 통과.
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
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.1.9-regress"))
PORT = int(os.environ.get("PORT") or 8960)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*",
        "content-type": "application/json"}

VER = "1.1.9"
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
KAKAO_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.5.5")
ANDROID_UA = ("Mozilla/5.0 (Linux; Android 14; SM-S911N) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0.0.0 Mobile Safari/537.36")

CODES = [f"POKO-TS18-{i:04d}" for i in range(1, 11)]
USED_3 = CODES[2]                      # 3번째 코드만 이미 사용 완료
OK_CODES = [c for c in CODES if c != USED_3]
CLINIC_CODE = "POKO-TC18-0001"         # 2탄(clinic) 코드 — 시리즈 혼합 회귀용

# 테스트가 바꿔 쓰는 가짜 서버 상태
MOCK = {"used": set(), "history": True}


def iso(seconds=72 * 3600):
    t = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return t.isoformat()


def fake_redeem(code):
    used = code in MOCK["used"]
    clinic = code == CLINIC_CODE
    return {
        "ok": True, "status": "ok", "protected": False, "code": code,
        "series_id": "clinic" if clinic else "kyoto",
        "series_vol": 2 if clinic else 1,
        "series_short": "아프지마! 치이카와 클리닉" if clinic else "모구모구 교토",
        "tickets": 1, "used": 1 if used else 0, "left": 0 if used else 1,
        "expires_at": iso(), "series_remaining": 97,
        "queue": None, "queue_reason": None, "queue_active": False,
    }


def fake_history(code):
    if not MOCK["history"]:
        return {"ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
                "series_short": "모구모구 교토", "drawn": []}
    return {
        "ok": True, "code": code, "series_id": "kyoto", "series_vol": 1,
        "series_short": "모구모구 교토",
        "drawn": [{"ticket_no": 12, "grade": "B", "prize_name": "마이코 마스코트 치이카와",
                   "img_url": "", "is_last": False, "drawn_at": iso(-3600)}],
    }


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


async def run(width, height, ua, tag, results, full=True):
    from playwright.async_api import async_playwright
    url = f"http://127.0.0.1:{PORT}/index.html"
    logs, bad, writes, rpc_log = [], [], [], []

    def check(name, ok, detail=""):
        results.append((tag, name, bool(ok), str(detail)))
        print(("  PASS " if ok else "  FAIL ") + f"[{tag}] {name}" + (f" :: {detail}" if detail else ""))

    async def tap(pg, sel):
        await pg.evaluate("(s)=>{const t=document.querySelector(s); if(t) t.scrollIntoView({block:'center',inline:'nearest'});}", sel)
        await pg.wait_for_timeout(120)
        await pg.click(sel)

    async def home(pg, clear_used=True):
        """홈으로 새로 열고 교환코드 입력 모달을 연다."""
        await pg.goto(url)
        await pg.wait_for_timeout(2000)
        if clear_used:
            await pg.evaluate("() => { localStorage.removeItem('kujicode.used.v2'); }")
            await pg.reload()
            await pg.wait_for_timeout(2000)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(450)
        if await pg.evaluate("() => state.view !== 'home'"):
            await pg.evaluate("() => goHome({ push: false })")
            await pg.wait_for_timeout(600)
        await tap(pg, "#btnHomeCode")
        await pg.wait_for_timeout(600)

    async def set_codes(pg, vals):
        await pg.evaluate("(v) => setCodeRows(v)", vals)
        await pg.wait_for_timeout(250)

    async def submit(pg):
        """코드 확인 제출 — 토스트는 2.6초 뒤 사라지므로 일찍 한 번 읽어 둔다."""
        await tap(pg, "#btnVerify")
        await pg.wait_for_timeout(1100)
        early = await pg.evaluate("""() => { const t = document.querySelector('#toast');
            return t && !t.hidden ? t.textContent.replace(/\\s+/g,' ').trim() : ''; }""")
        await pg.wait_for_timeout(1500)
        if await pg.is_visible("#noticeModal"):
            await pg.click("#noticeOk")
            await pg.wait_for_timeout(400)
        await pg.wait_for_timeout(900)
        return early

    async def snap(pg):
        return await pg.evaluate(r"""() => ({
            version: CONFIG.version,
            view: state.view,
            stage: !document.querySelector('#stage').hidden,
            redeemed: state.redeemed ? {
                left: state.redeemed.left, multi: state.redeemed.multi,
                codes: state.redeemed.codes, skipped: state.redeemed.skippedUsed || 0 } : null,
            vals: [...document.querySelectorAll('#codeFields input')].map(i => i.value),
            msg: document.querySelector('#codeMsg') && !document.querySelector('#codeMsg').hidden
                 ? document.querySelector('#codeMsg').innerText.replace(/\s+/g, ' ').trim() : '',
            msgCls: document.querySelector('#codeMsg').className,
            hist: !document.querySelector('#histModal').hidden,
            histSub: (document.querySelector('#histSub') || {}).textContent || '',
            histRows: document.querySelectorAll('#histList .hit').length,
            codeModal: !document.querySelector('#codeModal').hidden,
            toast: (() => { const t = document.querySelector('#toast');
                            return t && !t.hidden ? t.textContent.trim() : ''; })(),
            confirmed: typeof codesConfirmed === 'function' ? codesConfirmed() : null,
            used2: (() => { try { return JSON.parse(localStorage.getItem('kujicode.used.v2') || '[]'); }
                            catch (e) { return ['ERR']; } })()
        })""")

    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": width, "height": height},
                                  device_scale_factor=2, locale="ko-KR",
                                  timezone_id="Asia/Seoul", user_agent=ua)
        await ctx.add_init_script("""
            Object.defineProperty(navigator, 'clipboard', { value: {
              readText: async () => (window.__pasteText || ''),
              writeText: async () => {}
            }, configurable: true });
        """)
        pg = await ctx.new_page()
        pg.on("console", lambda m: logs.append(("console", m.text)) if m.type == "error" else None)
        pg.on("pageerror", lambda e: logs.append(("pageerror", str(e))))
        pg.on("response", lambda r: bad.append((r.status, r.url)) if r.status >= 400 else None)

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
            name = u.split("/rest/v1/rpc/")[-1].split("?")[0] if "/rest/v1/rpc/" in u else "?"
            rpc_log.append(name)
            if name == "ck_draw":
                await route.fulfill(status=200, headers=CORS, body=json.dumps(
                    {"ok": False, "reason": "test_never_draws"}))
            elif name == "ck_redeem":
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_redeem(code)))
            elif name == "ck_code_results":
                await route.fulfill(status=200, headers=CORS, body=json.dumps(fake_history(code)))
            elif name == "ck_queue_status" or name == "ck_queue_state":
                await route.fulfill(status=200, headers=CORS, body=json.dumps(
                    {"active": False, "remaining": 0, "joined": False, "turn": False, "ahead": 0,
                     "pos": 0, "waiting": 0, "expires_in": 0, "deadline": None, "turns": 0}))
            elif "/rest/v1/rpc/" in u:
                await route.continue_()           # 공개 데이터 읽기 RPC 만 그대로 통과
            else:
                if request.method != "GET":
                    writes.append(request.method + " " + u)
                await route.fulfill(status=200, headers=CORS, body="[]")

        await pg.route("**/rest/v1/**", route_rpc)

        # ---------- A) 버전 ----------
        MOCK["used"] = set()
        await home(pg)
        st = await snap(pg)
        check(f"CONFIG.version {VER}", st["version"] == VER, st["version"])
        assets = await pg.evaluate(
            "[...document.querySelectorAll('script[src],link[rel=stylesheet],link[rel*=icon],link[rel=preload]')]"
            ".map(e=>e.getAttribute('href')||e.getAttribute('src'))")
        check(f"자산 토큰 ?v={VER} 일관", all(f"v={VER}" in (a or "") for a in assets),
              [a for a in assets if f"v={VER}" not in (a or "")])
        foot = (await pg.inner_text("#scHome .foot-dim")).strip()
        check(f"푸터 표기 v{VER}", f"v{VER}" in foot, foot)
        old = await pg.evaluate("() => document.documentElement.outerHTML.includes('?v=1.1.8')")
        check("옛 토큰 ?v=1.1.8 없음", old is False, old)

        if not full:
            await b.close()
            return logs, bad, writes, rpc_log

        # ---------- B) 10개 중 3번째가 사용 완료 → 9개로 계속 ----------
        MOCK["used"] = {USED_3}
        MOCK["history"] = True
        await home(pg)
        # 실제 동선: [전체 메시지 붙여넣기]
        msg = ("[포코코드] 주문하신 실물 뽑기 교환코드 10개를 보내드립니다.\n\n"
               + "\n".join(f"{i+1}. {c}" for i, c in enumerate(CODES))
               + "\n\nhttps://code.pokokuji.kr 에서 [코드 입력하기] → [전체 메시지 붙여넣기]를 눌러 주세요.")
        await pg.evaluate("(t)=>{ window.__pasteText = t; }", msg)
        await tap(pg, "#btnPasteMsg")
        await pg.wait_for_timeout(500)
        st = await snap(pg)
        check("붙여넣기 10칸", st["vals"] == CODES, st["vals"])
        toast_txt = await submit(pg)
        st = await snap(pg)
        check("★ 사용 완료 1개 섞여도 번호판이 열린다", st["view"] == "detail" and st["stage"], (st["view"], st["stage"]))
        check("state.redeemed 남은 9회", st["redeemed"] and st["redeemed"]["left"] == 9, st["redeemed"])
        check("state.redeemed.multi 9", st["redeemed"] and st["redeemed"]["multi"] == 9, st["redeemed"])
        check("redeemed.codes = 사용 완료 코드 제외 9개",
              st["redeemed"] and st["redeemed"]["codes"] == OK_CODES, st["redeemed"] and st["redeemed"]["codes"])
        check("입력칸에서 사용 완료 코드 제외(9칸)", st["vals"] == OK_CODES, st["vals"])
        check("skippedUsed = 1", st["redeemed"] and st["redeemed"]["skipped"] == 1, st["redeemed"])
        check("★ #codeMsg '이미 사용한 코드 1개는 제외하고 남은 9개로 …'",
              "이미 사용한 코드 1개는 제외하고 남은 9개로 코드를 확인했어요." in st["msg"], st["msg"])
        check("#codeMsg 는 ok 다 (오류 아님)", "code-msg ok" in st["msgCls"], st["msgCls"])
        check("결과 모달이 끼어들지 않는다", st["hist"] is False, st["histSub"])
        check("토스트 '이미 사용한 코드 1개는 빼고 9개 코드로 확인했어요'",
              "이미 사용한 코드 1개는 빼고 9개 코드로 확인했어요" in toast_txt, toast_txt)
        check("used.v2 = [이미 사용한 코드] 만", st["used2"] == [USED_3], st["used2"])
        check("codesConfirmed() true (입력칸 = 확인한 코드)", st["confirmed"] is True, st["confirmed"])
        await pg.screenshot(path=os.path.join(OUT, f"after-skip-{tag}.png"), full_page=False)
        await pg.evaluate("() => { const m = document.querySelector('#numgrid'); if (m) m.scrollIntoView({block:'center'}); }")
        await pg.wait_for_timeout(300)
        if await pg.is_visible("#agreeBox .agree-mark"):
            await pg.click("#agreeBox .agree-mark")
            await pg.wait_for_timeout(250)
        await pg.click("#numgrid .n:not(.taken)")
        await pg.wait_for_timeout(400)
        drew = await pg.evaluate("() => ({disabled: document.querySelector('#btnDraw').disabled, left: state.redeemed && state.redeemed.left})")
        check("번호 선택 → 뽑기 버튼 활성(남은 9회)", drew["disabled"] is False and drew["left"] == 9, drew)
        await pg.screenshot(path=os.path.join(OUT, f"board-{tag}.png"))
        # 입력 모달을 다시 열면 같은 안내가 남아 있다 (renderCodeMsg 가 지우지 않음)
        await pg.evaluate("() => openCodeModal({})")
        await pg.wait_for_timeout(500)
        st = await snap(pg)
        check("입력 모달 다시 열어도 제외 안내 유지",
              "이미 사용한 코드 1개는 제외하고" in st["msg"], st["msg"])
        await pg.screenshot(path=os.path.join(OUT, f"code-msg-{tag}.png"))

        # ---------- C) 전부 사용 완료 + 결과 기록 있음 ----------
        MOCK["used"] = set(CODES)
        MOCK["history"] = True
        await home(pg)
        await set_codes(pg, CODES)
        await submit(pg)
        st = await snap(pg)
        check("전부 사용 완료 → 당첨 결과 다시 보기", st["hist"] and st["histRows"] >= 1, (st["hist"], st["histRows"]))
        check("전부 사용 완료 → 번호판 열지 않음", st["redeemed"] is None and st["view"] == "home", (st["redeemed"], st["view"]))
        check("전부 사용 완료 → used.v2 10개 기록", sorted(st["used2"]) == sorted(CODES), st["used2"])
        await pg.screenshot(path=os.path.join(OUT, f"all-used-history-{tag}.png"))

        # ---------- D) 전부 사용 완료 + 결과 기록 없음 ----------
        MOCK["used"] = set(CODES)
        MOCK["history"] = False
        await home(pg)
        await set_codes(pg, CODES)
        await submit(pg)
        st = await snap(pg)
        check("기록 없을 때 결과 모달 대신 안내", st["hist"] is False and st["codeModal"], (st["hist"], st["codeModal"]))
        check("'이미 뽑기가 완료된 코드예요' 안내 + 결과 확인 버튼",
              "이미 뽑기가 완료된 코드예요" in st["msg"] and "당첨 결과 확인" in st["msg"], st["msg"])
        check("기록 없을 때도 번호판 열지 않음", st["redeemed"] is None, st["redeemed"])
        await pg.screenshot(path=os.path.join(OUT, f"all-used-nohistory-{tag}.png"))

        # ---------- E) 코드 1개 · 사용 완료 (기존 동작) ----------
        MOCK["used"] = {CODES[0]}
        MOCK["history"] = True
        await home(pg)
        await set_codes(pg, [CODES[0]])
        await submit(pg)
        st = await snap(pg)
        check("한 개(사용 완료) → 결과 다시 보기(기존 동작)", st["hist"] and st["redeemed"] is None, (st["hist"], st["redeemed"]))
        check("한 개(사용 완료) → 제외 안내 없음", "제외하고" not in st["msg"], st["msg"])

        # ---------- F) 코드 1개 · 미사용 (기존 동작) ----------
        MOCK["used"] = set()
        await home(pg)
        await set_codes(pg, [CODES[0]])
        await submit(pg)
        st = await snap(pg)
        check("한 개(미사용) → 번호판 열림", st["redeemed"] and st["redeemed"]["left"] == 1 and st["view"] == "detail", st["redeemed"])
        check("한 개(미사용) → 제외 안내 없음", "제외하고" not in st["msg"], st["msg"])
        check("한 개(미사용) → 사용 완료로 기록하지 않음", st["used2"] == [], st["used2"])

        # ---------- G) 다른 시리즈 섞임 (회귀) ----------
        MOCK["used"] = set()
        await home(pg)
        await set_codes(pg, [CODES[0], CLINIC_CODE])
        await submit(pg)
        st = await snap(pg)
        check("다른 시리즈 섞이면 막고 안내(회귀)",
              "한 번에는 같은 시리즈 코드만" in st["msg"] and st["redeemed"] is None, st["msg"])
        await pg.screenshot(path=os.path.join(OUT, f"mixed-series-{tag}.png"))

        # ---------- H) 정상 10개 ----------
        MOCK["used"] = set()
        await home(pg)
        await set_codes(pg, CODES)
        toast_txt = await submit(pg)
        st = await snap(pg)
        check("정상 10개 → 남은 10회 · 번호판 열림",
              st["redeemed"] and st["redeemed"]["left"] == 10 and st["redeemed"]["multi"] == 10, st["redeemed"])
        check("정상 10개 → '10개 코드 · 총 10회 확인 완료' 토스트",
              "10개 코드 · 총 10회 확인 완료" in toast_txt, toast_txt)
        check("정상 10개 → 제외 안내 없음", "제외하고" not in st["msg"], st["msg"])
        await pg.screenshot(path=os.path.join(OUT, f"all-new-{tag}.png"))

        # ---------- I) 화면 회귀 ----------
        over = await pg.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 0.5")
        check("가로 넘침 0", not over, over)
        mf = await pg.evaluate(r"""() => {
          const vis = el => {
            if (!el || el.closest('[hidden]')) return false;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden' || Number(cs.opacity) === 0) return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          };
          const rows = [];
          for (const el of document.querySelectorAll('#scDetail *')) {
            if (!vis(el)) continue;
            let t = '';
            for (const n of el.childNodes) if (n.nodeType === 3) t += n.nodeValue;
            if (!t.trim()) continue;
            const fs = parseFloat(getComputedStyle(el).fontSize);
            /* .step.done i{font-size:0} 는 완료 단계 번호를 체크 표시로 바꾸는 장식이라 뺀다 */
            if (fs === 0) continue;
            rows.push({ fs, t: t.trim().slice(0, 20) });
          }
          return { total: rows.length, under11: rows.filter(r => r.fs < 10.99) };
        }""")
        check("11px 미만 텍스트 0", len(mf["under11"]) == 0, mf["under11"][:4])
        check("콘솔·페이지 오류 0", not logs, logs[:3])
        check("HTTP 4xx/5xx 0", not bad, bad[:3])
        check("실제 쓰기 요청 0회", not writes, writes[:3])
        await b.close()
    return logs, bad, writes, rpc_log


async def main():
    threading.Thread(target=serve, daemon=True).start()
    await wait_port()
    print("대상: 로컬 http://127.0.0.1:%d/index.html\n스크린샷: %s" % (PORT, OUT))
    results = []
    rpc_all, writes_all = set(), []
    for w, h, ua, tag, full in [(390, 844, IPHONE_UA, "390x844", True),
                                (360, 640, ANDROID_UA, "360x640", False),
                                (390, 660, KAKAO_UA, "390x660-kakao", False)]:
        _, _, writes, rpc = await run(w, h, ua, tag, results, full=full)
        rpc_all |= set(rpc)
        writes_all += writes
    passed = sum(1 for x in results if x[2])
    print("\n" + "=" * 62)
    print(f"결과: {passed}/{len(results)} PASS")
    for x in results:
        if not x[2]:
            print(f"  FAIL [{x[0]}] {x[1]} :: {x[3]}")
    print("RPC 가짜 응답:", sorted(rpc_all))
    print("실제 쓰기 시도:", writes_all or "0회")
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump({"passed": passed, "total": len(results),
                   "fail": [x for x in results if not x[2]],
                   "rpc": sorted(rpc_all), "writes": writes_all}, f, ensure_ascii=False, indent=1)
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
