/* Leaflet map: cached aggregates below zoom 11, viewport stations above it. */
const U = FuelMap;
const sharedView = U.sharedPriceView(window.location.hash);
const map = L.map('map', { zoomControl:false, minZoom:6, preferCanvas:true, zoomAnimation:!matchMedia('(prefers-reduced-motion: reduce)').matches })
    .setView(sharedView.center || [46.5,2.5], sharedView.station ? 16 : sharedView.center ? 13 : 6);
window.FuelMapProvider.add(map);
L.control.zoom({position:'topleft'}).addTo(map);
map.attributionControl.addAttribution('Trajets : <a href="/about#routing">OSRM/FOSSGIS · IGN</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener noreferrer">Corriger la carte</a>');
try{if(JSON.parse(document.getElementById('monetizationBootstrap')?.textContent||'{}').purchase_offer_enabled===true)map.attributionControl.addAttribution('<a href="/account">Sans pub · 2 €</a>');}catch{}
map.attributionControl.addAttribution('<a href="/mentions-legales">Mentions légales</a> · <a href="/about#privacy" data-privacy-settings>Confidentialité</a>');
map.attributionControl.addAttribution('<a href="/prix-carburant">Prix par ville</a>');

function moveMap(center,zoom){
    if(matchMedia('(prefers-reduced-motion: reduce)').matches)map.setView(center,zoom,{animate:false});
    else map.flyTo(center,zoom);
}
const stationsCache = new Map();
const clusterMarkers = new Map();
const boundaries = new Map(), aggregateCache = new Map();
const colors = {cheap:'#087f4f',normal:'#254c91',expensive:'#c63842'};
const fuelSelect = document.getElementById('fuelSelect');
const ruptureFilter = document.getElementById('hideRuptures');
const openFilter = document.getElementById('openNow');
const serviceFilter = document.getElementById('stationService');
const panel = document.getElementById('historyBox');
const mapStatus = document.getElementById('mapStatus');
let fuelType = sharedView.fuel || (localStorage.getItem('preferredFuel') || 'E10').toUpperCase();
if (!U.names[fuelType]) fuelType = 'E10';
fuelSelect.value = U.names[fuelType];
const savedService = localStorage.getItem('stationService') || '';
const stationFilters = {
    hideRuptures: localStorage.getItem('hideRuptures') !== 'false',
    openNow: localStorage.getItem('stationsOpenNow') === 'true',
    service: Array.from(serviceFilter.options).some(option => option.value === savedService) ? savedService : ''
};
const stationFilterKey = () => `${stationFilters.hideRuptures}:${stationFilters.openNow}:${stationFilters.service}`;
let selectedId = null, selectedMarker = null, selectedDetail = null;
let stationView = null, stationViewSequence = 0;
window.addEventListener('fuel:privacy', event => {
    if (!event.detail.analytics) stationView = null;
});

function measureStationView() {
    const userId = getAnalyticsUserId();
    if (!userId || !window.crypto?.randomUUID) return null;
    if (stationView?.userId !== userId) {
        stationView = {userId, id: crypto.randomUUID()};
        trackEvent('stationOpen', {viewId: stationView.id, fuel: fuelType});
    }
    return stationView.id;
}
let zoneLayer = null, zoneLabels = null, activeZoneKey = null;
let zoneAnchors = [];
let requestVersion = 0, viewController = null, detailController = null;
let fetchedBounds = null, fetchedAt = 0, fetchedKey = '', moveTimer = null;
function positionChrome() {
    document.documentElement.style.setProperty('--map-header-bottom',`${Math.ceil(document.getElementById('mapHeader').getBoundingClientRect().bottom+10)}px`);
    const attribution=document.querySelector('.leaflet-control-attribution');
    if(attribution)document.documentElement.style.setProperty('--map-attribution-height',`${Math.ceil(attribution.getBoundingClientRect().height)}px`);
}
const chromeObserver=new ResizeObserver(positionChrome);chromeObserver.observe(document.getElementById('mapHeader'));
const attributionControl=document.querySelector('.leaflet-control-attribution');if(attributionControl)chromeObserver.observe(attributionControl);
positionChrome();
const searchInput=document.getElementById('searchInput');
function updateVisualViewport(){
    const viewport=window.visualViewport;
    const mobile=matchMedia('(max-width:640px)').matches;
    const keyboard=mobile&&document.activeElement===searchInput&&!!viewport&&window.innerHeight-viewport.height>110;
    document.body.classList.toggle('search-keyboard',keyboard);
    document.documentElement.style.setProperty('--map-viewport-top',`${keyboard?Math.max(0,viewport.offsetTop):0}px`);
    positionChrome();
}
window.visualViewport?.addEventListener('resize',updateVisualViewport);
window.visualViewport?.addEventListener('scroll',updateVisualViewport);
searchInput.addEventListener('focus',updateVisualViewport);
searchInput.addEventListener('blur',updateVisualViewport);

