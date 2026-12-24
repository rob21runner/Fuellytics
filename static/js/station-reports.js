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
    let stationId = null, attempt = null;

    for (const [code, label] of Object.entries(window.FuelMap.names)) fuel.add(new Option(label, code));

    function updateFields() {
        const isPrice = kind.value === 'price';
        const needsFuel = isPrice || kind.value === 'rupture';
        document.getElementById('reportFuelField').hidden = !needsFuel;
        document.getElementById('reportPriceField').hidden = !isPrice;
        fuel.disabled = !needsFuel;
        price.disabled = !isPrice;
        price.required = isPrice;
        details.required = !needsFuel;
        document.getElementById('reportDetailsLabel').textContent = kind.value === 'location'
            ? 'Adresse ou emplacement correct'
            : kind.value === 'brand' ? 'Enseigne correcte' : 'Précision (facultatif)';
    }

    function open(station, selectedFuel) {
        stationId = station.id;
        attempt = null;
        form.reset();
        form.hidden = false;
        fuel.value = selectedFuel;
        feedback.textContent = '';
        document.getElementById('reportStation').textContent =
            [station.brand || 'Station-service', station.address, station.city].filter(Boolean).join(' · ');
        updateFields();
        dialog.showModal();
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
        const payload = {
            kind: kind.value, fuel: fuel.disabled ? null : fuel.value,
            price_mills: mills, details: details.value.trim()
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
            form.hidden = true;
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
