(function () {
    'use strict';
    const dialog = document.getElementById('stationReport');
    const form = document.getElementById('reportForm');
    const kind = document.getElementById('reportKind');
    const fuel = document.getElementById('reportFuel');
    const price = document.getElementById('reportPrice');
    const details = document.getElementById('reportDetails');
    const send = document.getElementById('reportSend');
    const close = document.getElementById('reportClose');
    const feedback = document.getElementById('reportFeedback');
    const locationField = document.getElementById('reportLocationField');
    const latitude = document.getElementById('reportLatitude');
    const longitude = document.getElementById('reportLongitude');
    const distanceNote = document.getElementById('reportDistance');
    let stationId = null, attempt = null, initial = null, proposal = null, locationMap = null, marker = null;
    const valid = value => value && Number.isFinite(value.lat) && Number.isFinite(value.lon) &&
        Math.abs(value.lat) <= 90 && Math.abs(value.lon) <= 180;

    function meters() {
        return initial && proposal ? L.latLng(initial.lat, initial.lon).distanceTo(L.latLng(proposal.lat, proposal.lon)) : null;
    }
    function setProposal(value, pan = false) {
        if (!valid(value)) return;
        proposal = {lat: Number(value.lat.toFixed(6)), lon: Number(value.lon.toFixed(6))};
        latitude.value = proposal.lat;
        longitude.value = proposal.lon;
        marker?.setLatLng([proposal.lat, proposal.lon]);
        if (pan) locationMap?.panTo([proposal.lat, proposal.lon], {animate:false});
        const shift = meters();
        distanceNote.textContent = shift < 1 ? 'Déplacez le repère pour proposer une nouvelle position.'
            : shift > 5000 ? 'La proposition doit se situer à 5 km maximum.' : 'Déplacement proposé : ' + Math.round(shift) + ' m';
    }
    function initLocationMap() {
        if (locationMap || !valid(initial) || locationField.hidden || !dialog.open) return;
        locationMap = L.map('reportLocationMap', {minZoom:12,maxZoom:20,scrollWheelZoom:false}).setView([initial.lat, initial.lon], 17);
        const config = JSON.parse(document.getElementById('mapProviderConfig').textContent);
        // Use the site's configurable road raster for a crisp, lightweight editing map.
        const credit = document.createElement('span');credit.textContent = config.credit;
        L.tileLayer(config.url, {attribution:credit.innerHTML,maxNativeZoom:19,maxZoom:20}).addTo(locationMap);
        L.circleMarker([initial.lat, initial.lon], {radius:9,color:'#526071',fillColor:'#526071',fillOpacity:1,weight:3}).addTo(locationMap);
        marker = L.marker([initial.lat, initial.lon], {draggable:true,keyboard:true,title:'Position proposée',
            icon:L.divIcon({className:'report-edit-pin',html:'<span></span>',iconSize:[32,32],iconAnchor:[16,16]})}).addTo(locationMap);
        marker.on('dragend', () => {const p = marker.getLatLng();setProposal({lat:p.lat,lon:p.lng});});
        locationMap.on('click', event => setProposal({lat:event.latlng.lat,lon:event.latlng.lng}));
        locationMap.invalidateSize();
        setProposal(proposal || initial);
    }
    function clearMap() {
        locationMap?.remove();locationMap = null;marker = null;
    }
    function fromInputs() {
        if (!latitude.value || !longitude.value) return;
        const p = {lat:latitude.valueAsNumber,lon:longitude.valueAsNumber};
        if (valid(p)) setProposal(p,true);
    }
    latitude.addEventListener('change',fromInputs);longitude.addEventListener('change',fromInputs);
    document.getElementById('reportCenter').addEventListener('click', () => {
        if (locationMap) {const p=locationMap.getCenter();setProposal({lat:p.lat,lon:p.lng});}
    });
    document.getElementById('reportResetPosition').addEventListener('click', () => setProposal(initial,true));
    dialog.addEventListener('close',clearMap);

    for (const [code, label] of Object.entries(window.FuelMap.names)) fuel.add(new Option(label, code));
    const kindPicker=window.FuelPicker.enhance(kind),fuelPicker=window.FuelPicker.enhance(fuel);

    function updateFields() {
        const isPrice = kind.value === 'price';
        const needsFuel = isPrice || kind.value === 'rupture';
        document.getElementById('reportFuelField').hidden = !needsFuel;
        document.getElementById('reportPriceField').hidden = !isPrice;
        fuel.disabled = !needsFuel;
        fuelPicker.sync();
        price.disabled = !isPrice;
        price.required = isPrice;
        const isLocation = kind.value === 'location';
        locationField.hidden = !isLocation || !valid(initial);
        latitude.disabled = longitude.disabled = locationField.hidden;
        latitude.required = longitude.required = !locationField.hidden;
        details.required = kind.value === 'brand' || isLocation && !valid(initial);
        if (!locationField.hidden && dialog.open) {setProposal(proposal || initial);requestAnimationFrame(initLocationMap);}
        if (locationField.hidden) clearMap();
        document.getElementById('reportDetailsLabel').textContent = kind.value === 'location'
            ? 'Adresse ou emplacement correct'
            : kind.value === 'brand' ? 'Enseigne correcte' : 'Précision (facultatif)';
    }

    function open(station, selectedFuel, initialKind = 'price') {
        stationId = station.id;
        attempt = null;
        clearMap();
        initial = station.location ? {lat:station.location.lat,lon:station.location.lon} : null;
        proposal = initial;
        form.reset();
        kind.value = initialKind;
        form.hidden = false;
        send.hidden = false;
        dialog.querySelector('.report-scroll').scrollTop=0;
        fuel.value = selectedFuel;
        kindPicker.sync();fuelPicker.sync();
        feedback.textContent = '';
        document.getElementById('reportStation').textContent =
            [station.brand || 'Station-service', station.address, station.city].filter(Boolean).join(' · ');
        dialog.showModal();
        updateFields();
    }

    kind.addEventListener('change', updateFields);
    close.addEventListener('click', () => dialog.close());
    dialog.addEventListener('cancel', event => { if (send.disabled) event.preventDefault(); });
    dialog.addEventListener('keydown', event => { if (event.key === 'Escape') event.stopPropagation(); });

    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (send.disabled) return;
        const mills = kind.value === 'price' ? window.FuelPriceAlerts.parseThreshold(price.value) : null;
        if (kind.value === 'price' && mills === null) {
            feedback.textContent = 'Saisissez un prix entre 0,001 et 9,999 €/L, avec trois décimales au maximum.';
            price.focus();
            return;
        }
        if (details.required && !details.value.trim()) {
            feedback.textContent = 'Précisez la correction proposée.';
            details.focus();
            return;
        }
        if (kind.value === 'location' && valid(initial)) {
            fromInputs();
            const shift = meters();
            if (!valid(proposal) || shift < 1 || shift > 5000) {
                feedback.textContent = 'Déplacez le repère entre 1 m et 5 km de la position actuelle.';
                return;
            }
        }
        const payload = {
            kind: kind.value, fuel: fuel.disabled ? null : fuel.value,
            price_mills: mills, details: details.value.trim(),
            ...(kind.value === 'location' && valid(proposal) ? {
                proposed_latitude: proposal.lat, proposed_longitude: proposal.lon
            } : {})
        };
        const fingerprint = JSON.stringify(payload);
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 8000);
        send.disabled = close.disabled = true;
        feedback.textContent = 'Envoi en cours…';
        try {
            if (attempt?.fingerprint !== fingerprint) attempt = {id: crypto.randomUUID(), fingerprint};
            const response = await fetch(`/stations/${stationId}/reports`, {
                method: 'POST', signal: controller.signal, credentials: 'same-origin',
                headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: attempt.id, ...payload})
            });
            const result = await response.json();
            if (!response.ok || result.received !== true) {
                if (response.status === 409) attempt = null;
                feedback.textContent = typeof result.detail === 'string'
                    ? result.detail : 'Envoi indisponible. Réessayez.';
                return;
            }
            clearMap();
            form.hidden = true;
            send.hidden = true;
            feedback.textContent = 'Signalement envoyé. Merci !';
        } catch {
            feedback.textContent = 'Envoi indisponible. Réessayez.';
        } finally {
            clearTimeout(timer);
            send.disabled = close.disabled = false;
            if (form.hidden) close.focus();
        }
    });

    window.FuelReports = {
        positionButton(station, selectedFuel) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'station-position-action';
            button.textContent = 'Proposer une correction de position';
            button.setAttribute('aria-haspopup','dialog');
            button.addEventListener('click', () => open(station, selectedFuel, 'location'));
            return button;
        },
        button(station, selectedFuel) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'station-report-action station-privacy-link';
            button.textContent = 'Signaler une erreur';
            button.setAttribute('aria-haspopup', 'dialog');
            button.addEventListener('click', () => open(station, selectedFuel));
            return button;
        }
    };
})();