function element(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = text;
    return el;
}
function status(message, error=false) {
    mapStatus.textContent = message;
    mapStatus.classList.toggle('is-error',error);
    mapStatus.parentElement.hidden=!(error || /Aucune|introuvable|très dense/i.test(message));
}
async function fetchJSON(url, options={}, timeoutMs=12000) {
    const controller = new AbortController();
    let expired = false;
    const cancel = () => controller.abort();
    if (options.signal?.aborted) controller.abort();
    else options.signal?.addEventListener('abort',cancel,{once:true});
    const timer = setTimeout(()=>{expired=true;controller.abort();},timeoutMs);
    try {
        const response = await fetch(url,{...options,signal:controller.signal});
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return { data:await response.json(), response };
    } catch (error) {
        if (expired) throw new Error('Request timeout');
        throw error;
    } finally {
        clearTimeout(timer);
        options.signal?.removeEventListener('abort',cancel);
    }
}
function clearZones() {
    if (zoneLayer) map.removeLayer(zoneLayer);
    if (zoneLabels) map.removeLayer(zoneLabels);
    zoneLayer = zoneLabels = null;
    zoneAnchors = [];
    activeZoneKey = null;
}
function clearClusters() { clusterMarkers.forEach(marker=>map.removeLayer(marker)); clusterMarkers.clear(); }
function hideMarkers() { clearClusters(); stationsCache.forEach(marker => { if (map.hasLayer(marker)) map.removeLayer(marker); }); }
function icon(station) {
    const geometry=U.markerGeometry(station);
    return L.divIcon({className:`price-marker${geometry.compact?' price-only':''} marker-${U.markerState(station)}`,html:U.markerHTML(station),iconSize:geometry.size,iconAnchor:geometry.anchor});
}
function updateSelection() {
    stationsCache.forEach((marker,id) => {
        marker.getElement()?.classList.toggle('is-selected',id === selectedId);
        marker.setZIndexOffset(id === selectedId ? 1000 : 0);
    });
}
function closeStation() {
    document.getElementById('stationInfo').setAttribute('aria-busy','false');
    window.FuelStationShare?.setStation(null);
    window.FuelTrip?.abort();
    detailController?.abort();
    panel.hidden = true;
    document.body.classList.remove('station-open');
    panel.classList.remove('show','expanded');
    const previous = selectedMarker;
    selectedId = selectedMarker = selectedDetail = null;
    stationView = null;
    document.getElementById('panelHandle').setAttribute('aria-expanded','false');
    updateMarkersVisibility();
    previous?.getElement()?.focus({preventScroll:true});
}
function revealSelectedMarker() {
    if (!selectedMarker || panel.hidden || panel.classList.contains('expanded')) return;
    const point = map.latLngToContainerPoint(selectedMarker.getLatLng());
    const rect = panel.getBoundingClientRect();
    const headerBottom = document.getElementById('mapHeader').getBoundingClientRect().bottom;
    let dx=0,dy=0;
    if (matchMedia('(max-width:640px)').matches) {
        if (point.y > rect.top-68) dy=point.y-(rect.top-68);
    } else if (point.x > rect.left-68 && point.y >= rect.top-60) dx=point.x-(rect.left-68);
    let ceiling=headerBottom+76;
    for (const selector of ['.map-legend','.leaflet-control-zoom']) {
        const control=document.querySelector(selector)?.getBoundingClientRect();
        if (control?.width && point.x-dx+54>=control.left && point.x-dx-54<=control.right) ceiling=Math.max(ceiling,control.bottom+76);
    }
    if (point.y-dy < ceiling) dy=point.y-ceiling;
    if (Math.abs(dx)>1 || Math.abs(dy)>1) map.panBy([dx,dy],{animate:false});
}
function updateMarkersVisibility() {
    const visible = map.getBounds();
    const filterKey = stationFilterKey();
    const candidates=[];
    stationsCache.forEach(marker => {
        const data = marker.stationData;
        const show = U.level(map.getZoom()) === 'stations' && data.fuel === fuelType &&
            marker.filterKey === filterKey && visible.contains(marker.getLatLng());
        if (show) candidates.push(marker);
        if (!show && map.hasLayer(marker)) map.removeLayer(marker);
    });
    const groups=map.getZoom()<14 ? U.clusters(candidates.filter(m=>m.stationData.id!==selectedId).map(marker=>({...map.latLngToContainerPoint(marker.getLatLng()),marker}))) : candidates.map(marker=>[{marker}]);
    if (map.getZoom()<14 && candidates.some(m=>m.stationData.id===selectedId)) groups.push([{marker:stationsCache.get(selectedId)}]);
    const active=new Set();
    for (const group of groups) {
        if (group.length===1) {
            const marker=group[0].marker;
            if (!map.hasLayer(marker)) marker.addTo(map);
            const el=marker.getElement();
            if (el) {el.dataset.stationId=String(marker.stationData.id);el.setAttribute('aria-label',marker.options.title);}
            continue;
        }
        const members=group.map(p=>p.marker);
        members.forEach(marker=>map.removeLayer(marker));
        const key=members.map(m=>m.stationData.id).sort((a,b)=>a-b).join(',');
        active.add(key);
        const presentation=U.clusterPresentation(members.map(m=>m.stationData));
        const html=presentation.html;
        const clusterIcon=()=>L.divIcon({className:'cluster-marker',html,iconSize:presentation.size,iconAnchor:presentation.anchor});
        let marker=clusterMarkers.get(key);
        const bounds=L.latLngBounds(members.map(m=>m.getLatLng()));
        if (!marker) {
            marker=L.marker(bounds.getCenter(),{bubblingMouseEvents:false,keyboard:true,title:presentation.label,icon:clusterIcon()});
            marker.on('click',()=>map.setView(marker.memberBounds.getCenter(),Math.max(14,Math.min(17,map.getBoundsZoom(marker.memberBounds))),{animate:true}));
            marker.addTo(map);clusterMarkers.set(key,marker);
        } else if (marker.clusterHTML!==html) marker.setIcon(clusterIcon());
        marker.clusterHTML=html;
        marker.memberBounds=bounds; marker.setLatLng(bounds.getCenter());
        marker.getElement()?.setAttribute('aria-label',presentation.label);marker.options.title=presentation.label;if(marker.getElement())marker.getElement().title=presentation.label;
    }
    for (const [key,marker] of clusterMarkers) if (!active.has(key)) {map.removeLayer(marker);clusterMarkers.delete(key);}
    updateSelection();
}
function mergeStations(rows,bounds,filterKey) {
    const incoming = new Set(rows.map(row => row.id));
    stationsCache.forEach((marker,id) => {
        if (bounds.contains(marker.getLatLng()) && !incoming.has(id)) {
            if (map.hasLayer(marker)) map.removeLayer(marker);
            stationsCache.delete(id);
        }
    });
    for (const station of rows) {
        let marker = stationsCache.get(station.id);
        const signature = U.signature(station);
        if (!marker) {
            marker = L.marker([station.lat,station.lon], {icon:icon(station),keyboard:true,bubblingMouseEvents:false});
            marker.on('click',() => {
                selectedMarker = marker;
                fetchHistory(marker.stationData.id);
                trackEvent('stationClick',{stationId:marker.stationData.id,carburant:fuelType});
            });
            stationsCache.set(station.id,marker);
        } else {
            const point = marker.getLatLng();
            if (point.lat !== station.lat || point.lng !== station.lon) marker.setLatLng([station.lat,station.lon]);
            if (marker.visualSignature !== signature) marker.setIcon(icon(station));
        }
        marker.stationData = station;
        marker.filterKey = filterKey;
        marker.visualSignature = signature;
        marker.options.title = `${U.markerBrand(station) || 'Station-service'} · ${station.available ? U.price(station.price)+' €/L' : station.rupture_type ? 'Rupture' : 'Prix non communiqué'}${station.price !== null && station.price_stale ? ' · Dernier prix connu' : station.data_stale ? ' · Dernier relevé : '+U.date(station.source_seen_at) : station.freshness==='stale' ? ' · Dernier relevé ancien' : ''}`;
    }
    // Keep a bounded local cache, retaining visible/selected markers.
    for (const [id,marker] of stationsCache) {
        if (stationsCache.size <= 2500) break;
        if (id !== selectedId && !bounds.contains(marker.getLatLng())) { map.removeLayer(marker); stationsCache.delete(id); }
    }
    updateMarkersVisibility();
    stationsCache.forEach(marker => {
        const el = marker.getElement();
        if (el) { el.title = marker.options.title; el.setAttribute('aria-label',marker.options.title); el.dataset.stationId=String(marker.stationData.id); }
    });
}

