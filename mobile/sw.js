// Service worker: makes the app installable and opens instantly from the home screen.
// App shell: stale-while-revalidate (instant load, refreshed in the background).
// API calls: never cached, so prices are never stale.

const CACHE = "whale-monitor-v13"; // bump when shell files change so installed apps refresh
const SHELL = [
  "/m/",
  "/m/app.js",
  "/m/styles.css",
  "/m/manifest.webmanifest",
  "/m/icons/icon-192.png",
  "/shared/api.js",
  "/shared/calculator.js",
  "/shared/components.css",
  "/shared/dom.js",
  "/shared/format.js",
  "/shared/i18n.js",
  "/shared/i18n/en.js",
  "/shared/i18n/zh-CN.js",
  "/shared/i18n/zh-TW.js",
  "/shared/smart.js",
  "/shared/sparkline.js",
  "/shared/theme.css",
  "/shared/views.js",
];

async function install() {
  const cache = await caches.open(CACHE);
  await cache.addAll(SHELL);
  await self.skipWaiting();
}

async function activate() {
  const stale = (await caches.keys()).filter((key) => key !== CACHE);
  await Promise.all(stale.map((key) => caches.delete(key)));
  await self.clients.claim();
}

self.addEventListener("install", (event) => event.waitUntil(install()));
self.addEventListener("activate", (event) => event.waitUntil(activate()));

/** Fetch from the network and refresh the cached copy; resolves to undefined when offline. */
async function refresh(cache, request) {
  try {
    const response = await fetch(request);
    if (response.ok) await cache.put(request, response.clone());
    return response;
  } catch {
    return undefined;
  }
}

/** Stale-while-revalidate: answer from cache at once, refresh in the background. */
async function respond(event) {
  const cache = await caches.open(CACHE);
  const cached = await cache.match(event.request);
  const network = refresh(cache, event.request);
  event.waitUntil(network);
  return cached ?? (await network) ?? Response.error();
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) {
    return; // let the network handle it
  }
  event.respondWith(respond(event));
});
