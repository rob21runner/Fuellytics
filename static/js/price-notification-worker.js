/* Keep the existing worker URL so enrolled push subscriptions remain active. */
const CACHE = 'fuellytics-offline-v1';
const OFFLINE = '/static/pwa-offline.html';

self.addEventListener('install', event => {
    event.waitUntil((async () => {
        const cache = await caches.open(CACHE);
        await cache.add(OFFLINE);
        await self.skipWaiting();
    })());
});

self.addEventListener('activate', event => {
    event.waitUntil((async () => {
        const keys = await caches.keys();
        await Promise.all(keys.filter(key => key.startsWith('fuellytics-offline-') && key !== CACHE)
            .map(key => caches.delete(key)));
        await self.clients.claim();
    })());
});

self.addEventListener('fetch', event => {
    const request = event.request;
    if (request.mode !== 'navigate' || request.method !== 'GET') return;
    const url = new URL(request.url);
    if (url.origin !== self.location.origin ||
        !(/^\/(overview|about)?$/.test(url.pathname) || /^\/(prix-carburant|station|station-service)(?:\/|$)/.test(url.pathname))) return;
    // Keep fuel data and personalized HTML out of Cache Storage.
    event.respondWith(fetch(request).catch(async () => {
        const offline = await caches.match(OFFLINE, {cacheName: CACHE});
        return offline || new Response('Fuellytics · Hors connexion', {
            headers: {'Content-Type': 'text/plain; charset=utf-8'}, status: 503
        });
    }));
});

self.addEventListener('push', event => {
    let payload;
    try { payload = event.data?.json(); } catch { payload = null; }
    if (typeof payload?.body !== 'string' || payload.url !== '/#favoris') return;
    event.waitUntil(self.registration.showNotification('Fuellytics', {
        body: payload.body.slice(0, 180),
        tag: 'fuellytics-prices',
        icon: '/static/img/icons/icon-192x192.png',
        data: {url: '/#favoris'}
    }));
});

self.addEventListener('notificationclick', event => {
    event.notification.close();
    const url = new URL('/#favoris', self.location.origin).href;
    event.waitUntil((async () => {
        const clients = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
        for (const client of clients) {
            const current = new URL(client.url);
            if (current.origin === self.location.origin && current.pathname === '/') {
                await client.focus();
                client.postMessage({type: 'fuellytics:open-favorites'});
                return;
            }
        }
        await self.clients.openWindow(url);
    })());
});
