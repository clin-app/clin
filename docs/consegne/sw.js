// Shifter - service worker: l'app si apre anche senza rete. I modelli stanno a parte, nella cartella privata dell'app (vedi motore.js).
// Cambiare VERSIONE a ogni modifica dei file dell'app.
const VERSIONE = "consegne-1.1.3";
const FILE = ["./", "index.html", "stile.css", "app.js", "logica.js", "motore.js", "cattura.js", "logo.svg",
  "manifest.webmanifest", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png",
  "fonts/AlbertSans.woff2", "vendor/transformers/transformers.min.js",
  "vendor/transformers/ort-wasm-simd-threaded.asyncify.mjs", "vendor/transformers/ort-wasm-simd-threaded.asyncify.wasm"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSIONE).then((c) => c.addAll(FILE.map((f) => new Request(f, { cache: "reload" })))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((k) => Promise.all(k.filter((x) => x.startsWith("consegne-") && x !== VERSIONE && x !== "consegne-condiviso").map((x) => caches.delete(x))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin || !url.href.startsWith(self.registration.scope)) return;
  // Android, «Condividi» dal registratore: il file resta sul telefono, in una cache che app.js legge subito e svuota.
  if (e.request.method === "POST" && url.pathname.endsWith("/condividi")) {
    e.respondWith((async () => {
      const file = (await e.request.formData()).get("audio");
      await caches.delete("consegne-condiviso");
      if (file && file.size) await (await caches.open("consegne-condiviso")).put("audio", new Response(file, { headers: { "X-Name": encodeURIComponent(file.name || "Registrazione") } }));
      return Response.redirect("./?condiviso=1", 303);
    })());
    return;
  }
  if (e.request.method !== "GET") return;
  e.respondWith(caches.match(e.request, { ignoreSearch: true }).then((hit) => hit || fetch(e.request)));
});
