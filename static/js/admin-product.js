(function () {
    'use strict';
    const body = document.getElementById('productStats');
    const status = document.getElementById('productStatus');
    const retry = document.getElementById('productRetry');
    const numbers = new Intl.NumberFormat('fr-FR');
    let active = null, lastParams = null;

    function element(tag, text, className) {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        if (className) node.className = className;
        return node;
    }

    function metrics(title, values, showBars=false) {
        const section = element('section', undefined, 'product-metrics');
        const list = element('dl');
        const max = showBars ? Math.max(1, ...values.map(([,value]) => Number(value)||0)) : 1;
        for (const [label, value] of values) {
            const row = element('div');
            row.append(element('dt', label), element('dd', typeof value === 'number' ? numbers.format(value) : value));
            list.append(row);
            if(showBars){
                const bar=element('span',undefined,'ranking-bar');bar.setAttribute('aria-hidden','true');bar.style.display='block';
                const fill=element('i');fill.style.width=Math.max(0,Math.min(100,(Number(value)||0)/max*100))+'%';bar.append(fill);list.append(bar);
            }
        }
        section.append(element('h3', title), list);
        return section;
    }

    function ranking(title, rows) {
        if (rows.length) return metrics(title, rows, true);
        const section = element('section', undefined, 'product-metrics');
        section.append(element('h3', title), element('p', 'Aucune donnée sur cette période.', 'product-note'));
        return section;
    }

    function render(data) {
        const rate = data.station_views ? new Intl.NumberFormat('fr-FR', {style: 'percent', maximumFractionDigits: 1})
            .format(data.navigation_views / data.station_views) : '—';
        body.replaceChildren(
            metrics('Fiches et navigation', [
                ['Fiches ouvertes', data.station_views], ['Fiches suivies d\'un lancement GPS', data.navigation_views],
                ['Taux de lancement GPS', rate]
            ]),
            metrics('Comparaisons', [
                ['Calculs lancés', data.comparison_starts], ['Résultats routiers', data.comparison_results.road || 0],
                ['Estimations à vol d\'oiseau', data.comparison_results.straight_line || 0],
                ['Sans résultat ou en erreur', (data.comparison_results.unavailable || 0) + (data.comparison_results.error || 0)]
            ]),
            ranking('Carburants sélectionnés', data.fuel_selections.map(row => [row.fuel, row.count])),
            ranking('Villes recherchées', data.city_searches.map(row =>
                [row.department && row.department !== row.name ? row.name + ' · ' + row.department : row.name, row.count])),
            metrics('Affichage publicitaire', [
                ['Impressions au démarrage (historique)', data.ad_impressions.splash], ['Impressions dans les fiches', data.ad_impressions.station],
                ['Clics au démarrage (historique)', data.ad_clicks?.splash ?? '—'], ['Clics dans les fiches', data.ad_clicks?.station ?? '—'],
                ['Recettes publicitaires', 'Non connectées']
            ]),
            metrics('Achat Sans Pub', [
                ['Ouvertures de Stripe', data.checkout_starts.live], ['Paiements confirmés', data.paid_purchases.live],
                ['Ouvertures en mode test', data.checkout_starts.test], ['Paiements de test confirmés', data.paid_purchases.test]
            ])
        );
    }

    window.loadProductStats = async params => {
        lastParams=params;
        active?.abort();
        const controller = new AbortController();
        active = controller;
        status.textContent = 'Chargement des statistiques…';
        retry.hidden=true;
        body.setAttribute('aria-busy','true');
        body.replaceChildren(...Array.from({length:6},()=>element('div',undefined,'admin-skeleton')));
        const timer = setTimeout(() => controller.abort(), 12000);
        try {
            const response = await fetch('/api/admin/product?' + params, {cache: 'no-store', signal: controller.signal});
            if (!response.ok) throw new Error();
            const data = await response.json();
            if (active !== controller) return;
            render(data);
            status.textContent = '';
        } catch {
            if (active === controller) {
                status.textContent = 'Statistiques momentanément indisponibles.';
                body.replaceChildren();retry.hidden=false;
            }
        } finally {
            clearTimeout(timer);
            if(active===controller)body.setAttribute('aria-busy','false');
        }
    };
    retry.addEventListener('click',()=>lastParams&&window.loadProductStats(lastParams));
})();
