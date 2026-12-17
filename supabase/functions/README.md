# 포코코드 주문 자동화 — Edge Functions (4~6단계)

2026-12-17 · 저장소 `kuji-code` · 대상 프로젝트 `upkwqbooknasjqdjmjhb` (서울)

> ⚠️ 이 폴더의 코드는 **로컬 파일 작성만** 한 상태다. 배포·시크릿 등록·라이브 DB 적용은
>    별도 승인 후 진행한다. 값(키·비밀번호)은 저장소·채팅에 절대 적지 않는다.

## 구성

| 경로 | 단계 | 하는 일 |
|---|---|---|
| `solapi-webhook/index.ts` | 4 | 솔라피 Outgoing Webhook 수신 → 검증 → 멱등 기록 → `ck_order_upsert` / `ck_order_issue` / `ck_order_cancel` / `ck_order_mark` 호출. **발송은 하지 않는다.** |
| `_shared/solapi-adapter.ts` | 4 | ★ 웹훅 검증(헤더·서명)과 payload 필드 매핑을 모아 둔 **어댑터**. 솔라피 답변이 오면 이 파일만 고치면 된다. |
| `_shared/solapi.ts` | 5 | 솔라피 메시지 발송 모듈 — **네이버 스마트알림(NSA) 단독**, `disableSms:true` 고정, 문자 대체발송 없음. HMAC-SHA256 `Authorization` 헤더. |
| `_shared/message.ts` | 5 | NSA 템플릿 변수·버튼 조립. 템플릿 변수명표(`NSA_VAR_KEYS`)를 한 곳에 모았다. 제약(1,000자·`/` 불가·버튼 1개) 주석 포함. |
| `_shared/phone.ts` | 5 | 수신번호 AES-256-GCM 암호화/복호화 + 마스킹. 키는 `PHONE_ENC_KEY`. |
| `_shared/supabase.ts` | 4~6 | service_role REST 얇은 클라이언트(RPC·insert·select·patch). 오류 문자열에서 전화번호류 숫자를 가린다. |
| `_shared/crypto.ts`, `_shared/http.ts`, `_shared/types.ts` | 4~6 | 해시·HMAC·상수시간 비교·랜덤, JSON 응답, 공용 타입 |
| `send-outbox/index.ts` | 6 | 발송 워커. `ck_outbox` 를 잠금(claim)해 꺼내 발송 → `ck_message_logs`·`ck_outbox`·`ck_orders` 갱신. 실패 시 백오프 재시도. |

## Edge Function 시크릿 (Supabase Dashboard → Edge Functions → Secrets)

값은 여기에 적지 않는다. 이름만 정확히 일치하게 등록한다.

| 이름 | 쓰는 함수 | 필수 | 설명 |
|---|---|---|---|
| `SOLAPI_API_KEY` | send-outbox | 실발송 시 필수 | 솔라피 API Key |
| `SOLAPI_API_SECRET` | send-outbox | 실발송 시 필수 | 솔라피 API Secret (HMAC 서명) |
| `SOLAPI_WEBHOOK_SECRET` | solapi-webhook | **필수** | 웹훅 비밀값(또는 HMAC 서명 키). 없으면 모든 요청을 거부한다. |
| `SOLAPI_WEBHOOK_PATH_TOKEN` | solapi-webhook | 선택 | URL 경로 마지막 조각 또는 `?token=` 으로 함께 보낼 추측 불가 토큰. 설정하면 일치해야 통과. |
| `PHONE_ENC_KEY` | 두 함수 | **필수** | 수신번호 AES-256-GCM 키 — 32바이트를 base64 44자(`openssl rand -base64 32`) 또는 hex 64자로 |
| `CRON_SECRET` | send-outbox | **필수** | 워커 호출 인증. pg_cron 의 Vault `poko_cron_secret` 과 같은 값이어야 한다. |
| `SOLAPI_DRY_RUN` | send-outbox | 테스트 | `"1"` 이면 솔라피 호출 없이 성공으로 기록(테스트 주문 검증용). 운영 땐 지우거나 `0`. |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | 두 함수 | 자동 주입 | Supabase 가 기본 제공. 따로 넣지 않는다. |

`SOLAPI_TALK_ID` · `SOLAPI_TEMPLATE_ID` · `SOLAPI_FROM` 환경변수는 **만들지 않았다** — 톡톡 ID·템플릿 ID·발신번호는
DB `ck_settings` 에 두고 관리자 화면(`?admin=1` → `주문·자동발송`)에서 입력한다.

## 배포 예시 (아직 하지 않음)

```bash
supabase functions deploy solapi-webhook --no-verify-jwt
supabase functions deploy send-outbox    --no-verify-jwt
# 시크릿은 대시보드에서 입력(위 표). CLI 로 하면:
# supabase secrets set CRON_SECRET=... PHONE_ENC_KEY=... SOLAPI_API_KEY=... ...
```

## 호출 예시

```bash
# 워커 수동 트리거 (CRON_SECRET 은 시크릿 값)
curl -X POST "https://upkwqbooknasjqdjmjhb.supabase.co/functions/v1/send-outbox" \
  -H "x-cron-secret: $CRON_SECRET" -H "Content-Type: application/json" -d '{"limit":5}'
```

```bash
# 웹훅 수신 테스트 (솔라피 대신 가짜 요청 — SOLAPI_WEBHOOK_SECRET 값 사용)
curl -X POST "https://upkwqbooknasjqdjmjhb.supabase.co/functions/v1/solapi-webhook" \
  -H "x-solapi-webhook-secret: $SOLAPI_WEBHOOK_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"data":[{"productOrder":{"productOrderId":"TST-1","productId":"000000","quantity":1,"productOrderStatus":"PAYED"},"order":{"orderId":"TST-ORD-1"},"shippingAddress":{"tel1":"01000007629"}}]}'
```

## 시크릿 없이 로컬 문법 확인

이 환경에는 Deno/Node 가 없어 실제 실행은 못 했다. 아래는 문법·정적 확인용이다.

- `deno check supabase/functions/solapi-webhook/index.ts` (Deno 가 있는 환경에서)
- `deno lint` / `deno fmt --check`
