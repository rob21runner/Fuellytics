(function () {
    'use strict';
    const KEY = 'fuellytics.push.v1';
    const compatible = () => window.isSecureContext && 'serviceWorker' in navigator &&
        'PushManager' in window && 'Notification' in window;

    function decode(text) {
        return Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), char => char.charCodeAt(0));
    }

    function newToken() {
        const bytes = crypto.getRandomValues(new Uint8Array(32));
        return btoa(String.fromCharCode(...bytes)).replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_');
    }

    async function request(path, method, token, body) {
        const headers = token ? {Authorization: 'Bearer ' + token} : {};
        if (body) headers['Content-Type'] = 'application/json';
        const response = await fetch('/price-notifications/' + path, {
            method, headers, body: body && JSON.stringify(body), signal: AbortSignal.timeout(10000),
            cache: 'no-store', keepalive: method !== 'GET'
        });
        if (response.status === 204) return null;
        const data = await response.json();
        if (!response.ok) {
            const error = new Error(typeof data.detail === 'string' ? data.detail : 'Notifications indisponibles.');
            error.status = response.status;
            throw error;
        }
        return data;
    }

    function readState() {
        try {
            const saved = JSON.parse(localStorage.getItem(KEY) || 'null');
            return /^[A-Za-z0-9_-]{43}$/.test(saved?.token) ? saved : null;
        } catch { return null; }
    }

    function init(container, getRules) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'favorites-retry';
        button.hidden = true;
        const note = document.createElement('p');
        note.className = 'favorites-note';
        note.setAttribute('role', 'status');
        note.textContent = 'Les seuils sont vérifiés à l’ouverture des favoris.';
        container.append(button, note);
        let config, registration, pending = Promise.resolve(), busy = false, synchronized = false, dirty = false;

        function showState(message) {
            const active = readState()?.active === true;
            button.hidden = !config?.enabled && !active;
            button.disabled = busy || (!registration && !active);
            button.textContent = active ? 'Désactiver les notifications' : 'Activer les notifications';
            note.textContent = message || (active && synchronized
                ? 'Notifications actives sur cet appareil.'
                : 'Les seuils sont vérifiés à l’ouverture des favoris.');
        }

        async function sendSettings(state, subscription) {
            const data = subscription.toJSON();
            await request('device', 'PUT', state.token, {
                endpoint: data.endpoint, p256dh: data.keys.p256dh, auth: data.keys.auth, rules: getRules()
            });
        }

        async function restore() {
            const state = readState();
            if (!state?.active || !registration || !config?.enabled) return;
            try {
                const subscription = await registration.pushManager.getSubscription();
                if (!subscription || Notification.permission !== 'granted') {
                    await request('device', 'DELETE', state.token);
                    localStorage.removeItem(KEY);
                    synchronized = false;
                    showState('Réactivez les notifications pour les recevoir sur cet appareil.');
                    return;
                }
                await sendSettings(state, subscription);
                synchronized = true;
                showState();
            } catch {
                synchronized = false;
                showState('La synchronisation des seuils a échoué. Fermez puis rouvrez les favoris pour réessayer.');
            }
        }

        async function open() {
            if (!compatible()) {
                if (readState()?.active) showState('Les notifications sont indisponibles sur ce navigateur.');
                else if (/iPhone|iPad/.test(navigator.userAgent)) {
                    showState('Sur iPhone ou iPad, ajoutez Fuellytics à l’écran d’accueil pour activer les notifications.');
                }
                return;
            }
            if (busy) return;
            try {
                config = await request('config', 'GET');
                if (config.enabled && !registration) {
                    await (window.FuelPWA?.worker() || navigator.serviceWorker.register('/price-notification-worker.js'));
                    registration = await Promise.race([
                        navigator.serviceWorker.ready,
                        new Promise((_, reject) => setTimeout(() => reject(new Error()), 7000))
                    ]);
                }
                showState();
                pending = pending.then(restore);
            } catch {
                showState('Notifications momentanément indisponibles.');
            }
        }

        button.addEventListener('click', async () => {
            if (busy) return;
            busy = true;
            const state = readState();
            showState(state?.active ? 'Désactivation…' : 'Activation…');
            try {
                if (state?.active) {
                    await pending;
                    await request('device', 'DELETE', state.token);
                    localStorage.removeItem(KEY);
                    const subscription = await registration?.pushManager.getSubscription();
                    await subscription?.unsubscribe().catch(() => {});
                    synchronized = false;
                } else {
                    // This call needs the activation from the button click on iOS.
                    const permission = await Notification.requestPermission();
                    if (permission !== 'granted') throw new Error('Autorisez les notifications dans les réglages du navigateur.');
                    await pending;
                    const options = {userVisibleOnly: true, applicationServerKey: decode(config.public_key)};
                    let subscription = await registration.pushManager.getSubscription();
                    const draft = {token: state?.token || newToken(), active: false};
                    localStorage.setItem(KEY, JSON.stringify(draft));
                    subscription ||= await registration.pushManager.subscribe(options);
                    try {
                        await sendSettings(draft, subscription);
                    } catch (error) {
                        if (error.status !== 409) throw error;
                        await request('device', 'DELETE', draft.token);
                        await subscription.unsubscribe();
                        subscription = await registration.pushManager.subscribe(options);
                        await sendSettings(draft, subscription);
                    }
                    localStorage.setItem(KEY, JSON.stringify({...draft, active: true}));
                    synchronized = true;
                }
                busy = false;
                showState();
            } catch (error) {
                busy = false;
                showState(error.message || 'Notifications momentanément indisponibles.');
            } finally {
                if (dirty) {
                    dirty = false;
                    changed();
                }
            }
        });

        function changed() {
            if (busy) {
                dirty = true;
                return;
            }
            if (readState()?.active) pending = pending.then(restore);
        }
        window.addEventListener('storage', event => {
            if (event.key === KEY) {
                synchronized = Boolean(readState()?.active);
                showState();
            }
        });
        return {open, changed};
    }

    window.FuelPriceNotifications = {init};
})();
