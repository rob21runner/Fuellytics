(function () {
    'use strict';
    const button = document.getElementById('shareStation');
    const dialog = document.getElementById('stationShareDialog');
    const summary = document.getElementById('stationShareSummary');
    const link = document.getElementById('stationShareLink');
    const status = document.getElementById('stationShareStatus');
    const copy = document.getElementById('copyStationLink');
    const share = document.getElementById('systemShareStation');
    let payload = null;
    let active = null;

    function supportsShare(data) {
        try {
            return typeof navigator.share === 'function' &&
                (typeof navigator.canShare !== 'function' || navigator.canShare(data));
        } catch {
            return false;
        }
    }

    function selectLink() {
        link.focus({preventScroll:true});
        link.select();
        status.textContent = 'Sélectionne et copie le lien.';
    }

    button.addEventListener('click', () => {
        if (!payload || dialog.open) return;
        active = payload;
        summary.textContent = active.title;
        link.value = active.url;
        status.textContent = '';
        share.hidden = !supportsShare(active);
        dialog.showModal();
    });

    copy.addEventListener('click', async () => {
        const data = active;
        try {
            if (!navigator.clipboard?.writeText) throw new Error();
            await navigator.clipboard.writeText(data.url);
            if (dialog.open && active === data) status.textContent = 'Lien copié';
        } catch {
            if (dialog.open && active === data) selectLink();
        }
    });

    share.addEventListener('click', async () => {
        const data = active;
        try {
            await navigator.share(data);
            if (dialog.open && active === data) dialog.close();
        } catch (error) {
            if (error.name !== 'AbortError' && dialog.open && active === data) {
                status.textContent = 'Le partage est indisponible. Tu peux copier le lien.';
            }
        }
    });

    document.getElementById('closeStationShare').addEventListener('click', () => dialog.close());
    dialog.addEventListener('keydown', event => { if (event.key === 'Escape') event.stopPropagation(); });
    link.addEventListener('focus', () => link.select());

    window.FuelStationShare = {
        setStation(station, fuel) {
            if (!Number.isSafeInteger(station?.id) || station.id <= 0 || !Object.hasOwn(window.FuelMap.names, fuel)) {
                payload = null;
                button.hidden = true;
                return;
            }
            const title = [station.brand || 'Station-service', station.city, window.FuelMap.names[fuel]]
                .filter(Boolean).join(' · ');
            payload = {title, url: new URL(`/station/${station.id}/${fuel.toLowerCase()}`, location.origin).href};
            button.hidden = false;
        }
    };
})();