function positionZoneLabels() {
    const width=map.getSize().x, height=map.getSize().y;
    const top=document.getElementById('mapHeader').getBoundingClientRect().bottom+100;
    for (const {marker,center,feature,bounds} of zoneAnchors) {
        if (!bounds.intersects(map.getBounds())) {marker.setLatLng(center);continue;}
        const point=map.latLngToContainerPoint(center);
        const candidate=map.containerPointToLatLng([Math.max(70,Math.min(width-70,point.x)),Math.max(top,Math.min(height-100,point.y))]);
        // A label may move into the visible part of its own polygon, never into
        // a neighboring department or a polygon hole.
        marker.setLatLng(U.inside([candidate.lng,candidate.lat],feature.geometry)?candidate:center);
    }
}
async function showZones(level,version,signal) {
    hideMarkers();
    if (selectedId !== null) closeStation();
    const key = `${level}:${fuelType}`;
    if (activeZoneKey === key) {positionZoneLabels();return;}
    clearZones();
    status(level === 'region' ? 'Chargement des prix par région…' : 'Chargement des prix par département…');
    const requestedFuel = fuelType;
    if (!boundaries.has(level)) {
        const file = level === 'region' ? 'regions' : 'departements';
        // Geometry is shared across fuels; do not tie this one-time load to an
        // aborted fuel request. A failed geometry load can be retried.
        boundaries.set(level,fetchJSON(`/static/${file}.geojson`,{cache:'force-cache'}).then(r=>r.data).catch(error=>{boundaries.delete(level);throw error;}));
    }
    let cached = aggregateCache.get(key);
    if (!cached || Date.now()-cached.time > 60000) {
        const result = await fetchJSON(`/map/zones?${new URLSearchParams({zone_type:level,fuel:requestedFuel})}`,{signal});
        cached = {data:result.data,time:Date.now()};
        aggregateCache.set(key,cached);
    }
    const geometry = await boundaries.get(level);
    if (version !== requestVersion || U.level(map.getZoom()) !== level || requestedFuel !== fuelType) return;
    const lookup = new Map(cached.data.zones.map(zone=>[U.normalize(zone.name),zone]));
    const labels = [];
    zoneLayer = L.geoJSON(geometry, {
        style:feature => {
            const zone = lookup.get(U.normalize(feature.properties.nom));
            return {color:'#fff',weight:1.5,fillColor:zone ? colors[zone.comparison_class] : '#abb9ba',fillOpacity:.4};
        },
        onEachFeature:(feature,layer) => {
            const name = feature.properties.nom;
            const zone = lookup.get(U.normalize(name));
            const tooltip = element('div','zone-tooltip');
            tooltip.append(element('strong','',name));
            tooltip.append(element('div','',zone ? `Moyenne ${U.price(zone.avg_price)} €/L` : 'Prix non disponible'));
            if (zone) tooltip.append(element('div','',`Dès ${U.price(zone.min_price)} € · ${zone.station_count} stations disponibles`));
            if (cached.data.stale) tooltip.append(element('div','', 'Actualisation retardée'));
            if (zone?.outdated_price_count) tooltip.append(element('div','',`${zone.outdated_price_count} prix anciens`));
            if (cached.data.updated_at) tooltip.append(element('div','',`Relevé : ${U.date(cached.data.updated_at)}`));
            layer.bindTooltip(tooltip,{sticky:true});
            layer.on('click',() => moveMap(layer.getBounds().getCenter(),level === 'region' ? 8 : 11));
            if (zone && layer.getBounds().isValid()) {
                const label = L.marker(layer.getBounds().getCenter(),{interactive:false,keyboard:false,
                    icon:L.divIcon({className:'zone-label',iconSize:[112,38],iconAnchor:[56,19],
                        html:`<span>${U.escape(name)}</span><strong>${U.price(zone.avg_price)} €</strong>`})});
                labels.push(label);
                zoneAnchors.push({marker:label,center:layer.getBounds().getCenter(),feature,bounds:layer.getBounds()});
            }
        }
    }).addTo(map);
    zoneLabels = L.layerGroup(labels).addTo(map);
    positionZoneLabels();
    activeZoneKey = key;
    status(`${level === 'region' ? 'Régions' : 'Départements'} · Moyennes ${U.names[fuelType]} · ${cached.data.stale ? 'Information ancienne' : 'Cliquez sur une zone pour zoomer'}`);
}

async function fetchStations(force=false) {
    const version = ++requestVersion;
    viewController?.abort();
    viewController = new AbortController();
    const level = U.level(map.getZoom());
    try {
        if (level !== 'stations') { await showZones(level,version,viewController.signal); return; }
        clearZones();
        const bounds = map.getBounds();
        const filterKey = stationFilterKey();
        const key = `${fuelType}:${filterKey}:${map.getZoom()}`;
        if (!force && key === fetchedKey && fetchedBounds?.contains(bounds) && Date.now()-fetchedAt < 60000) {
            updateMarkersVisibility(); return;
        }
        status('Recherche des stations dans cette zone…');
        const padded = bounds.pad(.2);
        const params = new URLSearchParams({x_min:Math.max(-180,padded.getWest()),x_max:Math.min(180,padded.getEast()),
            y_min:Math.max(-90,padded.getSouth()),y_max:Math.min(90,padded.getNorth()),fuel:fuelType,
            hide_ruptures:String(stationFilters.hideRuptures),limit:'1000'});
        if (stationFilters.openNow) params.set('open_now','true');
        if (stationFilters.service) params.set('service',stationFilters.service);
        const {data,response} = await fetchJSON(`${API_BASE_URL}/stations?${params}`,{signal:viewController.signal});
        if (version !== requestVersion || U.level(map.getZoom()) !== 'stations') return;
        mergeStations(data,padded,filterKey);
        if (selectedDetail?.id === selectedId) {
            const fresh = data.find(row=>row.id === selectedId);
            const previous = selectedDetail.fuels.find(row=>row.fuel === fuelType);
            const inRequestedArea = padded.contains([selectedDetail.location.lat,selectedDetail.location.lon]);
            if ((!fresh && inRequestedArea) || (fresh && (fresh.source_seen_at !== previous?.source_seen_at || fresh.available !== previous?.available || fresh.price !== previous?.price))) {
                fetchHistory(selectedId,true);
            }
        }
        fetchedBounds = padded; fetchedKey = key; fetchedAt = Date.now();
        const count = data.filter(row=>bounds.contains([row.lat,row.lon])).length;
        status(response.headers.get('X-Results-Truncated') === 'true' ? 'Zone très dense : zoomez pour voir toutes les stations.' :
            count ? `${count} station${count > 1 ? 's' : ''} · ${U.names[fuelType]}${data.some(row=>row.freshness === 'stale') ? ' · Certaines informations sont anciennes' : stationFilters.hideRuptures ? '' : ' · ruptures affichées'}${map.getZoom()<14 ? ' · Touchez un groupe pour zoomer' : ''}` :
            stationFilters.openNow || stationFilters.service ? 'Aucune station avec ces filtres dans cette zone.' :
            stationFilters.hideRuptures ? 'Aucune station disponible ici. Affichez les ruptures ou déplacez la carte.' : 'Aucune station pour ce carburant dans cette zone.');
    } catch (error) {
        if (version === requestVersion && error.name !== 'AbortError') {
            const cached = fetchedKey.startsWith(`${fuelType}:${stationFilterKey()}:`);
            status(level === 'stations' ? cached ? 'Connexion interrompue. Dernières données conservées ; réessayez.'
                : 'Chargement des stations indisponible. Réessayez.' : 'Statistiques indisponibles. Réessayez ou zoomez sur une ville.',true);
        }
    }
}

