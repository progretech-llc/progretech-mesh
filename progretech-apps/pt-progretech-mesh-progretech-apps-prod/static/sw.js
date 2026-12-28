const CACHE_NAME = "progretech-mesh-shell-v31-intake-brief";
// Retain the prior cache marker for release-contract and rollback checks.
const LEGACY_CACHE_NAME = "progretech-mesh-shell-v13-all-avatars";
const BRIEF = "/static/brief.html";
const PUBLIC = new Set([
  BRIEF, "/static/css/brief.css", "/static/js/brief-install.js",
  "/static/js/brief-model.mjs", "/static/js/brief-editor.mjs",
  "/static/icons/icon-192.png", "/static/icons/icon-512.png", "/manifest.webmanifest"
]);
const staticRequest = path => new Request(path, {credentials:"omit", cache:"reload", redirect:"error"});

self.addEventListener("install", event => {
  // The browser keeps a newer worker waiting while the existing dashboard is open.
  event.waitUntil(caches.open(CACHE_NAME).then(cache=>cache.addAll([...PUBLIC].map(staticRequest))));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>
    key.startsWith("progretech-mesh-shell-") && key!==CACHE_NAME).map(key=>caches.delete(key)))));
});

self.addEventListener("message", event => {
  if (event.data!=="MESH_BRIEF_STATUS" || !event.ports[0]) return;
  event.waitUntil((async()=>{
    const cache=await caches.open(CACHE_NAME);
    const keys=new Set((await cache.keys()).map(r=>new URL(r.url).pathname));
    let ready=[...PUBLIC].every(path=>keys.has(path));
    if (!ready && self.navigator.onLine) {
      try {
        await cache.addAll([...PUBLIC].map(staticRequest));
        ready=true;
      } catch { /* A failed repair must leave the ready indicator off. */ }
    }
    event.ports[0].postMessage(ready?"MESH_BRIEF_READY":"MESH_BRIEF_MISSING");
  })());
});

async function openEntry(request) {
  // Respect all server responses including authentication and access denials.
  try { return await fetch(request); }
  catch (error) {
    const shell=await (await caches.open(CACHE_NAME)).match(BRIEF);
    if (shell) return shell;
    throw error;
  }
}

self.addEventListener("fetch", event => {
  const request=event.request;
  const url=new URL(request.url);
  if (url.origin!==self.location.origin || request.method!=="GET" ||
      request.headers.has("Authorization") || request.headers.has("Range") ||
      url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws/") ||
      url.pathname.startsWith("/agents/") || url.pathname.startsWith("/plugins/") ||
      url.pathname.startsWith("/distribution/")) return;

  // Only normal PWA entries can fall back. No auth returns, keys, dashboard or login HTML are saved.
  const login=url.pathname==="/login" && (!url.search ||
    (url.searchParams.size===1 && url.searchParams.get("next")==="/"));
  if (request.mode==="navigate" && ((url.pathname==="/" && !url.search) || login)) {
    event.respondWith(openEntry(request));
    return;
  }
  if (url.search || !PUBLIC.has(url.pathname)) return;
  event.respondWith(caches.open(CACHE_NAME).then(cache=>cache.match(url.pathname))
    .then(cached=>cached || fetch(staticRequest(url.pathname))));
});
