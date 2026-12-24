(() => {
    const trend = document.querySelector('.city-trend[data-trend-url]');
    if (!trend) return;

    const content = trend.querySelector('.city-trend-content');
    const price = new Intl.NumberFormat('fr-FR', {minimumFractionDigits: 3, maximumFractionDigits: 3});
    const signedPrice = new Intl.NumberFormat('fr-FR', {
        minimumFractionDigits: 3, maximumFractionDigits: 3, signDisplay: 'exceptZero'
    });
    const shortDate = date => date.slice(8, 10) + '/' + date.slice(5, 7);
    let status = 'idle';

    function element(tag, value) {
        const node = document.createElement(tag);
        if (value !== undefined) node.textContent = value;
        return node;
    }

    function graphic(tag, attributes) {
        const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
        for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
        return node;
    }

    function stations(count) {
        return count === 1 ? '1 station comparable' : count + ' stations comparables';
    }

    function comparison(label, period) {
        const card = element('div');
        const value = element('dd');
        value.append(
            element('strong', period.change === null ? '—' : signedPrice.format(period.change) + ' €/L'),
            element('small', period.stations ? stations(period.stations) : 'Aucun relevé comparable')
        );
        card.append(element('dt', label), value);
        return card;
    }

    function graph(points) {
        const left = 54, right = 382, top = 17, bottom = 102;
        const prices = points.map(point => point.price);
        const min = Math.min(...prices), max = Math.max(...prices);
        const padding = Math.max((max - min) * .1, .003);
        const coordinates = points.map((point, index) => [
            left + (right - left) * index / (points.length - 1),
            bottom - (bottom - top) * (point.price - min + padding) / (max - min + 2 * padding)
        ]);
        const svg = graphic('svg', {viewBox: '0 0 404 130', 'aria-hidden': 'true', focusable: 'false'});
        const labels = min === max ? [[(top + bottom) / 2, min]] :
            [[coordinates[prices.indexOf(max)][1], max], [coordinates[prices.indexOf(min)][1], min]];
        for (const [y, value] of labels) {
            svg.append(graphic('line', {x1: left, y1: y, x2: right, y2: y}));
            const label = graphic('text', {x: 0, y: y + 4});
            label.textContent = price.format(value);
            svg.append(label);
        }
        svg.append(graphic('polyline', {points: coordinates.map(point => point.join(',')).join(' ')}));
        for (const [cx, cy] of coordinates) svg.append(graphic('circle', {cx, cy, r: 3}));
        for (const [x, align, date] of [[left, 'start', points[0].date], [right, 'end', points.at(-1).date]]) {
            const label = graphic('text', {x, y: 125, 'text-anchor': align});
            label.textContent = shortDate(date);
            svg.append(label);
        }
        return svg;
    }

    function dailyValues(points) {
        const details = element('details');
        details.className = 'city-trend-values';
        const table = element('table');
        const headings = table.createTHead().insertRow();
        for (const label of ['Date', 'Moyenne en €/L']) {
            const heading = element('th', label);
            heading.scope = 'col';
            headings.append(heading);
        }
        const rows = table.createTBody();
        for (const point of points) {
            const row = rows.insertRow();
            const date = element('time', shortDate(point.date));
            date.dateTime = point.date;
            row.insertCell().append(date);
            row.insertCell().textContent = price.format(point.price);
        }
        details.append(element('summary', 'Voir les prix par jour'), table);
        return details;
    }

    function render(data) {
        const periods = element('dl');
        periods.className = 'city-trend-periods';
        periods.append(comparison('Sur 24 heures', data.periods.day), comparison('Sur 7 jours', data.periods.week));
        const note = element('p', 'Chaque écart compare les prix des mêmes stations.');
        note.className = 'city-trend-note';
        content.replaceChildren(periods, note);
        if (data.daily.length < 2) {
            const unavailable = element('p', 'Pas assez de relevés comparables pour tracer la courbe.');
            unavailable.className = 'city-trend-note';
            content.append(unavailable);
            return;
        }
        const figure = element('figure');
        figure.className = 'city-trend-chart';
        const count = data.chart_stations;
        const caption = count === 1 ? 'Prix journalier en €/L pour la même station' :
            'Moyenne journalière en €/L sur les ' + count + ' mêmes stations';
        figure.append(element('figcaption', caption), graph(data.daily), dailyValues(data.daily));
        content.append(figure);
    }

    async function load() {
        if (!trend.open || status !== 'idle') return;
        status = 'loading';
        const message = element('p', 'Chargement de la tendance…');
        message.setAttribute('role', 'status');
        content.replaceChildren(message);
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 10000);
        try {
            const response = await fetch(trend.dataset.trendUrl, {signal: controller.signal});
            if (!response.ok) throw new Error('Tendance indisponible');
            render(await response.json());
            status = 'ready';
        } catch {
            status = 'error';
            message.textContent = 'Tendance indisponible pour le moment.';
            const retry = element('button', 'Réessayer');
            retry.type = 'button';
            retry.addEventListener('click', () => {
                status = 'idle';
                load();
            });
            content.replaceChildren(message, retry);
        } finally {
            clearTimeout(timer);
        }
    }

    trend.addEventListener('toggle', load);
    load();
})();