function sparkline(entries,key='price') {
    entries=(entries||[]).filter(row=>typeof row[key]==='number' && Number.isFinite(row[key]) && Number.isFinite(Date.parse(row.updated_at||row.date)))
        .sort((a,b)=>Date.parse(a.updated_at||a.date)-Date.parse(b.updated_at||b.date));
    if (!entries.length) return element('p','muted','Historique non disponible.');
    const values=entries.map(row=>row[key]), times=entries.map(row=>Date.parse(row.updated_at||row.date));
    const low=Math.min(...values), high=Math.max(...values), padding=Math.max(.01,(high-low)*.15);
    const bottom=low-padding, top=high+padding;
    const x=time=>times.at(-1)===times[0]?229:54+(time-times[0])/(times.at(-1)-times[0])*350;
    const y=value=>170-(value-bottom)/(top-bottom)*142;
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 420 220');
    svg.setAttribute('role','img');
    svg.setAttribute('aria-label','Évolution des derniers prix officiels');
    svg.classList.add('price-sparkline');
    function draw(tag,attrs,text) {
        const node=document.createElementNS(svg.namespaceURI,tag);
        Object.entries(attrs).forEach(([name,value])=>node.setAttribute(name,String(value)));
        if (text!==undefined) node.textContent=text;
        svg.append(node);return node;
    }
    for (let i=0;i<3;i++) {
        const value=bottom+(top-bottom)*i/2, yy=y(value);
        draw('line',{x1:54,x2:404,y1:yy,y2:yy,class:'chart-grid'});
        draw('text',{x:47,y:yy+4,'text-anchor':'end',class:'chart-axis-label'},U.price(value));
    }
    draw('text',{x:54,y:14,class:'chart-axis-label'},'€/L');
    const label=time=>new Date(time).toLocaleDateString('fr-FR',{day:'2-digit',month:'2-digit',year:'2-digit'});
    if (times.at(-1)===times[0]) draw('text',{x:229,y:194,'text-anchor':'middle',class:'chart-axis-label'},label(times[0]));
    else {
        draw('text',{x:54,y:194,class:'chart-axis-label'},label(times[0]));
        draw('text',{x:404,y:194,'text-anchor':'end',class:'chart-axis-label'},label(times.at(-1)));
    }
    draw('polyline',{points:entries.map((row,index)=>`${x(times[index])},${y(row[key])}`).join(' '),class:'chart-line'});
    const readout=element('p','chart-readout',`${U.date(entries.at(-1).updated_at||entries.at(-1).date)} · ${U.price(values.at(-1))} €/L`);
    entries.forEach((row,index)=>{
        const text=`${U.date(row.updated_at||row.date)} · ${U.price(row[key])} €/L`;
        const circle=draw('circle',{cx:x(times[index]),cy:y(row[key]),r:entries.length===1?5:3.5,class:'chart-point'});
        const title=document.createElementNS(svg.namespaceURI,'title');title.textContent=text;circle.append(title);
        circle.addEventListener('pointerenter',()=>readout.textContent=text);
    });
    svg.addEventListener('pointermove',event=>{
        const rect=svg.getBoundingClientRect(),pointer=(event.clientX-rect.left)/rect.width*420;
        const index=times.reduce((best,time,i)=>Math.abs(x(time)-pointer)<Math.abs(x(times[best])-pointer)?i:best,0);
        readout.textContent=`${U.date(entries[index].updated_at||entries[index].date)} · ${U.price(values[index])} €/L`;
    });
    const wrapper=element('div','history-chart');
    const caption=element('p','chart-caption',entries.length===1 ? `Un seul relevé · ${U.price(values[0])} €/L` : `De ${U.price(Math.min(...values))} à ${U.price(Math.max(...values))} €/L · ${entries.length} relevés`);
    wrapper.append(caption,svg,readout);return wrapper;
}
function detailsSection(title) {
    const details = element('details','station-section');
    details.append(element('summary','',title));
    return details;
}
function renderDetail(detail) {
    selectedDetail = detail;
    window.FuelStationShare?.setStation(detail,fuelType);
    const box = document.getElementById('stationInfo');
    box.replaceChildren();
    const selected = detail.fuels.find(row=>row.fuel === fuelType);
    const heading = element('div','station-header');
    const brandLogo=U.brandLogo(detail.brand);
    const identity=element('div','station-identity'),brandTile=element('div','station-brand-tile'),copy=element('div','station-identity-copy');
    if (brandLogo) {const image=element('img','station-brand-logo');image.src=brandLogo;image.alt='';image.width=60;image.height=38;brandTile.append(image);}
    else {const symbol=element('i','fa-solid fa-gas-pump');symbol.setAttribute('aria-hidden','true');brandTile.append(symbol);}
    copy.append(element('div','eyebrow',[detail.city,detail.postal_code].filter(Boolean).join(' · ')),element('h2','',U.markerBrand(detail) || 'Station-service'));
    identity.append(brandTile,copy);
    if (window.FuelFavorites) identity.append(window.FuelFavorites.button(detail));
    heading.append(identity,
        element('p','station-address',detail.address || 'Adresse non renseignée'));
    if(detail.opening_state)heading.append(element('p',`opening-status ${detail.opening_state}`,detail.opening_label));
    const offered=U.offeredFuels(detail);
    const delayed=offered.filter(row=>row.data_stale);
    if (delayed.length) {
        const dates=delayed.map(row=>row.source_seen_at).filter(value=>value && Number.isFinite(Date.parse(value))).sort((a,b)=>Date.parse(a)-Date.parse(b));
        heading.append(element('p','sync-note',dates.length ? `Dernier relevé de disponibilité : ${U.date(dates[0])}` : 'Date du dernier relevé non renseignée.'));
    }
    if (window.FuelReports && Number.isFinite(detail.location?.lat) && Number.isFinite(detail.location?.lon)) {
        heading.append(window.FuelReports.positionButton(detail, fuelType));
    }
    box.append(heading);
    const hero = element('section','selected-fuel');
    hero.classList.toggle('is-unavailable',!selected?.available);
    const heroHeading=element('div','hero-heading');
    heroHeading.append(element('span','fuel-label',U.names[fuelType]),element('span',`availability ${selected?.available ? selected.data_stale ? 'known' : 'available' : 'unavailable'}`,U.status(selected)));
    hero.append(heroHeading);
    const displayPrice = selected?.available ? U.price(selected.price) : selected?.rupture_type ? 'Rupture' : selected?.is_sold ? '—' : '—';
    const amount=element('div','price-amount');amount.append(element('strong','selected-price',displayPrice));
    if (selected?.available) amount.append(element('span','price-unit','€/L'));
    hero.append(amount);
    if (selected?.price != null && selected.price_stale) hero.append(element('p','freshness-warning','Prix ancien · dernier tarif communiqué par la station'));
    if (selected?.price_updated_at) hero.append(element('p','update-time',`Prix mis à jour : ${U.date(selected.price_updated_at)}`));
    else if (selected?.last_known_price != null) hero.append(element('p','update-time',`Dernier prix connu : ${U.price(selected.last_known_price)} €/L · ${U.date(selected.last_known_price_updated_at)}`));
    else hero.append(element('p','update-time','Prix non communiqué par la station'));
    if (selected?.rupture_started_at) hero.append(element('p','update-time',`Rupture depuis le ${U.date(selected.rupture_started_at)}`));
    box.append(hero);
    const navigation = element('a','navigation-button');
    function measureNavigation() {
        const viewId = measureStationView();
        if (viewId) trackEvent('navigationLaunch', {viewId});
    }
    const arrow=element('i','fa-solid fa-location-arrow');arrow.setAttribute('aria-hidden','true');
    navigation.append(arrow,element('span','','Y aller'),element('small','','Google Maps ↗'));
    navigation.target = '_blank'; navigation.rel = 'noopener noreferrer';
    if (selected?.is_sold && !selected.rupture_type) {
        navigation.href = `https://www.google.com/maps/dir/?${new URLSearchParams({api:'1',destination:`${detail.location.lat},${detail.location.lon}`,travelmode:'driving',dir_action:'navigate'})}`;
        navigation.addEventListener('click', measureNavigation);
    } else { navigation.setAttribute('aria-disabled','true'); navigation.tabIndex = -1; }
    const trip=window.FuelTrip?.create(detail,fuelType,{
        getCenter:()=>map.getCenter(),
        onNavigation:measureNavigation,
        onStation:async station=>{closeStation();map.setView([station.lat,station.lon],14,{animate:false});await fetchStations(true);fetchHistory(station.id);}
    });
    const actions=document.getElementById('stationActions');actions.classList.toggle('with-trip',!!trip);
    actions.replaceChildren(...(trip?[trip.button,trip.nav]:[navigation]));
    const fuels = element('section','all-fuels');
    const otherFuels=offered.filter(row=>row.fuel!==fuelType);
    const fuelHeading=element('div','section-heading');fuelHeading.append(element('h3','','Autres carburants'));
    fuels.append(fuelHeading);
    const fuelList=element('div','fuel-list');
    fuelList.classList.toggle('has-one',otherFuels.length===1);
    for (const row of otherFuels) {
        const line = element('button','fuel-row');
        line.type='button';line.disabled=!row.is_sold;
        line.setAttribute('aria-label',`${U.names[row.fuel]} · ${row.available ? U.price(row.price)+' euros par litre' : U.status(row)}`);
        line.addEventListener('click',()=>{if (row.fuel!==fuelType) {fuelSelect.value=U.names[row.fuel];fuelSelect.dispatchEvent(new Event('change'));}});
        const identity = element('div','fuel-identity');
        identity.append(element('strong','',U.names[row.fuel]));
        if (!row.available || row.rupture_type) identity.append(element('span','fuel-unavailable',U.status(row)));
        const value = element('div','fuel-value');
        value.append(element('strong','',row.is_sold && row.price !== null ? U.price(row.price)+' €' : '—'));
        if (!row.available && row.is_sold && row.price !== null) value.append(element('small','','Dernier prix connu'));
        if (row.price_updated_at) value.append(element('small','',U.date(row.price_updated_at)));
        if (row.rupture_started_at) identity.append(element('small','',`Depuis le ${U.date(row.rupture_started_at)}`));
        line.append(identity,value); fuelList.append(line);
    }
    fuels.append(fuelList);
    if (otherFuels.length) box.append(fuels);
    const history = detailsSection(`Historique des prix · ${U.names[fuelType]}`);
    history.classList.add('short-history');
    history.append(sparkline(detail.history[fuelType]));
    const full = detailsSection('Voir l’historique détaillé');
    history.append(full);
    full.addEventListener('toggle',async () => {
        if (!full.open || full.dataset.loaded) return;
        full.dataset.loaded = 'true';
        const content = element('div','history-data','Chargement…'); full.append(content);
        const selectedFuel = fuelType;
        try {
            const {data} = await fetchJSON(`/stations/${detail.id}/history`);
            if (selectedId !== detail.id || selectedFuel !== fuelType) return;
            const entries = data.history[U.names[selectedFuel]] || [];
            content.replaceChildren(sparkline(entries,'valeur'));
            const list = element('ul','history-values');
            entries.slice(-20).reverse().forEach(row=>list.append(element('li','',`${U.date(row.date)} · ${U.price(row.valeur)} €/L`)));
            content.append(list);
        } catch { content.textContent = 'Historique momentanément indisponible.'; delete full.dataset.loaded; }
    });
    const serviceDetails = detailsSection('Services et horaires');
    let services = detail.services?.service || detail.services || [];
    if (typeof services === 'string') services = [services];
    const serviceList = element('ul','service-list');
    if (Array.isArray(services)) services.filter(value=>typeof value === 'string').forEach(service=>{
        const item=element('li','');const icon=element('i',`fa-solid fa-${U.serviceIcon(service)}`);icon.setAttribute('aria-hidden','true');
        item.append(icon,element('span','',service));serviceList.append(item);
    });
    serviceDetails.append(serviceList.children.length ? serviceList : element('p','muted','Services non renseignés.'));
    const hours = detail.opening_hours;
    const alwaysOpen=detail.automate_24_24 || hours?.['@automate-24-24'] === '1';
    if (alwaysOpen) {
        const note=element('p','opening-note');const clock=element('i','fa-regular fa-clock');clock.setAttribute('aria-hidden','true');
        note.append(clock,element('span','','Automate 24h/24 · 7j/7'));box.append(note);
    }
    let days = alwaysOpen ? [] : hours?.jour || []; if (!Array.isArray(days)) days = [days];
    for (const day of days) {
        if (!day || !day['@nom']) continue;
        let ranges = day.horaire || []; if (!Array.isArray(ranges)) ranges = [ranges];
        const text = day['@ferme'] === '1' ? 'Fermé' : ranges.map(range=>`${range['@ouverture'] || '—'}–${range['@fermeture'] || '—'}`).join(', ') || 'Horaires non renseignés';
        serviceDetails.append(element('p','opening-day',`${day['@nom']} · ${text}`));
    }
    box.append(...(trip?[trip.section]:[]),serviceDetails,history);
    const sources = element('footer','station-sources');
    sources.append(element('span','','Prix et disponibilité : données gouvernementales.'));
    if (window.FuelReports) sources.append(window.FuelReports.button(detail, fuelType));
    const privacy=element('button','station-privacy-link','Confidentialité');privacy.type='button';privacy.setAttribute('data-privacy-settings','');sources.append(privacy);
    const osmBrand = detail.brand_source?.startsWith('osm:');
    const osmPosition=detail.location.source === 'osm' || detail.location.source?.startsWith('manual:osm:');
    if (osmBrand || osmPosition) {
        const link = element('a','',`${osmBrand && osmPosition ? 'Enseigne et position' : osmBrand ? 'Enseigne' : 'Position'} : © contributeurs OpenStreetMap`);
        link.href = 'https://www.openstreetmap.org/copyright'; sources.append(link);
    }
    box.append(sources);
    box.dataset.adScope = String(stationViewSequence);
    window.FuelMonetization?.appendStation(box);
}

