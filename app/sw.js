const CACHE_NAME = "k01-shell-v49";
const ASSETS = ["./", "./index.html", "./styles.css", "./app.js", "./ui-state.js",
  "./voice-recorder.js", "./voice-pcm.js", "./voice-turn-preview.js", "./voice-output.js", "./voice-local-speech.js", "./memory-edit.js", "./memory-manual-draft.js", "./memory-links.js", "./memory-attachments.js", "./avatar-stage.js", "./avatar-fixture.js", "./avatar-glb.js", "./avatar-skin.js", "./avatar-skin-fixture.js", "./avatar-morph.js", "./avatar-morph-fixture.js", "./neural-map.js", "./neural-volume.js", "./folder-browser.js", "./folder-graph.js", "./reminder-ui.js", "./agent-controls.js", "./agent-status.js", "./agent-notifications.js", "./plan-preview.js", "./plan-runtime-ui.js", "./core-readiness-ui.js", "./platform-auth-ui.js", "./text-stats.js", "./project-draft-ui.js", "./manifest.webmanifest"];
const STATIC_URLS = new Set(ASSETS.map(asset => new URL(asset, self.registration.scope).href));
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(ASSETS)));
  self.skipWaiting();
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith("k01-shell-") && key !== CACHE_NAME)
    .map(key => caches.delete(key)))));
  self.clients.claim();
});
self.addEventListener("fetch", event => {
  // Never handle or cache authentication, private API data or media.
  if (event.request.method !== "GET" || !STATIC_URLS.has(event.request.url)) return;
  event.respondWith(caches.open(CACHE_NAME).then(cache =>
    cache.match(event.request).then(cached => cached || fetch(event.request))));
});
