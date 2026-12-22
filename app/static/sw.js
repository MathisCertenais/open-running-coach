"use strict";

/* Coach Running service worker — offline app shell and Android share target.
   Classic script, no build step (ADR-0013). Bump SHELL_CACHE_REVISION when
   the precache list or the caching rules change; the server injects
   SHELL_VERSION from the shell files so a release gets a new cache name and
   the precached URLs match the ?v= addresses served in index.html. */

const SHELL_CACHE_REVISION = "v2";
const SHELL_VERSION = "__SHELL_VERSION__";
const SHELL_CACHE = "coach-shell-" + SHELL_CACHE_REVISION + "-" + SHELL_VERSION;

// Explicit and small: only what index.html and its scripts actually request.
// Leaflet's marker images are listed because leaflet.css references them.
const SHELL_ASSETS = [
  "/",
  "/manifest.webmanifest",
  "/static/style.css",
  "/static/app.js",
  "/static/i18n.js",
  "/static/vendor/inter/inter-latin.woff2",
  "/static/vendor/leaflet/leaflet.css",
  "/static/vendor/leaflet/leaflet.js",
  "/static/vendor/leaflet/images/marker-icon.png",
  "/static/vendor/leaflet/images/marker-icon-2x.png",
  "/static/vendor/leaflet/images/marker-shadow.png",
  "/static/vendor/leaflet-heat/leaflet-heat.js",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/icon-512-maskable.png",
  "/static/icons/apple-touch-icon.png",
];

function versionedAsset(path) {
  if (path.startsWith("/static/") && (path.endsWith(".css") || path.endsWith(".js"))) {
    return path + "?v=" + SHELL_VERSION;
  }
  return path;
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_ASSETS.map(versionedAsset)))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== SHELL_CACHE).map((key) => caches.delete(key))),
      )
      .then(() => self.clients.claim()),
  );
});

/* --------------------------- Fetch strategy ------------------------- */

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);

  // Android share target: only works on an installed Android Chrome PWA
  // (HTTPS required). iOS has no Web Share Target, so its Safari share sheet
  // never reaches this handler.
  if (request.method === "POST" && url.origin === self.location.origin && url.pathname === "/share-target") {
    event.respondWith(handleShareTarget(request));
    return;
  }

  if (request.method !== "GET") return;
  // Cross-origin requests (OpenStreetMap tiles) go straight to the network.
  if (url.origin !== self.location.origin) return;

  // Live data and the printable report are never cached: a stale number is
  // worse than an error the app can show as offline.
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname === "/healthz" ||
    url.pathname === "/report" ||
    url.pathname.startsWith("/report/")
  ) {
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(networkFirstShell(request));
    return;
  }

  if (isShellAsset(url.pathname)) {
    event.respondWith(staleWhileRevalidate(event));
  }
});

function isShellAsset(pathname) {
  // The precached shell paths minus "/" (handled as a navigation) and the
  // manifest, which is fetched as a plain same-origin GET.
  return SHELL_ASSETS.indexOf(pathname) !== -1 && pathname !== "/";
}

async function networkFirstShell(request) {
  const cache = await caches.open(SHELL_CACHE);
  try {
    const response = await fetch(request);
    if (response && response.ok && response.type === "basic") {
      // The SPA is served from "/" whatever the query string; keep one copy.
      const url = new URL(request.url);
      if (url.pathname === "/") {
        await cache.put("/", response.clone());
      }
    }
    return response;
  } catch (err) {
    const cached = await cache.match("/", { ignoreSearch: true });
    if (cached) return cached;
    throw err;
  }
}

async function staleWhileRevalidate(event) {
  const request = event.request;
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request, { ignoreSearch: true });
  const network = fetch(request)
    .then((response) => {
      if (response && response.ok && response.type === "basic") {
        cache.put(request, response.clone());
      }
      return response;
    })
    .catch(() => null);
  if (cached) {
    event.waitUntil(network);
    return cached;
  }
  const fresh = await network;
  if (fresh) return fresh;
  return new Response("", { status: 504, statusText: "Offline" });
}

/* ---------------------------- Share target -------------------------- */

// The manifest's share_target posts multipart/form-data to /share-target.
// Each shared file is forwarded as a raw body to /api/upload/running (the
// route reads filename from the query and does not parse multipart), then
// the user lands back on Import with only the counts in the URL.
async function handleShareTarget(request) {
  let ok = 0;
  let failed = 0;
  try {
    const form = await request.formData();
    const files = form
      .getAll("files")
      .filter((entry) => typeof File !== "undefined" && entry instanceof File);
    for (const file of files) {
      try {
        const res = await fetch(
          `/api/upload/running?filename=${encodeURIComponent(file.name)}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/octet-stream" },
            body: file,
            credentials: "same-origin",
          },
        );
        if (res.ok) ok += 1;
        else failed += 1;
      } catch (err) {
        failed += 1;
      }
    }
  } catch (err) {
    // Unreadable form body: report one failure so the user is not misled.
    failed += 1;
  }
  const target = `/?shared_ok=${ok}&shared_failed=${failed}#/more/import`;
  return Response.redirect(new URL(target, self.location.origin).href, 303);
}