function stationLoading(body){
    const announcement=element('p','sr-only','Chargement de la station.');announcement.setAttribute('role','status');
    const skeleton=element('div','station-skeleton');skeleton.setAttribute('aria-hidden','true');
    const header=element('div','skeleton-station-header'),brand=element('span','skeleton-brand'),identity=element('div','skeleton-station-copy');
    identity.append(element('span','line short'),element('span','identity'));header.append(brand,identity);
    const price=element('div','skeleton-station-price');price.append(element('span','line short'),element('span','price'),element('span','line'));
    const row=element('div','skeleton-station-fuels');row.append(element('span',''),element('span',''));
    skeleton.append(header,element('span','address'),price,element('span','line short'),row);
    body.setAttribute('aria-busy','true');body.replaceChildren(announcement,skeleton);
    const footer=element('div','station-action-placeholder');footer.setAttribute('aria-hidden','true');
    document.getElementById('stationActions').replaceChildren(footer);
}
async function fetchHistory(stationId,quiet=false) {
    if (selectedId !== stationId || panel.hidden) {
        stationView = null;
        stationViewSequence++;
    }
    detailController?.abort(); detailController = new AbortController();
    const controller = detailController;
    selectedId = stationId; selectedMarker = stationsCache.get(stationId) || null;
    updateSelection();
    panel.hidden = false; panel.classList.add('show');
    document.body.classList.add('station-open');
    const body = document.getElementById('stationInfo');
    const oldScroll = quiet ? body.scrollTop : 0;
    const openSections = quiet ? [...body.querySelectorAll('details[open]')].map(section=>section.querySelector('summary')?.textContent) : [];
    if (!quiet) {
        window.FuelTrip?.abort();
        window.FuelStationShare?.setStation(null);
        stationLoading(body);
    }
    try {
        const {data} = await fetchJSON(`/stations/${stationId}`,{signal:controller.signal});
        if (selectedId === stationId && controller === detailController) {
            renderDetail(data);
            body.setAttribute('aria-busy','false');
            measureStationView();
            body.querySelectorAll('details').forEach(section=>{section.open=openSections.includes(section.querySelector('summary')?.textContent);});
            body.scrollTop=oldScroll;
            if (!quiet) requestAnimationFrame(revealSelectedMarker);
        }
    } catch (error) {
        if (error.name !== 'AbortError' && selectedId === stationId && controller===detailController) {
            if (quiet) status('Actualisation de la fiche indisponible. Dernières données conservées.',true);
            else {
                const message=element('p','panel-loading','Station momentanément indisponible.');message.setAttribute('role','status');
                const retry=element('button','station-retry','Réessayer');retry.id='retryStation';retry.type='button';
                retry.addEventListener('click',()=>fetchHistory(stationId));
                body.setAttribute('aria-busy','false');body.replaceChildren(message,retry);
                document.getElementById('stationActions').replaceChildren();
            }
        }
    }
}

