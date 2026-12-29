// Cachea el shell de la app para que abra sin conexión.
// La API y los tiles del mapa nunca se cachean.
const VERSION = "sentinel-v10";

const APP_SHELL = [
  "/",
  "/index.html",
  "/assets/app.css?v=10",
  "/js/app.js?v=10",
  "/js/api.js?v=10",
  "/js/config.js?v=10",
  "/js/map.js?v=10",
  "/vendor/leaflet/leaflet.js",
  "/vendor/leaflet/leaflet.css",
  "/vendor/leaflet/images/marker-icon.png",
  "/vendor/leaflet/images/marker-icon-2x.png",
  "/vendor/leaflet/images/marker-shadow.png",
  "/vendor/markercluster/leaflet.markercluster.js",
  "/vendor/markercluster/MarkerCluster.css",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-512-maskable.png",
  "/icons/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(VERSION).then((cache) => cache.addAll(APP_SHELL)),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== VERSION).map((key) => caches.delete(key))),
      )
      .then(() => self.clients.claim()),
  );
});

function isApi(pathname) {
  return (
    pathname === "/health" ||
    pathname === "/ready" ||
    pathname === "/alerts" ||
    pathname.startsWith("/alerts/") ||
    pathname === "/push" ||
    pathname.startsWith("/push/") ||
    pathname === "/auth" ||
    pathname.startsWith("/auth/") ||
    pathname === "/events"
  );
}

async function networkFirst(request, fallback = null) {
  const cache = await caches.open(VERSION);
  try {
    const response = await fetch(request);
    if (response.ok) {
      cache.put(request, response.clone());
    }
    return response;
  } catch {
    const cached = await cache.match(request);
    if (cached) return cached;
    if (fallback) {
      const shell = await cache.match(fallback);
      if (shell) return shell;
    }
    return Response.error();
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isApi(url.pathname)) return;

  if (request.mode === "navigate") {
    event.respondWith(networkFirst(request, "/index.html"));
    return;
  }

  event.respondWith(networkFirst(request));
});

// ---------- Notificaciones push ----------

self.addEventListener("push", (event) => {
  let payload = {};
  if (event.data) {
    try {
      payload = event.data.json();
    } catch {
      payload = { body: event.data.text() };
    }
  }

  const title =
    typeof payload.title === "string" && payload.title
      ? payload.title
      : "Sentinel";
  const url =
    typeof payload.url === "string" && payload.url.startsWith("/")
      ? payload.url
      : "/";
  const options = {
    body:
      typeof payload.body === "string" && payload.body
        ? payload.body
        : "Hay una alerta cerca.",
    icon: "/icons/icon-192.png",
    badge: "/icons/icon-192.png",
    data: { url },
  };
  if (typeof payload.tag === "string" && payload.tag) {
    options.tag = payload.tag;
  }

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const target = new URL(
    typeof data.url === "string" ? data.url : "/",
    self.location.origin,
  );
  if (target.origin !== self.location.origin) target.href = "/";
  // Marca para que la app registre el toque en la notificación (piloto medido).
  target.searchParams.set("from", "push");

  event.waitUntil(
    (async () => {
      const ventanas = await self.clients.matchAll({
        type: "window",
        includeUncontrolled: true,
      });
      for (const ventana of ventanas) {
        if (new URL(ventana.url).origin !== self.location.origin) continue;
        await ventana.focus();
        if ("navigate" in ventana) {
          try {
            await ventana.navigate(target.href);
            return;
          } catch {
            // Algunos navegadores no dejan navegar la pestaña; se abre otra.
          }
        }
        return;
      }
      await self.clients.openWindow(target.href);
    })(),
  );
});
