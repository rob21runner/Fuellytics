/* Route geometry stays in the browser. The station API receives coarse cells. */
(function (root) {
    'use strict';
    const MAX_CELLS = 400;
    const MAX_STATIONS = 5;
    const pointFrom = ([lon, lat]) => ({lat, lon});
    const cellKey = (x, y) => x + ':' + y;

    function corridorIndex(points, radiusKm) {
        const cells = new Map();
        const latMargin = radiusKm / 110;
        for (let index = 1; index < points.length; index++) {
            const a = points[index - 1], b = points[index];
            const latitude = Math.max(Math.abs(a[1]), Math.abs(b[1]));
            if (latitude > 85 || Math.abs(a[0] - b[0]) > 180) {
                throw new Error('Cet itinéraire sort de la zone de recherche.');
            }
            const lonMargin = latMargin / Math.cos((latitude + latMargin) * Math.PI / 180);
            const left = Math.max(-720, Math.floor(4 * (Math.min(a[0], b[0]) - lonMargin)));
            const right = Math.min(719, Math.floor(4 * (Math.max(a[0], b[0]) + lonMargin)));
            const bottom = Math.max(-360, Math.floor(4 * (Math.min(a[1], b[1]) - latMargin)));
            const top = Math.min(359, Math.floor(4 * (Math.max(a[1], b[1]) + latMargin)));
            for (let x = left; x <= right; x++) {
                for (let y = bottom; y <= top; y++) {
                    const key = cellKey(x, y);
                    if (!cells.has(key)) {
                        if (cells.size === MAX_CELLS) throw new Error('Trajet trop étendu. Choisissez un tronçon plus court.');
                        cells.set(key, {cell: [x, y], segments: []});
                    }
                    cells.get(key).segments.push([a, b]);
                }
            }
        }
        return cells;
    }

    function segmentDistance(station, [a, b]) {
        const factor = Math.cos(station.lat * Math.PI / 180);
        const x = (a[0] - station.lon) * factor, y = a[1] - station.lat;
        const dx = (b[0] - a[0]) * factor, dy = b[1] - a[1];
        const length = dx * dx + dy * dy;
        const fraction = length ? Math.max(0, Math.min(1, -(x * dx + y * dy) / length)) : 0;
        return Math.hypot(x + fraction * dx, y + fraction * dy) * 111.2;
    }

    function shortlist(rows, cells, radiusKm) {
        const nearby = [];
        for (const row of rows) {
            const key = cellKey(Math.floor(4 * row.lon), Math.floor(4 * row.lat));
            const bucket = cells.get(key);
            if (!bucket) continue;
            let distance = Infinity;
            for (const segment of bucket.segments) distance = Math.min(distance, segmentDistance(row, segment));
            if (distance <= radiusKm) nearby.push({...row, corridorKm: distance});
        }
        const nearest = [...nearby].sort((a, b) => a.corridorKm - b.corridorKm || a.price - b.price || a.id - b.id);
        const cheapest = [...nearby].sort((a, b) => a.price - b.price || a.corridorKm - b.corridorKm || a.id - b.id);
        const chosen = new Map();
        for (let i = 0; i < nearby.length && chosen.size < MAX_STATIONS; i++) {
            for (const row of [cheapest[i], nearest[i]]) {
                chosen.set(row.id, row);
                if (chosen.size === MAX_STATIONS) break;
            }
        }
        return [...chosen.values()];
    }

    async function checkDetours(base, candidates, start, end, maxKm, route, signal, progress) {
        const results = [];
        let failed = 0;
        for (const [index, station] of candidates.entries()) {
            signal.throwIfAborted();
            try {
                const via = await route([start, station, end]);
                const extraKm = Math.max(0, via.distanceKm - base.distanceKm);
                if (extraKm <= maxKm + 1e-8) results.push({
                    ...station, extraKm, extraMinutes: Math.max(0, via.durationMinutes - base.durationMinutes)
                });
            } catch (error) {
                signal.throwIfAborted();
                failed++;
                if (['quota', 'timeout', 'network', 'provider_unavailable'].includes(error.code)) {
                    return {results: sortResults(results), failed, partial: true};
                }
            }
            progress(index + 1, candidates.length);
        }
        return {results: sortResults(results), failed, partial: failed > 0};
    }

    function sortResults(rows) {
        return rows.sort((a, b) => a.price - b.price || a.extraKm - b.extraKm || a.id - b.id);
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = {corridorIndex, shortlist, checkDetours};
        return;
    }

    async function requestJSON(url, options, signal, message) {
        const controller = new AbortController();
        const cancel = () => controller.abort();
        signal.throwIfAborted();
        signal.addEventListener('abort', cancel, {once: true});
        const timer = setTimeout(cancel, 10000);
        try {
            const response = await fetch(url, {...options, cache: 'no-store', signal: controller.signal});
            if (!response.ok) throw new Error(message);
            return await response.json();
        } catch {
            signal.throwIfAborted();
            throw new Error(message);
        } finally {
            clearTimeout(timer);
            signal.removeEventListener('abort', cancel);
        }
    }

    function townList(query, signal) {
        const postalCode = /^\d{5}$/.test(query);
        const params = new URLSearchParams({
            [postalCode ? 'codePostal' : 'nom']: query,
            fields: 'nom,centre,codesPostaux,codeDepartement',
            limit: '8'
        });
        if (!postalCode) params.set('boost', 'population');
        return requestJSON('https://geo.api.gouv.fr/communes?' + params,
            {credentials: 'omit', referrerPolicy: 'no-referrer'}, signal, 'Recherche de commune indisponible.');
    }

    function init({getFuel, draw, clear, openStation}) {
        const dialog = document.getElementById('routeSearch');
        const form = dialog.querySelector('form');
        const output = document.getElementById('routeResults');
        const status = document.getElementById('routeStatus');
        const submit = document.getElementById('routeSubmit');
        const clearButton = document.getElementById('routeClear');
        const fields = ['Departure', 'Destination'].map(name => ({
            input: document.getElementById('route' + name),
            select: document.getElementById('route' + name + 'Choice'),
            towns: null
        }));
        for(const field of fields)field.picker=root.FuelPicker.enhance(field.select);
        root.FuelPicker.enhance(document.getElementById('routeDetour'));
        let active = null;
        let fuel = null;
        function reset() {
            active?.abort();
            active = null;
            status.textContent = '';
            output.replaceChildren();
            submit.disabled = false;
            clearButton.hidden = true;
            clear();
        }
        for (const field of fields) {
            field.select.addEventListener('change', reset);
            field.input.addEventListener('input', () => {
                field.towns = null;
                field.select.replaceChildren();
                field.select.hidden = true;
                field.picker.sync();
                reset();
            });
        }
        document.getElementById('routeDetour').addEventListener('change', reset);
        document.getElementById('showRoute').addEventListener('click', () => {
            if (fuel !== getFuel()) reset();
            document.getElementById('routeFuel').textContent = root.FuelMap.names[getFuel()];
            dialog.showModal();
        });
        document.getElementById('fuelSelect').addEventListener('change', reset);
        dialog.querySelector('.route-close').addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => {
            if (active) reset();
        });
        dialog.addEventListener('keydown', event => { if (event.key === 'Escape') event.stopPropagation(); });
        clearButton.addEventListener('click', reset);

        async function resolveTown(field, signal) {
            if (!field.towns) {
                const query = field.input.value.trim();
                if (query.length < 2) throw new Error('Saisissez une ville ou un code postal pour chaque étape.');
                const data = await townList(query, signal);
                signal.throwIfAborted();
                if (!Array.isArray(data)) throw new Error('Recherche de commune indisponible.');
                field.towns = data.filter(town => town?.centre?.coordinates?.length === 2 &&
                    town.centre.coordinates.every(Number.isFinite));
                if (!field.towns.length) {
                    field.towns = null;
                    throw new Error('Commune introuvable. Essayez le code postal.');
                }
                field.select.replaceChildren(new Option('Choisir la commune', ''));
                for (const [index, town] of field.towns.entries()) {
                    field.select.add(new Option(townLabel(town), String(index)));
                }
                field.select.hidden = field.towns.length === 1;
                if (field.towns.length === 1) field.select.value = '0';
                field.picker.sync();
            }
            return field.select.value === '' ? null : field.towns[Number(field.select.value)];
        }

        function townLabel(town) {
            return town.nom + (town.codeDepartement ? ' (' + town.codeDepartement + ')' : '');
        }

        function addResult(station) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'route-result';
            const name = document.createElement('strong');
            name.textContent = station.brand || 'Station-service';
            const price = document.createElement('span');
            price.textContent = root.FuelMap.price(station.price) + ' €/L';
            const address = document.createElement('small');
            address.textContent = [station.address, station.city].filter(Boolean).join(' · ');
            const delta = document.createElement('small');
            const distance = station.extraKm.toLocaleString('fr-FR', {maximumFractionDigits: 2});
            delta.textContent = '+' + distance + ' km · +' + Math.round(station.extraMinutes) + ' min' +
                (station.opening_state === 'closed' ? ' · Fermée actuellement' : '');
            button.append(name, price, address, delta);
            button.addEventListener('click', () => {
                dialog.close();
                openStation(station);
            });
            output.append(button);
        }

        form.addEventListener('submit', async event => {
            event.preventDefault();
            reset();
            const controller = new AbortController();
            const signal = controller.signal;
            active = controller;
            fuel = getFuel();
            submit.disabled = true;
            try {
                status.textContent = 'Recherche des communes…';
                const towns = await Promise.all(fields.map(field => resolveTown(field, signal)));
                if (towns.some(town => !town)) {
                    status.textContent = 'Choisissez les communes, puis relancez la recherche.';
                    fields.find(field => field.select.value === '').picker.focus();
                    return;
                }
                const [start, end] = towns.map(town => pointFrom(town.centre.coordinates));
                if (root.FuelTripRouting.directKm(start, end) < .1) {
                    throw new Error('Choisissez un départ et une destination différents.');
                }
                status.textContent = 'Calcul du trajet…';
                const deadline = Date.now() + 30000;
                const route = points => root.FuelTripRouting.routeThrough(points, signal, () => {
                    const remaining = deadline - Date.now();
                    if (remaining <= 0) throw Object.assign(new Error('Délai de calcul dépassé.'), {code: 'timeout'});
                    return remaining;
                });
                const base = await route([start, end]);
                const maxKm = Number(document.getElementById('routeDetour').value);
                const cells = corridorIndex(base.geometry, maxKm);
                status.textContent = 'Recherche des stations…';
                const data = await requestJSON('/trips/corridor', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({fuel, cells: [...cells.values()].map(item => item.cell)})
                }, signal, 'Recherche de stations indisponible. Réessayez.');
                signal.throwIfAborted();
                const candidates = shortlist(data.stations, cells, maxKm);
                status.textContent = 'Vérification des détours…';
                const result = await checkDetours(base, candidates, start, end, maxKm, route, signal, (done, total) => {
                    status.textContent = 'Détours vérifiés : ' + done + '/' + total;
                });
                signal.throwIfAborted();
                for (const station of result.results) addResult(station);
                draw(base.geometry);
                clearButton.hidden = false;
                const total = result.results.length;
                const summary = towns.map(townLabel).join(' → ') + ' · ' + Math.round(base.distanceKm) + ' km. ';
                status.textContent = summary + (total ? total + ' station' + (total === 1 ? '' : 's') + ' dans le détour choisi.' :
                    'Aucune station vérifiée dans le détour choisi.') +
                    (result.partial || data.truncated ? ' Recherche partielle.' : '');
            } catch (error) {
                if (!signal.aborted) {
                    status.textContent = error.name === 'IGNRoutingError'
                        ? root.FuelTripRouting.warningText({provider: 'osrm', warning_code: error.code})
                        : error.message;
                }
            } finally {
                if (active === controller) {
                    controller.abort();
                    active = null;
                    submit.disabled = false;
                }
            }
        });
    }
    root.FuelRouteSearch = {init};
})(globalThis);