window.FuelFavorites?.init({getFuel:()=>fuelType,onStation:async station=>{
    closeStation();
    map.setView([station.lat,station.lon],16,{animate:false});
    await fetchStations(true);
    fetchHistory(station.id);
}});

let itineraryLayer = null;
function clearItinerary() {
    if (itineraryLayer) map.removeLayer(itineraryLayer);
    itineraryLayer = null;
}
window.FuelRouteSearch?.init({
    getFuel: () => fuelType,
    clear: clearItinerary,
    draw(coordinates) {
        clearItinerary();
        itineraryLayer = L.polyline(coordinates.map(([lon, lat]) => [lat, lon]), {
            color: '#176f80', weight: 5, opacity: .8, interactive: false
        }).addTo(map);
        map.fitBounds(itineraryLayer.getBounds(), {padding: [28, 85], maxZoom: 14, animate: false});
    },
    async openStation(station) {
        closeStation();
        map.setView([station.lat, station.lon], 16, {animate: false});
        await fetchStations(true);
        fetchHistory(station.id);
    }
});

const fuelPicker=document.getElementById('fuelPicker'),fuelTrigger=document.getElementById('fuelTrigger'),fuelMenu=document.getElementById('fuelMenu');
const fuelOptions=[...fuelSelect.options];
let activeFuelIndex=fuelOptions.findIndex(option=>option.value===fuelSelect.value),typedFuel='',typedFuelTimer;
function highlightFuel(index) {
    activeFuelIndex=(index+fuelOptions.length)%fuelOptions.length;
    [...fuelMenu.children].forEach((option,i)=>option.classList.toggle('is-active',i===activeFuelIndex));
    fuelTrigger.setAttribute('aria-activedescendant',`fuel-option-${activeFuelIndex}`);
    const active=fuelMenu.children[activeFuelIndex];
    if(active&&!fuelMenu.hidden){
        const top=active.offsetTop-fuelMenu.scrollTop;
        if(top<0)fuelMenu.scrollTop=active.offsetTop;
        else if(top+active.offsetHeight>fuelMenu.clientHeight)fuelMenu.scrollTop=active.offsetTop+active.offsetHeight-fuelMenu.clientHeight;
    }
}
function placeFuelMenu(){
    if(fuelMenu.hidden)return;
    const rect=fuelPicker.getBoundingClientRect(), viewport=window.visualViewport;
    const top=viewport?.offsetTop||0,left=viewport?.offsetLeft||0;
    const height=viewport?.height||innerHeight,width=viewport?.width||innerWidth;
    const above=Math.max(0,rect.top-top-14),below=Math.max(0,top+height-rect.bottom-14);
    const upwards=below<fuelMenu.scrollHeight&&above>below;
    const alignRight=matchMedia('(max-width:640px)').matches||rect.left+148>left+width-7;
    const menuWidth=Math.min(148,Math.max(44,width-14));
    const intended=alignRight?rect.right-menuWidth:rect.left;
    const x=Math.min(Math.max(intended,left+7),left+width-menuWidth-7);
    fuelMenu.classList.toggle('opens-above',upwards);
    fuelMenu.style.left=(x-rect.left-1)+'px';fuelMenu.style.right='auto';
    fuelMenu.style.width=menuWidth+'px';
    fuelMenu.style.maxHeight=Math.max(44,Math.min(400,upwards?above:below))+'px';
    fuelMenu.style.setProperty('--map-fuel-menu-origin',(upwards?'bottom':'top')+' '+(alignRight?'right':'left'));
}
function openFuelMenu(open) {
    fuelMenu.hidden=!open;fuelTrigger.setAttribute('aria-expanded',String(open));
    if (open) {placeFuelMenu();highlightFuel(fuelOptions.findIndex(option=>option.value===fuelSelect.value));}
    else {fuelTrigger.removeAttribute('aria-activedescendant');clearTimeout(typedFuelTimer);typedFuel='';}
}
window.addEventListener('resize',placeFuelMenu);
window.visualViewport?.addEventListener('resize',placeFuelMenu);
window.visualViewport?.addEventListener('scroll',placeFuelMenu);
function chooseFuel(index) {
    fuelSelect.value=fuelOptions[index].value;openFuelMenu(false);
    fuelSelect.dispatchEvent(new Event('change'));fuelTrigger.focus({preventScroll:true});
}
function syncFuelPicker() {
    document.getElementById('fuelValue').textContent=fuelSelect.value;
    [...fuelMenu.children].forEach((option,i)=>option.setAttribute('aria-selected',String(fuelOptions[i].value===fuelSelect.value)));
}
fuelOptions.forEach((option,index)=>{
    const button=element('button','fuel-option',option.textContent);button.type='button';button.id=`fuel-option-${index}`;
    button.setAttribute('role','option');button.tabIndex=-1;
    button.addEventListener('click',()=>chooseFuel(index));fuelMenu.append(button);
});
syncFuelPicker();
fuelTrigger.addEventListener('click',()=>openFuelMenu(fuelMenu.hidden));
fuelPicker.addEventListener('keydown',event=>{
    if (event.key==='Tab') {openFuelMenu(false);return;}
    if (event.key==='Escape') {event.stopPropagation();event.preventDefault();openFuelMenu(false);return;}
    if (['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(event.key)) {
        event.preventDefault();event.stopPropagation();
        if (fuelMenu.hidden) {openFuelMenu(true);return;}
        if (event.key==='Enter'||event.key===' ') {chooseFuel(activeFuelIndex);return;}
        highlightFuel(event.key==='Home'?0:event.key==='End'?fuelOptions.length-1:activeFuelIndex+(event.key==='ArrowDown'?1:-1));
    } else if (event.key.length===1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();if (fuelMenu.hidden) openFuelMenu(true);
        clearTimeout(typedFuelTimer);typedFuel+=event.key.toLowerCase();typedFuelTimer=setTimeout(()=>typedFuel='',600);
        const index=fuelOptions.findIndex(option=>option.value.toLowerCase().startsWith(typedFuel));if (index>=0) highlightFuel(index);
    }
});
document.addEventListener('pointerdown',event=>{if (!fuelPicker.contains(event.target)) openFuelMenu(false);});
fuelPicker.addEventListener('focusout',event=>{if (!fuelPicker.contains(event.relatedTarget)) openFuelMenu(false);});
fuelSelect.addEventListener('change',() => {
    syncFuelPicker();
    fuelType = fuelSelect.value.toUpperCase(); localStorage.setItem('preferredFuel',fuelSelect.value);
    hideMarkers(); fetchedBounds = null; clearZones(); fetchStations(true);
    if (selectedId !== null) fetchHistory(selectedId);
    trackEvent('fuelChange',{fuel:fuelType});
});
const filtersDialog = document.getElementById('stationFilters');
const filtersForm = document.getElementById('stationFiltersForm');
const filtersButton = document.getElementById('showFilters');
function syncFilterButton() {
    const count = Number(stationFilters.openNow) + Number(Boolean(stationFilters.service)) + Number(!stationFilters.hideRuptures);
    (filtersButton.querySelector('span')||filtersButton).textContent = count ? `Filtres (${count})` : 'Filtres';
    filtersButton.dataset.filtered = String(count > 0);
}
// A select-only combobox uses the same visual language as the fuel picker.
const servicePicker=document.getElementById('stationServicePicker');
const serviceTrigger=document.getElementById('stationServiceTrigger');
const serviceMenu=document.getElementById('stationServiceMenu');
const serviceOptions=[...serviceFilter.options];
const serviceValue=document.getElementById('stationServiceValue');
const hasServicePopover=typeof serviceMenu.showPopover==='function';
if(hasServicePopover)serviceMenu.setAttribute('popover','manual');
let activeServiceIndex=0,typedService='',typedServiceTimer;
function placeServiceMenu() {
    if(serviceMenu.hidden||!hasServicePopover)return;
    const rect=serviceTrigger.getBoundingClientRect();
    const viewport=window.visualViewport;
    const top=viewport?.offsetTop||0,bottom=top+(viewport?.height||innerHeight);
    const above=Math.max(0,rect.top-top-14),below=Math.max(0,bottom-rect.bottom-14);
    const opensAbove=below<serviceOptions.length*44+12&&above>below;
    serviceMenu.classList.toggle('opens-above',opensAbove);
    serviceMenu.style.left=rect.left+'px';
    serviceMenu.style.width=rect.width+'px';
    serviceMenu.style.maxHeight=Math.max(48,opensAbove?above:below)+'px';
    serviceMenu.style.top=opensAbove?'auto':(rect.bottom+6)+'px';
    serviceMenu.style.bottom=opensAbove?(innerHeight-rect.top+6)+'px':'auto';
}
function highlightService(index) {
    activeServiceIndex=(index+serviceOptions.length)%serviceOptions.length;
    [...serviceMenu.children].forEach((option,i)=>option.classList.toggle('is-active',i===activeServiceIndex));
    const option=serviceMenu.children[activeServiceIndex];
    serviceTrigger.setAttribute('aria-activedescendant',option.id);
    // Scroll only the popup, not the underlying map/dialog.
    const delta=option.offsetTop-serviceMenu.scrollTop;
    if(delta<0)serviceMenu.scrollTop=option.offsetTop;
    else if(delta+option.offsetHeight>serviceMenu.clientHeight)serviceMenu.scrollTop=option.offsetTop+option.offsetHeight-serviceMenu.clientHeight;
}
function openServiceMenu(open) {
    if(open===!serviceMenu.hidden)return;
    serviceTrigger.setAttribute('aria-expanded',String(open));
    if(open){
        serviceMenu.hidden=false;
        if(hasServicePopover)serviceMenu.showPopover();
        placeServiceMenu();
        highlightService(Math.max(0,serviceFilter.selectedIndex));
    }else{
        if(hasServicePopover&&serviceMenu.matches(':popover-open'))serviceMenu.hidePopover();
        serviceMenu.hidden=true;
        serviceTrigger.removeAttribute('aria-activedescendant');
        clearTimeout(typedServiceTimer);typedService='';
    }
}
function syncServiceHint() {
    serviceValue.textContent=serviceFilter.selectedOptions[0]?.textContent||'Tous les services';
    [...serviceMenu.children].forEach((option,i)=>option.setAttribute('aria-selected',String(serviceOptions[i].selected)));
    document.getElementById('stationServiceHint').hidden = !serviceFilter.value;
}
function chooseService(index) {
    serviceFilter.value=serviceOptions[index].value;
    serviceFilter.dispatchEvent(new Event('change'));
    openServiceMenu(false);
    serviceTrigger.focus({preventScroll:true});
}
serviceOptions.forEach((option,index)=>{
    const button=element('button','service-option',option.textContent);
    button.type='button';button.id='station-service-option-'+index;button.tabIndex=-1;
    button.setAttribute('role','option');button.setAttribute('aria-selected','false');
    button.addEventListener('pointerdown',event=>{if(event.pointerType==='mouse')event.preventDefault();});
    button.addEventListener('click',()=>chooseService(index));
    serviceMenu.append(button);
});
serviceTrigger.addEventListener('click',()=>openServiceMenu(serviceMenu.hidden));
servicePicker.addEventListener('keydown',event=>{
    if(event.key==='Tab'){openServiceMenu(false);return;}
    if(event.key==='Escape'&&!serviceMenu.hidden){event.stopPropagation();event.preventDefault();openServiceMenu(false);return;}
    if(['ArrowDown','ArrowUp','Home','End','Enter',' '].includes(event.key)){
        event.preventDefault();event.stopPropagation();
        if(serviceMenu.hidden){openServiceMenu(true);return;}
        if(event.key==='Enter'||event.key===' '){chooseService(activeServiceIndex);return;}
        highlightService(event.key==='Home'?0:event.key==='End'?serviceOptions.length-1:activeServiceIndex+(event.key==='ArrowDown'?1:-1));
    }else if(event.key.length===1&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
        event.preventDefault();if(serviceMenu.hidden)openServiceMenu(true);
        clearTimeout(typedServiceTimer);typedService+=event.key.toLocaleLowerCase('fr');typedServiceTimer=setTimeout(()=>typedService='',600);
        const index=serviceOptions.findIndex(option=>option.textContent.toLocaleLowerCase('fr').startsWith(typedService));
        if(index>=0)highlightService(index);
    }
});
document.addEventListener('pointerdown',event=>{if(!servicePicker.contains(event.target))openServiceMenu(false);});
servicePicker.addEventListener('focusout',event=>{if(!servicePicker.contains(event.relatedTarget))openServiceMenu(false);});
filtersDialog.addEventListener('close',()=>openServiceMenu(false));
filtersDialog.addEventListener('scroll',placeServiceMenu,{passive:true});
window.addEventListener('resize',placeServiceMenu);
window.visualViewport?.addEventListener('resize',placeServiceMenu);
window.visualViewport?.addEventListener('scroll',placeServiceMenu);
syncFilterButton();
syncServiceHint();
serviceFilter.addEventListener('change',syncServiceHint);
filtersButton.addEventListener('click',() => {
    ruptureFilter.checked = stationFilters.hideRuptures;
    openFilter.checked = stationFilters.openNow;
    serviceFilter.value = stationFilters.service;
    syncServiceHint();
    document.getElementById('stationFiltersHint').textContent = U.level(map.getZoom()) === 'stations'
        ? 'Les stations aux horaires inconnus sont écartées avec « Ouvertes maintenant ».'
        : 'Zoomez sur une ville pour voir les stations filtrées.';
    filtersDialog.showModal();
});
document.getElementById('closeFilters').addEventListener('click',()=>filtersDialog.close());
filtersDialog.addEventListener('keydown',event=>{if(event.key==='Escape')event.stopPropagation();});
filtersForm.addEventListener('submit',event => {
    event.preventDefault();
    const previous = stationFilterKey();
    stationFilters.hideRuptures = ruptureFilter.checked;
    stationFilters.openNow = openFilter.checked;
    stationFilters.service = serviceFilter.value;
    filtersDialog.close();
    if (stationFilterKey() === previous) return;
    localStorage.setItem('hideRuptures', String(stationFilters.hideRuptures));
    localStorage.setItem('stationsOpenNow', String(stationFilters.openNow));
    localStorage.setItem('stationService', stationFilters.service);
    syncFilterButton();
    fetchedBounds = null;
    updateMarkersVisibility();
    fetchStations(true);
});
document.getElementById('resetFilters').addEventListener('click',() => {
    ruptureFilter.checked = true;
    openFilter.checked = false;
    serviceFilter.value = '';
    filtersForm.requestSubmit();
});
map.on('moveend',() => { clearTimeout(moveTimer); moveTimer = setTimeout(()=>fetchStations(),100); });
map.on('zoomend',() => { if (map.getZoom() < 11) { viewController?.abort(); hideMarkers(); if (selectedId !== null) closeStation(); } });
map.on('click',() => { if (selectedId !== null) closeStation(); });
L.DomEvent.disableClickPropagation(panel); L.DomEvent.disableScrollPropagation(panel);
document.getElementById('closeStation').addEventListener('click',closeStation);
document.addEventListener('keydown',event=>{if (event.key === 'Escape' && !panel.hidden) closeStation();});
const handle = document.getElementById('panelHandle');
function expandPanel(expand) { panel.classList.toggle('expanded',expand); handle.setAttribute('aria-expanded',String(expand)); if (!expand) requestAnimationFrame(revealSelectedMarker); }
let dragStart = null, dragged = false;
handle.addEventListener('click',()=>{if (dragged) {dragged=false;return;} expandPanel(!panel.classList.contains('expanded'));});
handle.addEventListener('pointerdown',event=>{dragStart=event.clientY;dragged=false;handle.setPointerCapture(event.pointerId);});
handle.addEventListener('pointerup',event=>{
    const delta = event.clientY-dragStart; dragStart=null;
    dragged = Math.abs(delta) > 20;
    if (delta < -40) expandPanel(true);
    if (delta > 60) { if (panel.classList.contains('expanded')) expandPanel(false); else closeStation(); }
});
document.getElementById('searchForm').addEventListener('submit',async event=>{
    event.preventDefault();
    const query = document.getElementById('searchInput').value.trim(); if (!query) return;
    const button = document.getElementById('searchButton'); button.disabled=true;
    const controller = new AbortController(), timeout = setTimeout(()=>controller.abort(),10000);
    try {
        const params=new URLSearchParams({[/^\d{5}$/.test(query)?"codePostal":"nom"]:query,fields:"nom,centre",limit:"8",boost:"population"});
        const {data} = await fetchJSON("https://geo.api.gouv.fr/communes?"+params,{signal:controller.signal});
        const coords=data.find(c=>Array.isArray(c.centre?.coordinates))?.centre.coordinates;
        if (!coords || !coords.every(Number.isFinite)) { status('Ville introuvable. Essayez un code postal.',true); return; }
        searchInput.blur();
        moveMap([coords[1],coords[0]],13);
        trackEvent('search');
    } catch { status('Recherche indisponible. Déplacez la carte ou réessayez.',true); }
    finally { clearTimeout(timeout); button.disabled=false; }
});
let locationRequest=null,locationPermission=null,navigationVersion=0,userPosition=null,userAccuracy=null,manualLocation=false;
// A DOM marker keeps its 20 CSS pixel footprint even when Leaflet rescales the tile pane.
const locationPane=map.createPane('userLocationPane');
locationPane.style.zIndex='625';
locationPane.style.pointerEvents='none';
function refreshAccuracyRing() {
    if (!userAccuracy || !userPosition) return;
    const center=userPosition.getLatLng(),pixel=map.latLngToLayerPoint(center);
    const metresPerPixel=map.distance(center,map.layerPointToLatLng(pixel.add([1,0])));
    const radiusPixels=userAccuracy.getRadius()/metresPerPixel;
    // Do not conceal the point under a tiny ring or wash out the whole map for an IP-level fix.
    if (radiusPixels>=14&&radiusPixels<=100) {
        if(!map.hasLayer(userAccuracy)) userAccuracy.addTo(map);
    } else if(map.hasLayer(userAccuracy)) map.removeLayer(userAccuracy);
}
map.on('zoomend',refreshAccuracyRing);
function showUserLocation(lat,lon,accuracy) {
    const position=L.latLng(lat,lon);
    if(userPosition) userPosition.setLatLng(position);
    else {
        userPosition=L.marker(position,{pane:'userLocationPane',interactive:false,keyboard:false,
            icon:L.divIcon({className:'user-location-dot',iconSize:[20,20],iconAnchor:[10,10]}),title:'Votre position'}).addTo(map);
        userPosition.getElement()?.setAttribute('role','img');
        userPosition.getElement()?.setAttribute('aria-label','Votre position');
    }
    if(userAccuracy) map.removeLayer(userAccuracy);
    userAccuracy=Number.isFinite(accuracy)&&accuracy>0 ? L.circle(position,{radius:accuracy,
        color:'#007aff',opacity:.28,weight:1,fillColor:'#007aff',fillOpacity:.07,interactive:false}) : null;
    // flyTo interpolates several fractional zoom levels, magnifying old raster tiles and
    // the former canvas point. A discrete final integer zoom asks directly for sharp tiles.
    // Recentring never zooms out a user who has deliberately zoomed closer.
    map.stop();
    map.setView(position,Math.max(13,Math.round(map.getZoom())),{animate:false});
    refreshAccuracyRing();
}
map.on('movestart',()=>navigationVersion++);
async function locateUser(automatic=false) {
    if (!navigator.geolocation) {if(!automatic)status('Localisation indisponible. Recherchez une ville.',true);return;}
    if(!automatic)manualLocation=true;
    if(locationRequest)return locationRequest;
    const version=navigationVersion;
    if(!automatic)status('Recherche de votre position…');
    locationRequest=new Promise(resolve=>{
        navigator.geolocation.getCurrentPosition(position=>{
            const lat=position.coords.latitude,lon=position.coords.longitude;
            if(Number.isFinite(lat)&&Number.isFinite(lon)&&Math.abs(lat)<=90&&Math.abs(lon)<=180&&(!automatic || manualLocation || (!sharedView.center&&version===navigationVersion&&selectedId===null))){
                showUserLocation(lat,lon,position.coords.accuracy);
                if(!automatic||manualLocation)trackEvent('geolocUsed');
            }
            resolve();
        },()=>{if(!automatic||manualLocation){status('Localisation refusée ou indisponible. Recherchez une ville.',true);trackEvent('geolocDenied');}resolve();},
        {timeout:8000,maximumAge:60000});
    });
    try {await locationRequest;}finally{locationRequest=null;manualLocation=false;}
}
document.getElementById('locateMe').addEventListener('click',()=>locateUser(false));
async function restoreUserLocation() {
    if(!navigator.geolocation)return;
    // Calling the geolocation API immediately lets the browser ask for permission.
    // A successful GPS response is authoritative even while permission state is updating.
    locateUser(true);
    if(!navigator.permissions?.query)return;
    try {
        locationPermission=await navigator.permissions.query({name:'geolocation'});
        locationPermission.addEventListener('change',()=>{if(locationPermission.state==='granted'&&!userPosition)locateUser(true);});
    }catch { /* Permission inspection is optional; the location request already runs. */ }
}
document.addEventListener('visibilitychange',()=>{if (!document.hidden) {clearZones();fetchStations(true);}});
setInterval(()=>{if (!document.hidden) {clearZones();fetchStations(true);}},60000);

trackPageView('map');
const sessionStart = Date.now();
window.addEventListener('pagehide',()=>{if(analyticsAllowed())navigator.sendBeacon(`${API_BASE_URL}/track`,new Blob([JSON.stringify({type:'leave',page:'map',userId:getAnalyticsUserId(),data:{durationMs:Date.now()-sessionStart}})],{type:'application/json'}));});
// The map, data loading and GPS initialise underneath the independent branded intro.
const initialNavigation = navigationVersion;
fetchStations().then(() => {
    if (sharedView.station && navigationVersion === initialNavigation && selectedId === null) {
        fetchHistory(sharedView.station);
    }
});
restoreUserLocation();
