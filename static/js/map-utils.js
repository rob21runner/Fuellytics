/* Pure presentation helpers, shared by the map and Node's built-in tests. */
(function (root, factory) {
    const helpers = factory();
    if (typeof module === 'object' && module.exports) module.exports = helpers;
    else root.FuelMap = helpers;
})(globalThis, function () {
    const names = { GAZOLE: 'Gazole', GPLC: 'GPLc', SP95: 'SP95', SP98: 'SP98', E10: 'E10', E85: 'E85' };
    function escape(value) {
        return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    }
    function price(value) {
        return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('fr-FR', {minimumFractionDigits:3, maximumFractionDigits:3}) : '—';
    }
    function level(zoom) { return zoom >= 11 ? 'stations' : zoom >= 8 ? 'departement' : 'region'; }
    function normalize(value) { return String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]/g,''); }
    function date(value) {
        const parsed = value && new Date(value);
        if (!parsed || !Number.isFinite(parsed.getTime())) return 'Date non renseignée';
        if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return parsed.toLocaleDateString('fr-FR',{day:'numeric',month:'short',year:'numeric'});
        return parsed.toLocaleString('fr-FR', { day:'numeric', month:'short',
            ...(parsed.getFullYear() !== new Date().getFullYear() ? {year:'numeric'} : {}), hour:'2-digit', minute:'2-digit' });
    }
    function status(fuel) {
        if (!fuel || !fuel.is_sold) return 'Non distribué';
        if (fuel.rupture_type) return fuel.data_stale ? 'Rupture au dernier relevé' : fuel.rupture_type === 'temporaire' ? 'Rupture temporaire' : 'Rupture';
        if (fuel.data_stale && fuel.available) return 'Disponible au dernier relevé';
        return fuel.available ? 'Disponible' : 'Disponibilité inconnue';
    }
    function markerState(station) {
        if (!station.available) return station.rupture_type ? 'rupture' : 'unknown';
        return ['cheap','expensive'].includes(station.comparison_class) ? station.comparison_class : 'normal';
    }
    function markerBrand(station) {
        const name = typeof station.brand === 'string' ? station.brand.trim() : '';
        return ['','stationservice','station','inconnu','inconnue','enseigneinconnue','nonrenseigne','nonrenseignee'].includes(normalize(name)) ? '' : name;
    }
    function markerGeometry(station) {
        return markerBrand(station) ? {size:[94,54],anchor:[47,54],compact:false} : {size:[76,44],anchor:[38,44],compact:true};
    }
    function markerBrandContent(title) {
        const logo=brandLogo(title),name=normalize(title);
        // Textual wordmarks need room to read, not a second copy of their text.
        const wordmark=logo&&/^(totalenergies|totalenergie|total|intermarche|stationserviceintermarche|leclerc|eleclerc|esso|avia|eni|elan)$/.test(name);
        if(wordmark)return `<span class="pin-brand pin-wordmark" aria-hidden="true"><img src="${logo}" alt="${escape(title)}" width="78" height="16" /></span>`;
        // Symbol-only assets can sit beside a short, readable label. Variants
        // of a textual wordmark use their actual name, not a duplicate logo.
        const symbol=logo&&/^(shell|carrefour|auchan)$/.test(name);
        return `<span class="pin-brand" aria-hidden="true">${symbol?`<img src="${logo}" alt="" width="14" height="14" />`:''}<span class="brand-label">${escape(title)}</span></span>`;
    }
    function markerHTML(station) {
        const state=markerState(station),title=markerBrand(station);
        const old=station.freshness==='stale';
        const priceText=station.available&&Number.isFinite(station.price) ? price(station.price)+'<small> €</small>' : state==='rupture'?'Rupture':'Prix n.c.';
        const status=old ? '<span class="pin-status" aria-hidden="true"><svg viewBox="0 0 16 16" width="12" height="12"><circle cx="8" cy="8" r="5.5"/><path d="M8 4.5V8l2.4 1.4"/></svg></span>' : '';
        return `<div class="station-pin ${state}${old?' is-stale':''}"><span class="pin-price">${priceText}</span>${title?markerBrandContent(title):''}${status}</div><span class="station-location-stem" aria-hidden="true"></span><span class="station-location-point ${state}" aria-hidden="true"></span>`;
    }
    function clusterPresentation(stations) {
        const values=stations.filter(s=>s.available&&Number.isFinite(s.price)).map(s=>s.price);
        const states=['cheap','normal','expensive','rupture','unknown'];
        const counts=states.map(state=>stations.filter(s=>markerState(s)===state).length);
        const old=stations.some(s=>s.freshness==='stale');
        const min=values.length?price(Math.min(...values)):null;
        const priceText=min?`<small>dès</small> ${min}<small> €</small>`:stations.every(s=>s.rupture_type)?'Ruptures':'Prix n.c.';
        const label=`${stations.length} stations${min?' dès '+min+' €/L':''} : zoomer${old?' · Certains prix sont anciens':''}`;
        const bars=counts.map((count,i)=>count?`<i class="${states[i]}" style="flex:${count}"></i>`:'').join('');
        return {size:[92,60],anchor:[46,60],label,html:`<div class="station-cluster${old?' has-stale':''}"><strong>${priceText}</strong><span>${stations.length} stations${old?' <b aria-hidden="true">· ◷</b>':''}</span><div class="cluster-scale" aria-hidden="true">${bars}</div></div><span class="cluster-location-stem" aria-hidden="true"></span><span class="cluster-location-point" aria-hidden="true"></span>`};
    }
    function brandLogo(name) {
        const value=normalize(name);
        const aliases=[['totalenergies',/^(totalenergies|totalenergie)/],['total',/^total(access|contact)?$/],
            ['intermarche',/^(stationservice)?intermarche/],['leclerc',/^(e)?leclerc/],['esso',/^esso/],['elan',/^elan/],
            ['avia',/^avia/],['eni',/^eni$/],['shell',/^shell/],['carrefour',/^carrefour/],['auchan',/^auchan/]];
        const brand=aliases.find(([,pattern])=>pattern.test(value))?.[0];
        return brand ? `/static/img/brands/${brand}.svg` : null;
    }
    function offeredFuels(detail) {
        return detail.fuels.filter(row => row.is_sold || detail.history?.[row.fuel]?.length);
    }
    // Screen-space grid: bounded viewport data only, never a national download.
    function clusters(points, radius=100) {
        const bins = new Map(), groups = [];
        for (const point of points) {
            const x=Math.floor(point.x/radius), y=Math.floor(point.y/radius);
            let group=null;
            for (let dx=-1;dx<=1 && !group;dx++) for (let dy=-1;dy<=1 && !group;dy++) {
                group=(bins.get(`${x+dx}:${y+dy}`)||[]).find(g=>Math.hypot(g.x-point.x,g.y-point.y)<radius);
            }
            if (group) group.members.push(point);
            else {
                group={x:point.x,y:point.y,members:[point]}; groups.push(group);
                const key=`${x}:${y}`;
                if (!bins.has(key)) bins.set(key,[]);
                bins.get(key).push(group);
            }
        }
        return groups.map(group=>group.members);
    }
    function serviceIcon(service) {
        const name=normalize(service);
        const icons=[[/lavage/,'car'],[/electri/,'bolt'],[/toilet/,'restroom'],[/gonflage/,'wind'],
            [/wifi/,'wifi'],[/douche/,'shower'],[/restaur/,'utensils'],[/boutique|aliment/,'basket-shopping'],
            [/automate|cartebancaire/,'credit-card'],[/distributeur.*billet|dab/,'money-bill'],
            [/bebe/,'baby'],[/camping/,'caravan'],[/poidslourd/,'truck'],[/relais/,'box'],
            [/repar/,'screwdriver-wrench'],[/location/,'key'],[/laverie/,'soap'],[/bar/,'mug-hot'],[/gaz|carburant|fioul/,'gas-pump']];
        return icons.find(([pattern])=>pattern.test(name))?.[1] || 'circle-check';
    }
    function signature(station) {
        return JSON.stringify([station.brand, station.price, station.available, station.freshness, markerState(station)]);
    }
    function sparkline(entries, key='price') {
        const rows=(entries || []).filter(row=>typeof row[key]==='number' && Number.isFinite(row[key]));
        const values = rows.map(row=>row[key]);
        if (!values.length) return '';
        const minimum = Math.min(...values), span = Math.max(...values)-minimum;
        const times=rows.map(row=>new Date(row.date).getTime());
        const timed=times.every((time,index)=>Number.isFinite(time) && (!index || time>=times[index-1])) && times.at(-1)>times[0];
        return values.map((value,index) => `${(values.length===1 ? 140 : 8+(timed ? (times[index]-times[0])/(times.at(-1)-times[0]) : index/(values.length-1))*264).toFixed(1)},${(48-(span ? (value-minimum)/span : .5)*38).toFixed(1)}`).join(' ');
    }
    function inside(point,geometry) {
        function ringContains(ring) {
            let hit=false;
            for (let i=0,j=ring.length-1;i<ring.length;j=i++) {
                const [xi,yi]=ring[i], [xj,yj]=ring[j];
                if ((yi>point[1]) !== (yj>point[1]) && point[0]<(xj-xi)*(point[1]-yi)/(yj-yi)+xi) hit=!hit;
            }
            return hit;
        }
        const polygons=geometry.type==='Polygon'?[geometry.coordinates]:geometry.type==='MultiPolygon'?geometry.coordinates:[];
        return polygons.some(rings=>rings.length&&ringContains(rings[0])&&!rings.slice(1).some(ringContains));
    }
    function sharedPriceView(fragment) {
        const params = new URLSearchParams(fragment.replace(/^#/, ''));
        const requestedFuel = (params.get('fuel') || '').toUpperCase();
        const fuel = Object.hasOwn(names, requestedFuel) ? requestedFuel : null;
        const latValue = params.get('lat'), lonValue = params.get('lon');
        const lat = Number(latValue), lon = Number(lonValue);
        const center = latValue?.trim() && lonValue?.trim() &&
            Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 85 && Math.abs(lon) <= 180
            ? [lat, lon] : null;
        const id = Number(params.get('station'));
        const station = center && Number.isSafeInteger(id) && id > 0 ? id : null;
        return {fuel, center, station};
    }
    return { names, escape, price, level, normalize, date, status, markerState, markerBrand, markerGeometry, markerHTML, clusterPresentation, signature, sparkline, inside, offeredFuels, clusters, serviceIcon, brandLogo, sharedPriceView };
});
