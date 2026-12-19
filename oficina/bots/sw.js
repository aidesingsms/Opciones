// app Bots BTC v1 · service worker mínimo: Chrome lo pide para ofrecer "Instalar app".
// No guarda nada en caché: todo va a la red (los datos de los bots siempre frescos).
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => e.respondWith(fetch(e.request)));
