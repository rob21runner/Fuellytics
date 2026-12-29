(function () {
    'use strict';
    let filter = 'pending', kindFilter = '';
    const list = document.getElementById('reviewList');
    const mapDialog = document.getElementById('reviewLocationDialog');
    const mapStatus = document.getElementById('reviewLocationStatus');
    const confirm = document.getElementById('reviewConfirm');
    const apply = document.getElementById('reviewApplyLocation');
    const mapClose = document.getElementById('reviewLocationClose');
    const streetView = document.getElementById('reviewStreetView');
    let reviewMap = null, reviewedRow = null, applying = false;
    const coordinate = p => [p.lat, p.lon];
    function streetViewUrl(p) {
        if (!p || !Number.isFinite(p.lat) || !Number.isFinite(p.lon) ||
            Math.abs(p.lat) > 90 || Math.abs(p.lon) > 180) return null;
        const url = new URL('https://www.google.com/maps/@');
        url.search = new URLSearchParams({api:'1', map_action:'pano', viewpoint:coordinate(p).join(',')});
        return url.href;
    }

    function compare(row, stationName) {
        reviewedRow = row;
        document.getElementById('reviewLocationStation').textContent = stationName;
        const old = row.state !== 'pending' ? (row.original_location || row.station) : row.station, suggested = row.proposed_location;
        const href = streetViewUrl(suggested);
        streetView.hidden = !href;
        if (href) streetView.href = href;
        else streetView.removeAttribute('href');
        const shift = L.latLng(coordinate(old)).distanceTo(coordinate(suggested));
        document.getElementById('reviewLocationDistance').textContent =
            'Déplacement : ' + Math.round(shift) + ' m · ' + suggested.lat.toFixed(6) + ', ' + suggested.lon.toFixed(6);
        mapStatus.textContent = row.location_changed && row.state === 'pending'
            ? 'La position a changé depuis ce signalement. La correction est bloquée : classez-le si elle est devenue obsolète.' : '';
        confirm.checked = false;
        document.getElementById('reviewConfirmLabel').hidden = apply.hidden = row.state !== 'pending' || row.location_changed;
        apply.disabled = true;
        mapDialog.showModal();
        reviewMap = L.map('reviewLocationMap',{scrollWheelZoom:false,maxZoom:20}).setView(coordinate(old),17);
        const config=JSON.parse(document.getElementById('mapProviderConfig').textContent);
        const credit=document.createElement('span');credit.textContent=config.credit;
        L.tileLayer(config.url,{attribution:credit.innerHTML,maxNativeZoom:19,maxZoom:20}).addTo(reviewMap);
        L.circleMarker(coordinate(old),{radius:10,color:'#526071',fillColor:'#526071',fillOpacity:1,weight:3}).addTo(reviewMap).bindTooltip('Position de référence');
        L.circleMarker(coordinate(suggested),{radius:10,color:'#258a42',fillColor:'#258a42',fillOpacity:1,weight:3}).addTo(reviewMap).bindTooltip('Position proposée');
        L.polyline([coordinate(old),coordinate(suggested)],{color:'#526071',dashArray:'4 6',weight:2}).addTo(reviewMap);
        if (row.official_location && Number.isFinite(row.official_location.lat) && Number.isFinite(row.official_location.lon)) {
            L.circleMarker(coordinate(row.official_location),{radius:5,color:'#c28728',fillOpacity:0,weight:2}).addTo(reviewMap).bindTooltip('Coordonnées officielles');
        }
        reviewMap.invalidateSize();
        reviewMap.fitBounds([coordinate(old),coordinate(suggested)],{padding:[36,36],maxZoom:19,animate:false});
    }
    confirm.addEventListener('change',()=>{apply.disabled=!confirm.checked || applying;});
    mapClose.addEventListener('click',()=>{if(!applying)mapDialog.close();});
    mapDialog.addEventListener('cancel',e=>{if(applying)e.preventDefault();});
    mapDialog.addEventListener('close',()=>{
        reviewMap?.remove();reviewMap=null;reviewedRow=null;
        streetView.hidden=true;streetView.removeAttribute('href');
    });
    apply.addEventListener('click',async ()=>{
        if (!reviewedRow || !confirm.checked || applying) return;
        applying=true;apply.disabled=mapClose.disabled=true;mapStatus.textContent='Application…';
        try{
            await request('/api/admin/reports/'+reviewedRow.id+'/decision',{
                method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({state:'verified',apply_location:true}),signal:AbortSignal.timeout(10000)
            });
            mapDialog.close();
            document.getElementById('reviewReload').focus();
            await load('Correction de position appliquée.');
        }catch(error){mapStatus.textContent=error.message;if(error.status===409){confirm.checked=false;}}
        finally{applying=false;mapClose.disabled=false;apply.disabled=!confirm.checked;}
    });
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
        if (row.proposed_location) {
            const basis = row.original_location || row.station;
            const shift = L.latLng(coordinate(basis)).distanceTo(coordinate(row.proposed_location));
            entry.append(element('p','Déplacement proposé : '+Math.round(shift)+' m','review-location-tag'));
            if(row.location_applied_at) entry.append(element('p','Correction appliquée le '+date.format(new Date(row.location_applied_at)),'review-location-tag'));
            const view = element('button',row.state==='pending'?'Comparer et valider':'Comparer les positions','review-verify');
            view.type='button';view.addEventListener('click',()=>compare(row,stationName));entry.append(view);
        }
        if (row.state === 'pending') {
            const actions = element('div', null, 'review-actions');
            const choices=row.proposed_location ? [['dismissed','Classer sans suite']] : [['verified','Marquer vérifié'],['dismissed','Classer sans suite']];
            for (const [decision, label] of choices) {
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
        list.replaceChildren(...Array.from({length:3},()=>element('div',null,'review-skeleton')));
        try {
            const query = new URLSearchParams({state: filter, offset});
            if(kindFilter)query.set('kind',kindFilter);
            const data = await request('/api/admin/reports?' + query, {signal: controller.signal});
            if (controller.signal.aborted || active !== controller) return;
            if (!data.reports.length && offset > 0) {
                offset = 0;
                await load(message);
                return;
            }
            nextOffset = data.next_offset;
            document.getElementById('reviewCountPending').textContent=data.counts.pending;
            document.getElementById('reviewCountVerified').textContent=data.counts.verified;
            document.getElementById('reviewCountDismissed').textContent=data.counts.dismissed;
            prev.hidden = offset === 0;
            next.hidden = nextOffset === null;
            list.replaceChildren(...data.reports.map(render));
            status.textContent = [message, data.reports.length ? '' : 'Aucun signalement dans cette liste.'].filter(Boolean).join(' ');
        } catch (error) {
            if (active === controller) {
                list.replaceChildren();
                status.textContent = controller.signal.aborted ? 'Chargement indisponible. Réessayez.' : error.message;
            }
        } finally {
            clearTimeout(timer);
        }
    }

    function bindFilters(attribute, callback) {
        const controls = Array.from(document.querySelectorAll('[' + attribute + ']'));
        for (const control of controls) control.addEventListener('click', () => {
            controls.forEach(button => button.setAttribute('aria-pressed',String(button===control)));
            callback(control.getAttribute(attribute));offset=0;load();
        });
    }
    bindFilters('data-review-state', value=>{filter=value;});
    bindFilters('data-review-kind', value=>{kindFilter=value;});
    document.getElementById('reviewReload').addEventListener('click', () => load());
    next.addEventListener('click', () => {offset = nextOffset;load();});
    prev.addEventListener('click', () => {offset = Math.max(0, offset - 30);load();});
    load();
})();
