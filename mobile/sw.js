// Service worker: makes the app installable and opens instantly from the home screen.
// App shell: stale-while-revalidate (instant load, refreshed in the background).
// API calls: never cached, so prices are never stale.

const CACHE = "whale-monitor-v2"; // bump when shell files change so installed apps refresh
const SHELL = [
  "/m/",
  "/m/app.js",
  "/m/styles.css",
  "/m/manifest.webmanifest",
  "/m/icons/icon-192.png",
  "/shared/api.js",
  "/shared/format.js",
  "/shared/theme.css",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) {
    return; // let the network handle it
  }
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const cached = await cache.match(event.request);
      const network = fetch(event.request)
        .then((response) => {
          if (response.ok) cache.put(event.request, response.clone());
          return response;
        })
        .catch(() => cached);
      event.waitUntil(network.then(() => undefined));
      return cached || network;
    }),
  );
});
