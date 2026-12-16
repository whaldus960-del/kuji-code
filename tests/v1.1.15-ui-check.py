#!/usr/bin/env python3
"""포코코드 v1.1.15 — 이용안내·FAQ 옛 「현금 결제 유도」 문구 교체 스모크 검증.

확인 항목
 · 버전: CONFIG.version 1.1.15 · index.html/manifest 의 ?v= 전부 1.1.15 (1.1.14 잔재 0)
 · app.js·index.html 에 「현금」 0건
 · 이용안내(legal guide) 새 문구 = 「결제는 네이버 스마트스토어에서만 … 사기이니 주의」
 · FAQ 「회원가입이나 개인정보 입력이 필요한가요?」 새 문구 = 「이름·연락처·주소를 직접 입력받지 않아요 …」
 · 화면에서 실제로 보이는지(모달 렌더) · 콘솔 오류 0 · 가로 넘침 0

  python3 tests/v1.1.15-ui-check.py
  SHOT_DIR=... PORT=8976 python3 tests/v1.1.15-ui-check.py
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
OUT = os.environ.get("SHOT_DIR") or os.path.abspath(
    os.path.join(BASE, "..", "..", "downloads", "pokocode-v1.1.15"))
PORT = int(os.environ.get("PORT") or 8976)
ROOT = BASE
os.makedirs(OUT, exist_ok=True)

LEGAL_NEW = "결제는 네이버 스마트스토어에서만 진행돼요. 다른 링크로 결제를 요구받으시면 사기이니 주의해 주세요."
FAQ_NEW = ("아니요. 본 사이트는 교환코드 확인에만 사용되며, 이름·연락처·주소를 직접 입력받지 않아요. "
           "결제는 네이버 스마트스토어에서만 진행되고, 다른 링크로 결제를 요구받으시면 사기이니 주의해 주세요.")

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
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), lambda *a, **k: Handler(*a, directory=ROOT, **k))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


async def main():
    httpd = serve()
    url = f"http://127.0.0.1:{PORT}/"
    console_errors, http_errors = [], []

    idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    man = open(os.path.join(ROOT, "manifest.webmanifest"), encoding="utf-8").read()
    appjs = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()

    ok("S1 CONFIG.version 1.1.15", re.search(r'version:\s*"1\.1\.15"', appjs) is not None)
    ok("S2 index.html ?v=1.1.15 · 1.1.14 잔재 0",
       "?v=1.1.15" in idx and "?v=1.1.14" not in idx, re.findall(r"\?v=1\.1\.1[0-9]", idx)[:3])
    ok("S3 manifest ?v=1.1.15 · 1.1.14 잔재 0",
       "?v=1.1.15" in man and "?v=1.1.14" not in man)
    ok("S4 app.js·index.html 「현금」 0건", "현금" not in appjs and "현금" not in idx)
    ok("S5 app.js 새 이용안내 문구 포함", LEGAL_NEW in appjs.replace("<b>", "").replace("</b>", ""))
    ok("S6 app.js 새 FAQ 문구 포함", FAQ_NEW in appjs.replace("<b>", "").replace("</b>", ""))

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True, timezone_id="Asia/Seoul",
                                  locale="ko-KR",
                                  user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                                              "Mobile/15E148 Safari/604.1"))
        page = await ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: console_errors.append(str(e)))
        page.on("response", lambda r: http_errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)

        await page.goto(url, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(1200)
        v = await page.evaluate("() => (typeof CONFIG !== 'undefined' ? CONFIG.version : 'none')")
        ok("A1 라이브 화면 CONFIG.version 1.1.15", v == "1.1.15", v)

        # 이용안내
        await page.evaluate("() => document.querySelector('[data-legal=\"guide\"]').click()")
        await page.wait_for_selector("#legalModal:not([hidden])", timeout=8000)
        await page.wait_for_timeout(400)
        title = (await page.inner_text("#legalTitle")).strip()
        body = (await page.inner_text("#legalBody")).replace("\n", " ")
        body_flat = re.sub(r"\s+", " ", body)
        ok("B1 이용안내 모달 열림", title == "이용 안내", title)
        ok("B2 이용안내 새 문구 표시", "결제는 네이버 스마트스토어에서만 진행돼요" in body_flat, body_flat[:160])
        ok("B3 이용안내 「사기이니 주의」 표시", "다른 링크로 결제를 요구받으시면 사기이니 주의해 주세요" in body_flat)
        ok("B4 이용안내 「현금」 없음", "현금" not in body_flat)
        over = await page.evaluate("() => { const e=document.querySelector('#legalBody'); "
                                   "return e ? e.scrollWidth - e.clientWidth : -1 }")
        ok("B5 이용안내 가로 넘침 0", over <= 1, over)
        await page.screenshot(path=os.path.join(OUT, "v1.1.15-legal-guide-390.png"), full_page=False)

        # FAQ
        await page.evaluate("() => document.querySelector('#legalClose').click()")
        await page.wait_for_timeout(400)
        await page.evaluate("() => document.querySelector('[data-legal=\"faq\"]').click()")
        await page.wait_for_selector("#legalModal:not([hidden])", timeout=8000)
        await page.wait_for_timeout(400)
        title = (await page.inner_text("#legalTitle")).strip()
        body = re.sub(r"\s+", " ", (await page.inner_text("#legalBody")).replace("\n", " "))
        ok("C1 FAQ 모달 열림", "자주 묻는" in title, title)
        ok("C2 FAQ 질문 유지", "회원가입이나 개인정보 입력이 필요한가요" in body)
        ok("C3 FAQ 새 답변 표시", "이름·연락처·주소를 직접 입력받지 않아요" in body, body[:200])
        ok("C4 FAQ 새 결제 문구 표시",
           "결제는 네이버 스마트스토어에서만 진행되고, 다른 링크로 결제를 요구받으시면 사기이니 주의해 주세요" in body)
        ok("C5 FAQ 「현금」 없음", "현금" not in body)
        over = await page.evaluate("() => { const e=document.querySelector('#legalBody'); "
                                   "return e ? e.scrollWidth - e.clientWidth : -1 }")
        ok("C6 FAQ 가로 넘침 0", over <= 1, over)
        # FAQ 답변 아코디언 펼치고 촬영
        await page.evaluate("""() => { const hs=[...document.querySelectorAll('#legalBody .acc-h')];
            const h=hs.find(x=>x.textContent.includes('회원가입')); if(h){ h.click(); h.scrollIntoView({block:'start'}); } }""")
        await page.wait_for_timeout(600)
        open_body = re.sub(r"\s+", " ", await page.evaluate("""() => { const s=[...document.querySelectorAll('#legalBody .acc')]
            .find(x=>x.querySelector('.acc-h').textContent.includes('회원가입') && x.dataset.open==='1');
            return s ? s.querySelector('.acc-p').innerText : 'NOT-OPEN'; }"""))
        ok("C7 회원가입 아코디언 펼친 화면에 새 답변", "이름·연락처·주소를 직접 입력받지 않아요" in open_body, open_body[:160])
        await page.screenshot(path=os.path.join(OUT, "v1.1.15-faq-390.png"), full_page=False)

        ok("D1 콘솔 오류 0", len(console_errors) == 0, console_errors[:3])
        real_http = [e for e in http_errors if "favicon" not in e]
        ok("D2 HTTP 오류 0", len(real_http) == 0, real_http[:3])

        await b.close()
    httpd.shutdown()

    print(f"\n== {len(PASS)}/{len(PASS)+len(FAIL)} PASS ==")
    if FAIL:
        print("FAIL:")
        for f in FAIL:
            print(" -", f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
