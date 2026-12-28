// Keeps a copy of Cutrate's own files, so it opens with no connection. It
// fetches nothing else. `npm run offline-list` writes the two lines below.
const VERSION = '5cc20f5a55fa';
const FILES = ["./","icons/apple-touch-icon-180.png","icons/favicon-32.png","icons/favicon.ico","icons/favicon.svg","icons/icon-192.png","icons/icon-512.png","icons/icon-maskable-512.png","index.html","js/camera.js","js/detector.js","js/main.js","js/report.js","manifest.webmanifest","style.css"];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open('cutrate-' + VERSION).then((c) => c.addAll(FILES.map((f) => new Request(f, { cache: 'reload' })))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((all) => Promise.all(all.filter((k) => k.startsWith('cutrate-') && k !== 'cutrate-' + VERSION).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  if (e.request.method !== 'GET' || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(caches.open('cutrate-' + VERSION).then((c) => c.match(e.request, { ignoreSearch: true })).then((hit) => hit || fetch(e.request)));
});
