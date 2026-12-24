(function () {
    'use strict';
    const body = document.getElementById('productStats');
    const status = document.getElementById('productStatus');
    const numbers = new Intl.NumberFormat('fr-FR');
    let active = null;

    function element(tag, text, className) {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
        return node;
    }

    function metrics(title, values) {
        const section = element('section', undefined, 'product-metrics');
        const list = element('dl');
        for (const [label, value] of values) {
            const row = element('div');
            row.append(element('dt', label), element('dd', typeof value === 'number' ? numbers.format(value) : value));
            list.append(row);
        }
        section.append(element('h3', title), list);
        return section;
    }

    function ranking(title, rows) {
        if (rows.length) return metrics(title, rows);
        const section = element('section', undefined, 'product-metrics');
        section.append(element('h3', title), element('p', 'Aucune donnée sur cette période.', 'product-note'));
        return section;
    }

    function render(data) {
        const rate = data.station_views ? new Intl.NumberFormat('fr-FR', {style: 'percent', maximumFractionDigits: 1})
            .format(data.navigation_views / data.station_views) : '—';
        body.replaceChildren(
            metrics('Fiches et navigation', [
                ['Fiches ouvertes', data.station_views], ['Fiches suivies d’un lancement GPS', data.navigation_views],
                ['Taux de lancement GPS', rate]
            ]),
            metrics('Comparaisons', [
                ['Calculs lancés', data.comparison_starts], ['Résultats routiers', data.comparison_results.road || 0],
                ['Estimations à vol d’oiseau', data.comparison_results.straight_line || 0],
                ['Sans résultat ou en erreur', (data.comparison_results.unavailable || 0) + (data.comparison_results.error || 0)]
            ]),
            ranking('Carburants sélectionnés', data.fuel_selections.map(row => [row.fuel, row.count])),
            ranking('Villes recherchées', data.city_searches.map(row =>
                [row.department && row.department !== row.name ? row.name + ' · ' + row.department : row.name, row.count])),
            metrics('Affichage publicitaire', [
                ['Au démarrage', data.ad_impressions.splash], ['Dans les fiches', data.ad_impressions.station]
            ]),
            metrics('Achat Sans Pub', [
                ['Ouvertures de Stripe', data.checkout_starts.live], ['Paiements confirmés', data.paid_purchases.live],
                ['Ouvertures en mode test', data.checkout_starts.test], ['Paiements de test confirmés', data.paid_purchases.test]
            ])
        );
    }

    window.loadProductStats = async params => {
        active?.abort();
        const controller = new AbortController();
        active = controller;
        status.textContent = 'Chargement des statistiques…';
        body.replaceChildren();
        const timer = setTimeout(() => controller.abort(), 12000);
        try {
            const response = await fetch('/api/admin/product?' + params, {cache: 'no-store', signal: controller.signal});
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (active !== controller) return;
            render(data);
            status.textContent = '';
        } catch {
            if (active === controller) status.textContent = 'Statistiques momentanément indisponibles.';
        } finally {
            clearTimeout(timer);
        }
    };
})();
