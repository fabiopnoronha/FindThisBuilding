const cacheName = "ftb-shell-v1";
self.addEventListener("install", (e) =>
  e.waitUntil(
    caches
      .open(cacheName)
      .then((c) => c.addAll(["/", "/icon.png", "/small.png"])),
  ),
);
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (
    e.request.method !== "GET" ||
    u.origin !== self.location.origin ||
    u.pathname.startsWith("/api/") ||
    u.search
  )
    return;
  e.respondWith(
    fetch(e.request)
      .then((response) => {
        if (
          response.ok &&
          (u.pathname === "/" || u.pathname.startsWith("/_next/static/"))
        ) {
          const clone = response.clone();
          caches.open(cacheName).then((c) => c.put(e.request, clone));
        }
        return response;
      })
      .catch(() => caches.match(e.request)),
  );
});
