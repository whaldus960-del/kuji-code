#!/usr/bin/env python3
"""v1.0.1 보안 테스트 — 관리자 PIN 실패 제한이 '접속 IP' 기준으로 동작하는지 확인한다.

  1) 같은 IP에서 p_client 를 매번 바꾸고 x-forwarded-for 앞값까지 바꿔 가며 8회 실패 → 9회째 차단
  2) 새 PIN(POKOCODE_ADMIN_PIN) 로그인 성공 · 옛 PIN 로그인 실패
  3) 테스트로 쌓인 실패 기록은 모두 지워 운영자 로그인에 영향을 주지 않는다

  PIN 값은 환경변수에서만 읽고 출력하지 않는다. 결과는 상태·이유만 출력한다.
"""
import json
import os
import random
import string
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../tools")
import _sqhelper  # noqa: E402

SB = "https://upkwqbooknasjqdjmjhb.supabase.co"
ANON = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InVwa3dxYm9va25hc2pxZGptamhiIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTU3OTkzMTIsImV4cCI6MjExMTM3NTMxMn0.-pjM_D-mCs7JP88f2v-diApkl33GMHErG6l4JGPu0zQ"
OLD_PIN = "choyeon-kuji-4Q7M"   # v1.0 이전 관리자 PIN (교체 대상 — 이제 거부되어야 한다)


def rpc(fn, args, extra_headers=None, timeout=25):
    hdr = {"apikey": ANON, "Authorization": "Bearer " + ANON, "Content-Type": "application/json"}
    if extra_headers:
        hdr.update(extra_headers)
    req = urllib.request.Request(SB + "/rest/v1/rpc/" + fn, data=json.dumps(args).encode(),
                                 headers=hdr, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode()
            return r.status, (json.loads(body) if body.strip() else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


def rand(n=18):
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(n))


def clean_fails():
    _sqhelper.sql("delete from ck_admin_fails")


def main():
    pin = os.environ.get("POKOCODE_ADMIN_PIN") or ""
    if not pin:
        print("PIN env missing")
        return 1
    ok = True

    clean_fails()

    print("== 1) 같은 IP · p_client·x-forwarded-for 앞값을 매번 바꾼 실패 9회 ==")
    results = []
    for i in range(1, 10):
        st, body = rpc("ck_admin_login", {"p_pin": "WRONG-" + rand(8), "p_client": "client-" + rand()},
                       {"x-forwarded-for": "203.0.113.%d" % (i + 10)})
        if isinstance(body, dict):
            reason = body.get("reason") or ("ok" if body.get("ok") else "?")
        else:
            reason = "http:%s too_many_attempts" % st if (isinstance(body, str) and "too_many_attempts" in body) else "http:%s" % st
        results.append((i, st, reason))
        print("  %d회: http %s · %s" % (i, st, reason))

    blocked = [r for r in results if "too_many_attempts" in str(r[2])]
    first_block = blocked[0][0] if blocked else None
    print("  → 차단 시작: %s회째 (기대: 9회째)" % first_block)
    ok = ok and first_block == 9

    print("== 2) 실패 기록 정리 후 새 PIN / 옛 PIN ==")
    clean_fails()
    st, body = rpc("ck_admin_login", {"p_pin": pin, "p_client": "test-new-" + rand()})
    print("  새 PIN: http %s · %s" % (st, json.dumps(body, ensure_ascii=False) if body is not None else "-"))
    ok = ok and st == 200 and isinstance(body, dict) and body.get("ok") is True

    clean_fails()
    st, body = rpc("ck_admin_login", {"p_pin": OLD_PIN, "p_client": "test-old-" + rand()})
    print("  옛 PIN: http %s · %s" % (st, json.dumps(body, ensure_ascii=False) if body is not None else "-"))
    ok = ok and st == 200 and isinstance(body, dict) and body.get("ok") is False and body.get("reason") == "bad_pin"

    print("== 3) 잔여 실패 기록 정리 ==")
    clean_fails()
    left = _sqhelper.sql("select count(*)::int as c, min(client) as sample from ck_admin_fails")
    row = left[0] if isinstance(left, list) and left else {}
    print("  ck_admin_fails 잔여:", row)
    ok = ok and row.get("c", 0) == 0

    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
