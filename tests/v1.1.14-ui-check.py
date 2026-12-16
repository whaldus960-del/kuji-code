#!/usr/bin/env python3
"""포코코드 v1.1.14 — v1.2 구매동선 1차 개편 라이브 반영 검증 (로컬 정적 서버 → 실DB 읽기).

확인 항목
 · 버전: CONFIG.version 1.1.14 · index.html/manifest 의 ?v= 전부 1.1.14 (1.1.13 잔재 0)
 · 홈: 히어로 오픈 이벤트 배너(파스텔) 노출, 첫 진입 필독 모달 없음
 · 배너 클릭 → #eventModal 상세(증정 3줄·유의 3줄), X/닫기/시리즈 고르러 가기(스크롤) 동작
 · 시리즈 카드: v1.1.13 가격순 정렬 제거 → 원순서(1탄→2탄→3탄→4탄), 4탄에만 「입문추천」 배지,
   카드마다 「구매하기」 = 그 탄 스마트스토어 URL, 카드 몸통 클릭은 상세 이동
 · 코드 입력창: #codeIntro·#codeGateTip 제거, 시작 버튼은 유효 형식일 때만 활성, 하단 스마트스토어 링크
 · 필독 안내: 코드 버튼 첫 클릭 때 1회 → 확인하면 코드창이 이어서 열림, 이후 기기에서는 안 뜸
 · 동의 체크 2개: 둘 다 체크해야 「티켓 뜯기」 활성, 체크 완료 시 ck_track(agree) 1회
 · 상세 하단 바: 기본은 스마트스토어가 주 버튼(#code= 유입은 반대)
 · 390/360 가로 넘침 0 · 콘솔 오류 0 · 쓰기 RPC 0회(ck_track·ck_redeem 전부 네트워크에서 차단)

  python3 tests/v1.1.14-ui-check.py
  SHOT_DIR=... PORT=8974 python3 tests/v1.1.14-ui-check.py
"""
import asyncio, json, os, re, sys, threading, functools, http.server, socketserver, urllib.request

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
    os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.1.14"))
PORT = int(os.environ.get("PORT") or 8974)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)

BANNER_MAIN = "🎁 선착순 30명 전원 증정 (소진 시 종료)"
BANNER_SUB = "15,000원 이상 무료배송 (~12월 27일)"
EVENT_TITLE = "🎁 선착순 30명 전원 증정 (소진 시 종료)"
EXP_STORE = {"kyoto": "13949496477", "clinic": "13951581168",
             "enima": "13951565605", "usagi": "13950363070"}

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


REDEEM_OK = {"ok": True, "code": "POKO-KUJI-0001", "series_id": "usagi", "series_vol": 4,
             "series_short": "우사기천국", "tickets": 3, "used": 0, "left": 3,
             "expires_at": "2026-12-19T12:00:00+00:00", "series_remaining": 199,
             "queue": None, "queue_reason": None}


