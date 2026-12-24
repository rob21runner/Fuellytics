(function () {
    'use strict';
    const filter = document.getElementById('reviewState');
    const list = document.getElementById('reviewList');
    const status = document.getElementById('reviewStatus');
    const prev = document.getElementById('reviewPrev');
    const next = document.getElementById('reviewNext');
    const kinds = {price: 'Prix incorrect', rupture: 'Rupture', brand: 'Enseigne incorrecte', location: 'Station mal placée'};
    const date = new Intl.DateTimeFormat('fr-FR', {dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Paris'});
    const number = new Intl.NumberFormat('fr-FR', {minimumFractionDigits: 3, maximumFractionDigits: 3});
    let offset = 0, nextOffset = null, active = null;

    function element(tag, value, className) {
        const node = document.createElement(tag);
        if (value) node.textContent = value;
        if (className) node.className = className;
        return node;
    }

    async function request(url, options = {}) {
        const response = await fetch(url, {cache: 'no-store', credentials: 'same-origin', ...options});
        if (response.status === 401) throw new Error('Reconnectez-vous à l’administration.');
        if (!response.ok) {
            const result = await response.json().catch(() => ({}));
            const error = new Error(typeof result.detail === 'string' ? result.detail : 'Demande indisponible.');
            error.status = response.status;
            throw error;
        }
        return response.json();
    }

    function officialPrice(row) {
        const fuel = row.official_fuel;
        if (!fuel) return 'Carburant absent du dernier relevé officiel.';
        const availability = fuel.rupture_type ? 'Rupture' : fuel.available ? 'Disponible' : 'Disponibilité inconnue';
        const state = fuel.freshness === 'stale' ? ' · Information ancienne' : '';
        const price = fuel.price == null ? '' : ' · ' + number.format(fuel.price) + ' €/L';
        const updated = fuel.price_updated_at ? ' · Prix du ' + date.format(new Date(fuel.price_updated_at)) : '';
        return 'Source officielle · ' + availability + price + updated + state;
    }

    function render(row) {
        const entry = element('article', null, 'review-entry');
        const title = element('h3', kinds[row.kind] + (row.fuel ? ' · ' + row.fuel : ''));
        const station = row.station;
        const stationName = [station.brand || 'Station-service', station.address, station.city].filter(Boolean).join(' · ');
        const position = element('p');
        if (Number.isFinite(station.lat) && Number.isFinite(station.lon)) {
            const link = element('a', stationName);
            link.href = '/#' + new URLSearchParams({lat: station.lat, lon: station.lon, station: row.station_id,
                ...(row.fuel ? {fuel: row.fuel} : {})});
            position.append(link);
        } else position.textContent = stationName;
        entry.append(title, position, element('p', 'Reçu le ' + date.format(new Date(row.created_at)), 'account-note'));
        if (row.price_mills != null) entry.append(element('p', 'Prix signalé · ' + number.format(row.price_mills / 1000) + ' €/L'));
        if (row.fuel) entry.append(element('p', officialPrice(row), 'account-note'));
        if (row.details) entry.append(element('p', row.details, 'review-details'));
        if (row.state === 'pending') {
            const actions = element('div', null, 'review-actions');
            for (const [decision, label] of [['verified', 'Marquer vérifié'], ['dismissed', 'Classer sans suite']]) {
                const button = element('button', label, decision === 'verified' ? 'review-verify' : '');
                button.type = 'button';
                button.addEventListener('click', async () => {
                    for (const action of actions.children) action.disabled = true;
                    try {
                        await request(`/api/admin/reports/${row.id}/decision`, {
                            method: 'POST', headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({state: decision}), signal: AbortSignal.timeout(10000)
                        });
                        document.getElementById('reviewReload').focus();
                        await load(decision === 'verified' ? 'Signalement vérifié.' : 'Signalement classé.');
                    } catch (error) {
                        if (error.status === 409) await load(error.message);
                        else status.textContent = 'Échec de la décision. ' + error.message;
                    } finally {
                        for (const action of actions.children) action.disabled = false;
                    }
                });
                actions.append(button);
            }
            entry.append(actions);
        } else if (row.reviewed_at) {
            entry.append(element('p', `Traité le ${date.format(new Date(row.reviewed_at))} · ${row.reviewed_by}`, 'account-note'));
        }
        return entry;
    }

    async function load(message = '') {
        active?.abort();
        const controller = new AbortController();
        active = controller;
        const timer = setTimeout(() => controller.abort(), 10000);
        status.textContent = 'Chargement…';
        prev.hidden = next.hidden = true;
        list.replaceChildren();
        try {
            const query = new URLSearchParams({state: filter.value, offset});
            const data = await request('/api/admin/reports?' + query, {signal: controller.signal});
            if (controller.signal.aborted || active !== controller) return;
            if (!data.reports.length && offset > 0) {
                offset = 0;
                await load(message);
                return;
            }
            nextOffset = data.next_offset;
            prev.hidden = offset === 0;
            next.hidden = nextOffset === null;
            list.replaceChildren(...data.reports.map(render));
            status.textContent = [message, data.reports.length ? '' : 'Aucun signalement dans cette liste.'].filter(Boolean).join(' ');
        } catch (error) {
            if (active === controller) status.textContent = controller.signal.aborted
                ? 'Chargement indisponible. Réessayez.' : error.message;
        } finally {
            clearTimeout(timer);
        }
    }

    filter.addEventListener('change', () => {offset = 0;load();});
    document.getElementById('reviewReload').addEventListener('click', () => load());
    next.addEventListener('click', () => {offset = nextOffset;load();});
    prev.addEventListener('click', () => {offset = Math.max(0, offset - 30);load();});
    load();
})();
