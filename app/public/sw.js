// Service worker minimo de la PWA de Yarbis: permite instalarla y abrirla sin red
// (muestra la interfaz; los datos siempre vienen en vivo del motor).
// Nunca guarda nada de /api/: conversaciones y tokens no se cachean.
const CACHE = "yarbis-shell-v3";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(["/", "/manifest.json"])));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))),
  );
  self.clients.claim();
});

// Tailscale responde esto (con la pagina vacia) cuando el PC esta encendido pero Yarbis no
// contesta: para la app es lo mismo que no tener conexion.
const ENGINE_DOWN = [502, 503, 504];
const saved = (request) => caches.match(request).then((hit) => hit || caches.match("/"));

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  // Red primero (siempre la version actual); la cache solo si no hay conexion con el motor.
  event.respondWith(
    // "no-cache": revalida con el motor y no usa la cache HTTP de Safari (que podia
    // devolver un index.html viejo, con la version anterior de la app).
    fetch(event.request, event.request.mode === "navigate" ? { cache: "no-cache" } : undefined)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          void caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        } else if (ENGINE_DOWN.includes(response.status)) {
          return saved(event.request).then((hit) => hit || response);
        }
        return response;
      })
      .catch(() => saved(event.request)),
  );
});

// Avisos push (el motor los cifra; solo este dispositivo puede leerlos).
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { body: event.data ? event.data.text() : "" };
  }
  const approval = data.kind === "approval";
  event.waitUntil(
    self.registration.showNotification(data.title || "Yarbis", {
      body: data.body || "",
      tag: data.tag,
      silent: Boolean(data.silent),
      // Un permiso pendiente no debe desaparecer solo: la ejecucion espera tu respuesta.
      requireInteraction: approval,
      renotify: approval && Boolean(data.tag),
      icon: "/icons/icon-256.png",
      badge: "/icons/favicon-32.png",
      data: { conversation_id: data.conversation_id || null },
    }),
  );
});

// Tocar el aviso abre Yarbis en esa conversacion.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const id = event.notification.data && event.notification.data.conversation_id;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => new URL(w.url).origin === self.location.origin);
      if (open) {
        if (id) open.postMessage({ type: "yarbis-open", conversation_id: id });
        return open.focus();
      }
      return self.clients.openWindow(id ? `/?c=${encodeURIComponent(id)}` : "/");
    }),
  );
});