async def main():
    httpd = serve()
    url = f"http://127.0.0.1:{PORT}/"
    console_errors, http_errors, write_calls, read_calls, track_bodies = [], [], [], [], []

    # ---------- 정적 파일 버전 (서버 없이 바로) ----------
    idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    man = open(os.path.join(ROOT, "manifest.webmanifest"), encoding="utf-8").read()
    appjs = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
    ok("S1 CONFIG.version 1.1.14", re.search(r'version:\s*"1\.1\.14"', appjs) is not None)
    ok("S2 index.html ?v=1.1.14 · 1.1.13 잔재 0",
       "?v=1.1.14" in idx and "?v=1.1.13" not in idx, re.findall(r"\?v=1\.1\.1[0-9]", idx)[:3])
    ok("S3 manifest ?v=1.1.14 · 1.1.13 잔재 0",
       "?v=1.1.14" in man and "?v=1.1.13" not in man)
    ok("S4 코드 입력창 정리(옛 #codeIntro·#codeGateTip 삭제)",
       'id="codeIntro"' not in idx and 'id="codeGateTip"' not in idx)
    ok("S5 동의 체크박스 2개 분리", 'id="agreeChk"' in idx and 'id="agreeChk2"' in idx)
    ok("S6 '정품 미개봉' 문구(외관 검수 표현 제거)", "정품 미개봉 외관 검수" not in idx)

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

        redeem_mode = {"on": False}

        async def route(rt):
            req = rt.request
            m = re.search(r"/rest/v1/rpc/([a-z_]+)", req.url)
            name = m.group(1) if m else ""
            if name == "ck_track":
                write_calls.append(name)
                track_bodies.append(req.post_data or "")
                return await rt.fulfill(status=200, content_type="application/json", body="{}")
            if name == "ck_redeem":
                write_calls.append(name)
                if redeem_mode["on"]:
                    return await rt.fulfill(status=200, content_type="application/json",
                                            body=json.dumps(REDEEM_OK, ensure_ascii=False))
                return await rt.fulfill(status=200, content_type="application/json",
                                        body='{"ok":false,"reason":"blocked_in_test"}')
            if name in ("ck_draw", "ck_queue_join", "ck_queue_leave"):
                write_calls.append(name)
                return await rt.fulfill(status=200, content_type="application/json",
                                        body='{"ok":false,"reason":"blocked_in_test"}')
            if name:
                read_calls.append(name)
            return await rt.continue_()

        await ctx.route("**/rest/v1/rpc/*", route)

        # ---------- A. 홈 첫 진입 ----------
        await page.goto(url + "?utm_source=v114local", wait_until="networkidle")
        await page.wait_for_selector(".scard", timeout=15000)
        await page.wait_for_timeout(700)

        ok("A1 CONFIG.version = 1.1.14", (await page.evaluate("CONFIG.version")) == "1.1.14")
        # 상품 썸네일(assets/*.webp?v=20261214-25)은 콘텐츠 버전이라 앱 버전과 무관 — 제외
        srcs = await page.evaluate("""Array.from(document.querySelectorAll('link[href],script[src],img[src]'))
            .map(e=>e.getAttribute('href')||e.getAttribute('src'))
            .filter(v=>v&&v.includes('?v=')&&!v.startsWith('assets/'))""")
        ok("A2 앱 자산 ?v= 전부 1.1.14", len(srcs) >= 6 and all("?v=1.1.14" in s for s in srcs), srcs)
        body_txt = await page.inner_text("#scHome")
        ok("A3 첫 진입에 필독 모달 없음", await page.evaluate("document.querySelector('#noticeModal').hidden"))
        ok("A4 푸터에 버전 표기 없음(고객 화면 정리)", "v1.1.14" not in body_txt and "v1.1.13" not in body_txt)
        banner = await page.evaluate("""(() => { const b = document.querySelector('#eventBanner');
            const r = b.getBoundingClientRect();
            return { main: b.querySelector('.ev-main').textContent.trim(),
              sub: b.querySelector('.ev-sub').textContent.trim(),
              w: +r.width.toFixed(1), h: +r.height.toFixed(1), top: +r.top.toFixed(1),
              bg: getComputedStyle(b).backgroundImage,
              ovf: document.documentElement.scrollWidth - window.innerWidth }; })()""")
        ok("A5 히어로 오픈이벤트 배너 문구 = '선착순 30명 전원 증정 (소진 시 종료)'", banner["main"] == BANNER_MAIN, banner["main"])
        ok("A6 배너 부제 = '15,000원 이상 무료배송 (~12월 27일)'", banner["sub"] == BANNER_SUB, banner["sub"])
        ok("A7 배너 파스텔 그라데이션 · 390px 넘침 0", "gradient" in (banner["bg"] or "") and banner["ovf"] <= 0, banner)
        ok("A8 배너 높이 44px 이상(터치 영역)", banner["h"] >= 44, banner["h"])
        await page.screenshot(path=os.path.join(OUT, "01-home-banner-390x844.png"))

        # ---------- B. 배너 → 이벤트 상세 모달 ----------
        await page.click("#eventBanner")
        await page.wait_for_selector("#eventModal:not([hidden])", timeout=8000)
        await page.wait_for_timeout(600)
        ev = await page.evaluate("""(() => {
          const m = document.querySelector('#eventModal');
          const rows = Array.from(m.querySelectorAll('.event-rows li')).map(li => ({
            k: li.querySelector('.ev-k').innerText.trim(),
            b: li.querySelector('.ev-row-tx b').innerText.replace(/\\s+/g,' ').trim() }));
          const notes = Array.from(m.querySelectorAll('.event-notes li')).map(li => li.innerText.replace(/\\s+/g,' ').trim());
          const sh = m.querySelector('.event-sheet').getBoundingClientRect();
          return { title: m.querySelector('#eventTitle').innerText.replace(/\\s+/g,' ').trim(), rows, notes,
            inView: sh.top >= -1 && sh.bottom <= window.innerHeight + 1 && sh.width <= window.innerWidth + 1,
            ovf: document.documentElement.scrollWidth - window.innerWidth }; })()""")
        ok("B1 배너 클릭 → #eventModal 열림", True)
        ok("B2 모달 제목 = 배너 문구", ev["title"] == EVENT_TITLE, ev["title"])
        ok("B3 증정 3줄(1~3번째·4~30번째·15,000원 이상)",
           len(ev["rows"]) == 3 and ev["rows"][0]["k"] == "1~3번째 구매자"
           and ev["rows"][1]["k"] == "4~30번째 구매자" and "15,000원" in ev["rows"][2]["k"], ev["rows"])
        ok("B4 유의 3줄(결제순서·1인 1개·합배송)",
           len(ev["notes"]) == 3 and "결제 완료 순서" in ev["notes"][0] and "1인 1개" in ev["notes"][1]
           and "함께 발송" in ev["notes"][2], ev["notes"])
        ok("B5 모달이 화면 안 · 가로 넘침 0", ev["inView"] and ev["ovf"] <= 0, ev)
        await page.screenshot(path=os.path.join(OUT, "02-event-modal-390x844.png"))
        await page.click("#eventClose")
        await page.wait_for_timeout(400)
        ok("B6 X 닫기 동작", await page.evaluate("document.querySelector('#eventModal').hidden"))
        await page.click("#eventBanner")
        await page.wait_for_selector("#eventModal:not([hidden])")
        await page.wait_for_timeout(350)
        await page.click("#eventCta")
        await page.wait_for_timeout(1300)
        cta = await page.evaluate("""(() => ({ hidden: document.querySelector('#eventModal').hidden,
            secTop: Math.round(document.querySelector('#seriesSection').getBoundingClientRect().top),
            scrollY: Math.round(window.scrollY) }))()""")
        ok("B7 '시리즈 고르러 가기' → 닫히고 시리즈 선택으로 스크롤",
           cta["hidden"] and cta["scrollY"] > 200 and abs(cta["secTop"]) < 120, cta)
        await page.evaluate("window.scrollTo(0, 0)")
        await page.wait_for_timeout(300)

        # ---------- C. 시리즈 카드 = 원순서 · 입문추천 · 구매하기 ----------
        cards = await page.evaluate("""(() => Array.from(document.querySelectorAll('#seriesList .scard')).map(c => {
            const a = c.querySelector('.scbuy');
            return { sid: c.dataset.sid, tag: c.tagName, role: c.getAttribute('role'),
              vol: c.querySelector('.vol').textContent.trim(),
              badge: (c.querySelector('.recbadge') || {}).textContent ? c.querySelector('.recbadge').textContent.trim() : '',
              buy: a ? a.textContent.trim() : '', href: a ? a.getAttribute('href') : '',
              tgt: a ? a.getAttribute('target') : '',
              left: c.querySelector('.ga-v').innerText.trim(),
              ovf: document.documentElement.scrollWidth - window.innerWidth }; }))()""")
        ok("C1 카드 4장", len(cards) == 4, len(cards))
        ok("C2 원순서 복귀 = kyoto→clinic→enima→usagi (1·2·3·4탄)",
           [c["sid"] for c in cards] == ["kyoto", "clinic", "enima", "usagi"], [c["sid"] for c in cards])
        ok("C3 탄 표기 1탄·2탄·3탄·4탄", [c["vol"] for c in cards] == ["1탄", "2탄", "3탄", "4탄"], [c["vol"] for c in cards])
        ok("C4 「입문추천」 배지는 4탄(usagi)에만",
           [c["badge"] for c in cards] == ["", "", "", "입문추천"], [c["badge"] for c in cards])
        ok("C5 카드마다 「구매하기」 · 그 탄 스마트스토어 URL · 새 창",
           all(c["buy"] == "구매하기" and EXP_STORE[c["sid"]] in (c["href"] or "") and c["tgt"] == "_blank" for c in cards),
           [(c["sid"], c["buy"], c["href"]) for c in cards])
        ok("C6 카드 몸통은 div[role=button](안에 구매 링크)", all(c["tag"] == "DIV" and c["role"] == "button" for c in cards),
           [(c["tag"], c["role"]) for c in cards])
        ok("C7 카드 넘침 0", all(c["ovf"] <= 0 for c in cards))
        await page.evaluate("document.querySelector('#seriesList').scrollIntoView({block:'center'})")
        await page.wait_for_timeout(400)
        await page.screenshot(path=os.path.join(OUT, "03-series-cards-390x844.png"))

        # 구매하기는 상세로 가지 않는다(링크 전용) — 카드 몸통은 상세로
        await page.evaluate("document.querySelector('.scard .scbuy').click()")
        await page.wait_for_timeout(600)
        ok("C8 「구매하기」 클릭은 상세로 진입하지 않음", await page.evaluate("!document.querySelector('#scHome').hidden"))
        await page.evaluate("window.scrollTo(0,0)")
        await page.wait_for_timeout(200)

        # ---------- D. 필독 안내 = 코드 버튼 첫 클릭 1회 ----------
        await page.click("#btnHomeCode")
        await page.wait_for_selector("#noticeModal:not([hidden])", timeout=6000)
        await page.wait_for_timeout(400)
        nt = await page.evaluate("""(() => ({ title: document.querySelector('#noticeTitle').innerText.trim(),
            items: Array.from(document.querySelectorAll('#noticeBody .nt-list li')).map(li => li.innerText.replace(/\\s+/g,' ').trim()),
            line: (document.querySelector('#noticeBody .nt-line') || {}).innerText || '',
            more: (document.querySelector('#noticeMore') || {}).textContent,
            skip: !!document.querySelector('#noticeSkip'),
            code: document.querySelector('#codeModal').hidden }))()""")
        ok("D1 코드 버튼 첫 클릭 → 필독 안내가 먼저 뜸(코드창은 아직 닫힘)", nt["code"] and nt["title"] == "포코코드 이용 전 필독 안내", nt)
        ok("D2 안내 4줄로 축약", len(nt["items"]) == 4, nt["items"])
        ok("D3 '오늘 하루 보지 않기' 제거 · '자세히 보기'로 교체", (not nt["skip"]) and nt["more"] == "자세히 보기", nt["more"])
        await page.screenshot(path=os.path.join(OUT, "04-notice-first-code-click-390x844.png"))
        await page.click("#noticeOk")
        await page.wait_for_timeout(600)
        ok("D4 '확인' → 코드 입력창이 이어서 열림",
           await page.evaluate("document.querySelector('#noticeModal').hidden && !document.querySelector('#codeModal').hidden"))

        cm = await page.evaluate("""(() => { const m = document.querySelector('#codeModal');
            const more = document.querySelector('#stage #codeMore');
            const link = m.querySelector('#codeStoreLink');
            return { safe: (m.querySelector('#codeSafeTx') || {}).textContent || '',
              moreTags: more ? more.tagName : '', moreOpen: more ? more.open : null,
              moreRows: more ? more.querySelectorAll('.cm-row').length : 0,
              store: link ? link.innerText.replace(/\\s+/g,' ').trim() : '', href: link ? link.getAttribute('href') : '',
              verifyDisabled: m.querySelector('#btnVerify').disabled,
              moreInModal: !!m.querySelector('#codeMore'),
              intro: !!m.querySelector('#codeIntro'), gate: !!m.querySelector('#codeGateTip') }; })()""")
        ok("D5 코드창 안내 문구 통일(코드 확인만으로는 확정되지 않음)", "확정되지 않아요" in cm["safe"], cm["safe"])
        ok("D6 '꼭 확인해 주세요' 접힘 안내는 뽑기 직전(번호판 아래)로 이동 · 기본 접힘",
           cm["moreTags"] == "DETAILS" and cm["moreOpen"] is False and cm["moreRows"] == 4
           and cm["moreInModal"] is False, cm)
        ok("D7 코드 없을 때 스마트스토어 링크 = 4탄 상품", EXP_STORE["usagi"] in (cm["href"] or ""), cm["href"])
        ok("D8 옛 #codeIntro·#codeGateTip 없음", (not cm["intro"]) and (not cm["gate"]))
        ok("D9 코드 미입력 = 시작 버튼 비활성", cm["verifyDisabled"] is True)
        await page.screenshot(path=os.path.join(OUT, "05-code-modal-390x844.png"))

        await page.fill("#codeInput", "POKO")
        await page.wait_for_timeout(300)
        ok("D10 형식 미달이면 여전히 비활성", await page.evaluate("document.querySelector('#btnVerify').disabled"))
        await page.fill("#codeInput", "POKO-ABCD-1234")
        await page.wait_for_timeout(350)
        ok("D11 유효 형식(POKO-XXXX-XXXX)이면 활성", await page.evaluate("!document.querySelector('#btnVerify').disabled"))
        await page.fill("#codeInput", "")
        await page.wait_for_timeout(300)
        ok("D12 지우면 다시 비활성", await page.evaluate("document.querySelector('#btnVerify').disabled"))
        await page.click("#codeClose")
        await page.wait_for_timeout(300)

        # 새로고침(같은 기기) — 필독 안내는 다시 뜨지 않는다
        await page.reload(wait_until="networkidle")
        await page.wait_for_selector(".scard")
        await page.wait_for_timeout(500)
        ok("D13 같은 기기 재방문 = 필독 모달 안 뜸", await page.evaluate("document.querySelector('#noticeModal').hidden"))
        await page.click("#btnHomeCode")
        await page.wait_for_timeout(600)
        ok("D14 코드 버튼 → 안내 없이 코드 입력창 바로",
           await page.evaluate("document.querySelector('#noticeModal').hidden && !document.querySelector('#codeModal').hidden"))
        await page.click("#codeClose")
        await page.wait_for_timeout(250)

        # FAQ · 이용안내 배송비 = 오픈이벤트 병기 (홈 화면에서)
        faq = await page.evaluate("""(() => { const d = Array.from(document.querySelectorAll('#scHome .faq details'))
            .find(x => x.querySelector('summary').textContent.includes('배송비')); return d ? d.querySelector('p').textContent.replace(/\s+/g,' ').trim() : ''; })()""")
        ok("D15 FAQ 배송비 = 오픈이벤트(~12/27) 15,000원 무료 병기 + 12/28부터 기존 규칙",
           "15,000원 이상" in faq and "12월 27일" in faq and "50,000원 이상" in faq, faq[:80])

        # ---------- E. 동의 체크 2개 → 둘 다 체크해야 뜯기 ----------
        redeem_mode["on"] = True
        track_bodies.clear()
        await page.click("#btnHomeCode")
        await page.wait_for_timeout(400)
        await page.fill("#codeInput", "POKO-KUJI-0001")
        await page.wait_for_timeout(250)
        await page.click("#btnVerify")
        await page.wait_for_selector("#scDetail:not([hidden])", timeout=15000)
        await page.wait_for_selector("#agreeBox:not([hidden])", timeout=15000)
        await page.wait_for_timeout(800)
        ag = await page.evaluate("""(() => ({ n: document.querySelectorAll('#agreeBox .agree').length,
            note: !!document.querySelector('#agreeBox .agree-note'),
            t1: document.querySelector('#agree1Label .agree-tx b').innerText.replace(/\\s+/g,' ').trim(),
            t2: document.querySelector('#agree2Label .agree-tx b').innerText.replace(/\\s+/g,' ').trim(),
            disabled: document.querySelector('#btnDraw').disabled, sid: state.sid }))()""")
        ok("E1 코드 확인 → 4탄 상세 · 동의 박스 노출", ag["sid"] == "usagi", ag["sid"])
        ok("E2 동의 체크 항목 2개(만 19세·이용약관 / 랜덤 배정·취소 제한)", ag["n"] == 2 and ag["note"], ag)
        ok("E3 아무것도 체크 안 함 = 「티켓 뜯기」 비활성", ag["disabled"] is True)
        # 번호를 먼저 고른 상태에서 동의 2개를 켜야 버튼이 열린다
        await page.evaluate("document.querySelector('#numgrid .n:not(.taken)').click()")
        await page.wait_for_timeout(700)
        pick = await page.evaluate("""({ pick: state.pick, tx: document.querySelector('#btnDrawTx').textContent.trim(),
            disabled: document.querySelector('#btnDraw').disabled })""")
        ok("E3b 번호 선택 + 동의 전 = '동의 후 뜯을 수 있어요' · 비활성",
           pick["tx"] == "동의 후 뜯을 수 있어요" and pick["disabled"], pick)
        await page.screenshot(path=os.path.join(OUT, "06-detail-agree-2checks-390x844.png"))
        await page.click("#agree1Label")
        await page.wait_for_timeout(350)
        ok("E4 1개만 체크 = 여전히 비활성", await page.evaluate("document.querySelector('#btnDraw').disabled"))
        await page.click("#agree2Label")
        await page.wait_for_timeout(450)
        e5 = await page.evaluate("""({ on: !!state.agree, d1: !!state.agree1, d2: !!state.agree2,
            disabled: document.querySelector('#btnDraw').disabled, tx: document.querySelector('#btnDrawTx').textContent.trim(),
            c1: document.querySelector('#agreeChk').checked, c2: document.querySelector('#agreeChk2').checked })""")
        ok("E5 둘 다 체크 = 「티켓 뜯기」 활성", (not e5["disabled"]) and e5["on"] and e5["c1"] and e5["c2"], e5)
        await page.evaluate("document.querySelector('#agreeBox').scrollIntoView({block:'center'})")
        await page.wait_for_timeout(500)
        await page.screenshot(path=os.path.join(OUT, "06b-agree-both-checked-390x844.png"))
        agree_tracks = [t for t in track_bodies if '"p_event":"agree"' in t.replace(" ", "")]
        ok("E6 동의 완료 시 ck_track(agree) 1회 기록(차단된 가짜 응답)", len(agree_tracks) == 1, track_bodies[-3:])
        await page.click("#agree2Label")
        await page.wait_for_timeout(400)
        ok("E7 하나 해제 = 다시 비활성", await page.evaluate("document.querySelector('#btnDraw').disabled"))
        await page.click("#agree2Label")
        await page.wait_for_timeout(350)

        # ---------- F. 상세 하단 바 위계 (코드 확인 전 상세 = 기본) ----------
        await page.goto(url, wait_until="networkidle")
        await page.wait_for_selector(".scard")
        await page.wait_for_timeout(600)
        await page.evaluate("document.querySelector('#seriesList .scard').click()")
        await page.wait_for_selector("#scDetail:not([hidden])", timeout=15000)
        await page.wait_for_timeout(900)
        await page.evaluate("window.scrollTo(0, 0)")
        await page.wait_for_timeout(500)
        bar = await page.evaluate("""(() => {
          const d = document.querySelector('#dbar'), s = document.querySelector('#btnStore'), c = document.querySelector('#btnOpenCode');
          const rs = s.getBoundingClientRect(), rc = c.getBoundingClientRect();
          return { hidden: d.hidden, fromCode: d.classList.contains('from-code'),
            store: s.querySelector('span').textContent.trim(), code: c.innerText.replace(/\\s+/g,' ').trim(),
            wStore: +rs.width.toFixed(1), wCode: +rc.width.toFixed(1),
            bgStore: getComputedStyle(s).backgroundColor, bgCode: getComputedStyle(c).backgroundColor,
            fsStore: getComputedStyle(s).fontSize, fsCode: getComputedStyle(c).fontSize,
            ovf: document.documentElement.scrollWidth - window.innerWidth }; })()""")
        ok("F1 상세 하단 바 노출 · 기본은 스마트스토어가 주 버튼(채움·넓음)",
           (not bar["hidden"]) and (not bar["fromCode"]) and bar["wStore"] > bar["wCode"]
           and bar["bgStore"] != "rgba(0, 0, 0, 0)" and bar["bgCode"] == "rgb(255, 255, 255)", bar)
        ok("F2 버튼 라벨 = '스마트스토어에서 구매하기' / '코드 입력하고 뽑기'",
           bar["store"] == "스마트스토어에서 구매하기" and "코드 입력하고 뽑기" in bar["code"], bar)
        ok("F3 두 버튼이 한 줄에 들어감(넘침 0)", bar["ovf"] <= 0 and bar["wStore"] > 0 and bar["wCode"] > 0, bar)
        await page.screenshot(path=os.path.join(OUT, "07-detail-bottom-bar-390x844.png"))

        # ---------- G. #code= 딥링크 = 코드가 주 버튼 ----------
        ctx2 = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                   is_mobile=True, has_touch=True, timezone_id="Asia/Seoul", locale="ko-KR")
        pg2 = await ctx2.new_page()
        errs2 = []
        pg2.on("console", lambda m: errs2.append(m.text) if m.type == "error" else None)
        pg2.on("pageerror", lambda e: errs2.append(str(e)))
        async def route2(rt):
            """#code= 유입인데 코드 확인이 안 된 상태(차단) — 하단 바 위계만 본다."""
            req = rt.request
            m = re.search(r"/rest/v1/rpc/([a-z_]+)", req.url)
            name = m.group(1) if m else ""
            if name in ("ck_track", "ck_redeem", "ck_draw", "ck_queue_join", "ck_queue_leave"):
                return await rt.fulfill(status=200, content_type="application/json",
                                        body='{"ok":false,"reason":"blocked_in_test"}')
            return await rt.continue_()

        await ctx2.route("**/rest/v1/rpc/*", route2)
        await pg2.goto(url + "#code=POKO-KUJI-0001", wait_until="networkidle")
        await pg2.wait_for_selector("#scDetail:not([hidden])", timeout=15000)
        await pg2.wait_for_timeout(1600)
        ok("G0 #code= 유입은 필독 안내를 거치지 않음", await pg2.evaluate("document.querySelector('#noticeModal').hidden"))
        # 코드 확인이 막힌 경우 = 코드 입력 모달이 열린다 → 닫고 하단 바 확인
        await pg2.evaluate("(() => { const m = document.querySelector('#codeModal'); if (!m.hidden) document.querySelector('#codeClose').click(); })()")
        await pg2.wait_for_timeout(700)
        await pg2.evaluate("window.scrollTo(0, 0)")
        await pg2.wait_for_timeout(500)
        dl = await pg2.evaluate("""(() => { const d = document.querySelector('#dbar');
            const s = document.querySelector('#btnStore'), c = document.querySelector('#btnOpenCode');
            const rs = s.getBoundingClientRect(), rc = c.getBoundingClientRect();
            return { fromCode: d.classList.contains('from-code'), hidden: d.hidden,
              store: s.querySelector('span').textContent.trim(),
              notice: document.querySelector('#noticeModal').hidden,
              code: c.innerText.replace(/\\s+/g,' ').trim(),
              wStore: +rs.width.toFixed(1), wCode: +rc.width.toFixed(1),
              bgStore: getComputedStyle(s).backgroundColor, bgCode: getComputedStyle(c).backgroundColor,
              ovf: document.documentElement.scrollWidth - window.innerWidth,
              diag: { view: state.view, scDetailHidden: document.querySelector('#scDetail').hidden,
                stageHidden: document.querySelector('#stage').hidden, redeemed: !!state.redeemed,
                modals: Array.from(document.querySelectorAll('.modal:not([hidden])')).map(m => m.id),
                footTop: Math.round(document.querySelector('#scDetail .foot').getBoundingClientRect().top),
                vh: window.innerHeight, scrollY: Math.round(window.scrollY) } }; })()""")
        ok("G1 #code= 유입 = 하단 바 반전(코드가 주 버튼: 채움·넓음)",
           (not dl["hidden"]) and dl["fromCode"] and dl["wCode"] > dl["wStore"]
           and dl["bgCode"] != "rgb(255, 255, 255)" and dl["bgStore"] == "rgb(255, 255, 255)", dl)
        ok("G2 #code= 유입 라벨 = '스마트스토어 구매'(짧은 보조 라벨)", dl["store"] == "스마트스토어 구매", dl["store"])
        ok("G3 #code= 유입은 필독 안내를 거치지 않음", dl["notice"] is True)
        ok("G4 #code= 유입 콘솔 오류 0", len(errs2) == 0, errs2[:3])
        await pg2.screenshot(path=os.path.join(OUT, "08-deeplink-code-primary-390x844.png"))
        await ctx2.close()

        # ---------- H. 360px · 오류/쓰기 ----------
        await page.set_viewport_size({"width": 360, "height": 640})
        await page.wait_for_timeout(600)
        s360 = await page.evaluate("""(() => ({ ovf: document.documentElement.scrollWidth - window.innerWidth,
            bar: (() => { const d = document.querySelector('#dbar'); const a = document.querySelector('#btnStore').getBoundingClientRect();
              const b2 = document.querySelector('#btnOpenCode').getBoundingClientRect();
              return { w: Math.round(a.width + b2.width), fits: b2.right <= window.innerWidth + .5,
                wrap: document.querySelector('#btnStore span').scrollWidth > document.querySelector('#btnStore span').clientWidth + 1 }; })() }))()""")
        ok("H1 360px 가로 넘침 0", s360["ovf"] <= 0, s360)
        ok("H2 360px 하단 바 두 버튼 한 줄·라벨 줄바꿈 없음", s360["bar"]["fits"] and not s360["bar"]["wrap"], s360["bar"])
        await page.screenshot(path=os.path.join(OUT, "09-detail-360x640.png"))
        await page.evaluate("window.scrollTo(0, 0)")
        await page.wait_for_timeout(300)
        await page.screenshot(path=os.path.join(OUT, "10-detail-top-360x640.png"))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.wait_for_timeout(500)

        ok("H3 콘솔·페이지 오류 0", len(console_errors) == 0, console_errors[:3])
        ok("H4 HTTP 오류 0", len(http_errors) == 0, http_errors[:3])
        ok("H5 쓰기 RPC는 ck_track·ck_redeem(모두 네트워크에서 차단)뿐",
           set(write_calls) <= {"ck_track", "ck_redeem"}, sorted(set(write_calls)))
        ok("H6 읽기 RPC만 실서버 통과",
           set(read_calls) <= {"ck_series_list", "ck_public_lineup", "ck_ticket_map", "ck_recent_draws",
                               "ck_allocation", "ck_alloc_list", "ck_codes_exist"}, sorted(set(read_calls)))

        await b.close()
    httpd.shutdown()

    print("\n==== 읽기 RPC:", sorted(set(read_calls)), "| 쓰기 시도:", sorted(set(write_calls)))
    print(f"==== PASS {len(PASS)} · FAIL {len(FAIL)}")
    if FAIL:
        print("\n".join("  FAIL · " + f for f in FAIL))
        return 1
    print(f"==== 스크린샷: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
