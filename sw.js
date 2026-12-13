/* 포코코드 서비스 워커 — 홈 화면에 추가(설치형 웹앱)되기 위한 최소 요건만 채운다.
   캐시는 하지 않는다: 화면은 늘 네트워크에서 새로 받아오므로 재고·당첨 기록이
   오래된 값으로 남는 일이 없다. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
