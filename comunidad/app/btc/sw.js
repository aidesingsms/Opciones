// callput-btc v1 · service worker mínimo: lo pide el navegador para instalar la app.
// No guarda nada en caché: precios y señales siempre de la red.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => e.respondWith(fetch(e.request)));
