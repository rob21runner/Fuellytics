'use strict';

const $ = id => document.getElementById(id);
const fmt = new Intl.NumberFormat('fr-FR');
const pct = new Intl.NumberFormat('fr-FR', {style:'percent', maximumFractionDigits:1});
const parisDate = new Intl.DateTimeFormat('fr-FR', {year:'numeric', month:'2-digit', day:'2-digit', timeZone:'Europe/Paris'});
const parisDateTime = new Intl.DateTimeFormat('fr-FR', {dateStyle:'short', timeStyle:'short', timeZone:'Europe/Paris'});
const shortDate = new Intl.DateTimeFormat('fr-FR', {day:'2-digit', month:'short', timeZone:'UTC'});
const display = (value) => value === null || value === undefined ? '—' : fmt.format(value);
function set(id, text) { $(id).textContent = text; }
function make(tag, text, cls) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
}
function dateKey(value) {
    const parts = Object.fromEntries(parisDate.formatToParts(value).map(({type,value}) => [type,value]));
    return parts.year + '-' + parts.month + '-' + parts.day;
}
function asUTC(value) {
    // The historical endpoint sends UTC timestamps, sometimes without a zone.
    if (!value) return null;
    const date = new Date(/[zZ]|[+-]\d{2}:\d{2}$/.test(value) ? value : value + 'Z');
    return Number.isNaN(date.getTime()) ? null : date;
}
function dateTime(value) {
    const date = asUTC(value);
    return date ? parisDateTime.format(date) : 'Aucune exécution';
}
function parisToday() { return new Date(dateKey(new Date()) + 'T00:00:00Z'); }
const moveDay = (date, days) => new Date(date.getTime() + days * 86400000);
const formatDate = date => date.toISOString().slice(0,10);
let daysRange = 7, endDate = parisToday(), startDate = moveDay(endDate, 1-daysRange);
let adminRequest = null, opsRequest = null, visitMap = null, cachedRegions = null;
const legacyKpis = ['stat-unique-users','stat-new-users','stat-avg-visits','stat-station-views'];
const opsKpis = ['opsTotal','opsBranded','opsCorrected','opsRuptures','pendingCount'];

function updatePeriodLabel() {
    const options = {day:'2-digit', month:'short', year:'numeric', timeZone:'UTC'};
    const label = startDate.toLocaleDateString('fr-FR', options) + ' – ' + endDate.toLocaleDateString('fr-FR', options);
    set('periodLabel', label);
    set('productPeriod', label);
    $('nextPeriod').disabled = endDate >= parisToday();
    document.querySelectorAll('.range-buttons button').forEach(button =>
        button.setAttribute('aria-pressed', String(Number(button.dataset.range) === daysRange)));
}

function chip(id, label, state = '') {
    set(id,label);
    $(id).dataset.state = state;
}
function syncLabel(value) {
    return {success:'Réussi',running:'En cours',failed:'Échec',error:'Échec',skipped:'Ignoré',partial:'Partiel'}[value] || (value ? 'Autre état' : 'Aucune exécution');
}
function elapsed(value) {
    if (value == null || !Number.isFinite(value)) return '—';
    if (value < 60) return 'moins d’une minute';
    if (value < 3600) return Math.floor(value/60) + ' min';
    if (value < 86400) return Math.floor(value/3600) + ' h ' + Math.floor(value%3600/60) + ' min';
    return Math.floor(value/86400) + ' j ' + Math.floor(value%86400/3600) + ' h';
}
function renderOperations(data) {
    const s = data.stations, q = data.reports, sync = data.sync, enrichment = data.enrichment;
    set('operationsChecked', 'Actualisé à ' + new Intl.DateTimeFormat('fr-FR',{hour:'2-digit',minute:'2-digit',timeZone:'Europe/Paris'}).format(asUTC(data.checked_at)||new Date()));
    set('opsTotal',display(s.total)); set('opsAvailable',display(s.available)+' avec carburant disponible');
    set('opsBranded',display(s.branded)); set('opsBrandCoverage',s.total ? pct.format(s.branded/s.total)+' de couverture' : 'Aucune station recensée');
    $('brandMeter').firstElementChild.style.width = (s.total ? Math.min(100,s.branded/s.total*100) : 0)+'%';
    set('opsCorrected',display(s.corrected_locations));
    set('opsLocationCoverage',s.total ? pct.format(s.corrected_locations/s.total)+' des positions · source non officielle' : 'Aucune station recensée');
    set('opsRuptures',display(s.interrupted));
    set('pendingCount',display(q.pending));
    chip('reportChip',q.pending ? 'À examiner' : 'File à jour',q.pending ? 'warn' : 'ok');
    $('navPending').hidden = !q.pending; set('navPending',display(q.pending));
    const breakdown = $('reportBreakdown'); breakdown.replaceChildren();
    for(const [kind, label] of [['location','Positions'],['price','Prix'],['brand','Enseignes'],['rupture','Ruptures']]) {
        const node = make('span',undefined,'chip'); node.append(make('b',display(q.pending_by_kind[kind]||0)),make('span',label)); breakdown.append(node);
    }
    set('reportHistory',display(q.verified)+' vérifiés · '+display(q.dismissed)+' classés sans suite');
    const syncFailed = ['failed','error'].includes(sync.status);
    chip('syncChip', sync.stale ? 'Données à vérifier' : syncFailed ? 'Dernier import en échec' : 'Données à jour', syncFailed ? 'error' : sync.stale ? 'warn' : 'ok');
    set('syncLast',sync.last_success_at ? dateTime(sync.last_success_at) + ' · il y a ' + elapsed(sync.age_seconds) : 'Aucune réussite enregistrée');
    set('syncRun',syncLabel(sync.status) + (sync.started_at ? ' · '+dateTime(sync.started_at) : ''));
    set('syncDuration',sync.duration_ms == null ? '—' : fmt.format(Math.round(sync.duration_ms/100)/10)+' s');
    set('syncPrices',display(sync.price_count)); set('syncErrors',display(sync.error_count));
    set('enrichmentLast',enrichment.status ? syncLabel(enrichment.status)+(enrichment.finished_at?' · '+dateTime(enrichment.finished_at):'')+(enrichment.applied_count!=null?' · '+display(enrichment.applied_count)+' appliqués':'') : 'Aucune exécution');
}
async function loadOperations() {
    opsRequest?.abort();
    const controller = new AbortController(); opsRequest = controller;
    $('operationsBody').setAttribute('aria-busy','true'); $('operationsError').hidden = true;
    set('operationsChecked','Vérification en cours…');
    const timeout=setTimeout(()=>controller.abort(),12000);
    try {
        const response=await fetch('/api/admin/overview',{signal:controller.signal,cache:'no-store'});
        if(!response.ok) throw new Error('overview');
        const data=await response.json();
        if(opsRequest!==controller) return;
        renderOperations(data);
    } catch {
        if(opsRequest!==controller) return;
        $('operationsError').hidden=false;
        set('operationsChecked','Dernière vérification en échec');
        // Explicit unavailable state instead of showing the previous values as current.
        opsKpis.forEach(id=>set(id,'—'));
        ['opsAvailable','opsBrandCoverage','opsLocationCoverage','reportHistory','syncRun','syncLast','syncDuration','syncPrices','syncErrors','enrichmentLast'].forEach(id=>set(id,'Indisponible'));
        $('brandMeter').firstElementChild.style.width='0';
        $('reportBreakdown').replaceChildren(); $('navPending').hidden=true;
        chip('reportChip','Indisponible','warn');chip('syncChip','Indisponible','warn');
    } finally {clearTimeout(timeout);if(opsRequest===controller)$('operationsBody').setAttribute('aria-busy','false');}
}
function validEvent(e) {return e && typeof e.user_id==='string' && e.user_id && typeof e.type==='string';}
function renderSummaryStats(data) {
    const users = new Set(), newUsers = new Set(), pageViewsPerUser = new Map();
    let stationViews=0;
    for(const e of data) {
        if(!validEvent(e))continue;
        users.add(e.user_id);
        if(e.type==='new_user') newUsers.add(e.user_id);
        if(e.type==='pageview') pageViewsPerUser.set(e.user_id,(pageViewsPerUser.get(e.user_id)||0)+1);
        if(e.type==='stationClick') stationViews++;
    }
    const values=[...pageViewsPerUser.values()];
    set('stat-unique-users',display(users.size));set('stat-new-users',display(newUsers.size));
    set('stat-avg-visits',values.length?new Intl.NumberFormat('fr-FR',{maximumFractionDigits:2}).format(values.reduce((a,b)=>a+b,0)/values.length):'0');
    set('stat-station-views',display(stationViews));
}
function graphSeries(data) {
    const dayMap=new Map();
    for(let d=startDate;d<=endDate;d=moveDay(d,1))dayMap.set(formatDate(d),{total:new Set(),new:new Set()});
    for(const e of data) {
        const at=asUTC(e?.timestamp);
        if(!validEvent(e)||!at)continue;
        const day=dayMap.get(dateKey(at));
        if(!day)continue;
        day.total.add(e.user_id); if(e.type==='new_user')day.new.add(e.user_id);
    }
    return [...dayMap].map(([day, counts])=>({day,total:counts.total.size,new:counts.new.size,returning:counts.total.size-counts.new.size}));
}
const NS='http://www.w3.org/2000/svg';
function svg(tag, attrs, text) {
    const elem=document.createElementNS(NS,tag);
    Object.entries(attrs).forEach(([key,value])=>elem.setAttribute(key,value));
    if(text!==undefined)elem.textContent=text;
    return elem;
}
function renderUserGraph(data) {
    const series=graphSeries(data), chart=$('chartUsers'), body=$('chartData').querySelector('tbody');
    chart.replaceChildren();body.replaceChildren();
    const rows=document.createDocumentFragment();
    for(const point of series){
        const row=make('tr');
        for(const value of [point.day,display(point.total),display(point.new),display(point.returning)])row.append(make('td',value));
        rows.append(row);
    }
    body.append(rows);
    if(!series.some(point=>point.total)){
        chart.append(make('p','Aucun visiteur enregistré sur cette période.','empty-note'));return;
    }
    // A native SVG chart, independent of external JavaScript CDNs.
    const width=Math.max(280,Math.round(chart.clientWidth||480)), height=Math.max(200,Math.round(chart.clientHeight||250));
    const left=34,right=10,top=10,bottom=28,innerW=width-left-right,innerH=height-top-bottom;
    const max=Math.max(1,...series.map(p=>p.total));
    const step=Math.max(1,Math.ceil(max/4)), ceiling=Math.ceil(max/step)*step;
    const x=i=>left+(series.length===1?innerW/2:i/(series.length-1)*innerW);
    const y=n=>top+(1-n/ceiling)*innerH;
    const element=svg('svg',{viewBox:'0 0 '+width+' '+height,role:'img','aria-label':'Évolution quotidienne des visiteurs. Les chiffres détaillés sont disponibles sous le graphique.'});
    for(let v=0;v<=ceiling;v+=step){
        element.append(svg('line',{x1:left,y1:y(v),x2:width-right,y2:y(v),class:'gridline'}));
        element.append(svg('text',{x:left-5,y:y(v)+4,'text-anchor':'end'},fmt.format(v)));
    }
    const labels=Math.min(series.length,width<350?3:6), indices=new Set(Array.from({length:labels},(_,i)=>Math.round(i/Math.max(1,labels-1)*(series.length-1))));
    for(const i of indices){element.append(svg('text',{x:x(i),y:height-6,'text-anchor':i===0?'start':i===series.length-1?'end':'middle'},shortDate.format(new Date(series[i].day+'T00:00:00Z'))));}
    for(const [key,color,stroke] of [['total','var(--admin-chart-blue)',2.5],['new','var(--admin-chart-green)',2],['returning','var(--admin-chart-gray)',1.8]]){
        element.append(svg('polyline',{points:series.map((p,i)=>x(i)+','+y(p[key])).join(' '),fill:'none','stroke-width':stroke,'stroke-linecap':'round','stroke-linejoin':'round','vector-effect':'non-scaling-stroke',stroke:color}));
        if(series.length<=30)for(let i=0;i<series.length;i++){
            const dot=svg('circle',{cx:x(i),cy:y(series[i][key]),r:2.5,fill:color});
            dot.append(svg('title',{},series[i].day+' : '+display(series[i][key])));element.append(dot);
        }
    }
    chart.append(element);
}
function renderPathTable(data) {
    const pathsByUser=new Map();
    for(const e of data){
        if(!validEvent(e)||e.type!=='pageview'||typeof e.page!=='string') continue;
        const at=asUTC(e.timestamp);
        if(!at)continue;
        const pages=pathsByUser.get(e.user_id)||[]; pages.push({page:e.page.slice(0,120),at});pathsByUser.set(e.user_id,pages);
    }
    const counts=new Map();
    for(const pages of pathsByUser.values()){
        const path=pages.sort((a,b)=>a.at-b.at).slice(0,3).map(p=>p.page);
        const key=JSON.stringify(path);counts.set(key,(counts.get(key)||0)+1);
    }
    const ranked=[...counts].sort((a,b)=>b[1]-a[1]).slice(0,8), total=pathsByUser.size;
    const tbody=$('pathsTable').querySelector('tbody');tbody.replaceChildren();
    $('pathsEmpty').hidden=!!ranked.length;
    for(const [key,count] of ranked){
        const tr=make('tr'), route=make('td',undefined,'path-flow');
        JSON.parse(key).forEach((page,i)=>{if(i)route.append(document.createTextNode(' › '));route.append(make('span',page,'path-step'));});
        tr.append(route,make('td',display(count)),make('td',pct.format(count/total)));tbody.append(tr);
    }
}
function renderGeolocPie(data) {
    const allowed=data.filter(e=>e.type==='geolocUsed').length, denied=data.filter(e=>e.type==='geolocDenied').length,total=allowed+denied;
    const target=$('geolocPie');target.replaceChildren();
    if(!total){target.append(make('p','Aucune décision de géolocalisation enregistrée.','empty-note'));return;}
    const ring=make('div',undefined,'geo-ring'); ring.style.setProperty('--allowed',allowed/total*100+'%');
    const value=make('span');value.append(make('strong',pct.format(allowed/total)),make('small','autorisations'));ring.append(value);
    const legend=make('div',undefined,'geo-legend');
    for(const [label,n,kind] of [['Activée',allowed,'allowed'],['Refusée',denied,'denied']]){
        const row=make('div');row.append(make('i',undefined,kind),make('span',label),make('b',display(n)));legend.append(row);
    }target.append(ring,legend);
}
async function renderVisitMap(params,signal) {
    visitMap?.remove();visitMap=null;
    const card=$('mapBox'),list=$('regionResults');
    card.setAttribute('aria-busy','true');list.replaceChildren();set('regionTotal','-');
    set('mapStatus','Chargement des consultations…');
    if(typeof L==='undefined'){set('mapStatus','Carte indisponible.');card.setAttribute('aria-busy','false');return;}
    try{
        const [response,boundary]=await Promise.all([
            fetch('/api/admin/station-regions?'+params,{signal,cache:'no-store'}),
            cachedRegions?Promise.resolve(cachedRegions):fetch('/static/regions.geojson',{signal}).then(r=>{if(!r.ok)throw new Error();return r.json();})
        ]);
        if(!response.ok)throw new Error();
        const data=await response.json();
        if(signal.aborted)return;
        cachedRegions=boundary;
        const counts=new Map(data.regions.map(r=>[r.code,r.count]));
        const max=Math.max(0,...counts.values()), shades=['#d9e8e4','#acd0bd','#78b991','#449d6a','#23864f'];
        const map=L.map('visitMap',{center:[46.5,2.5],zoom:5,zoomControl:true,dragging:true,scrollWheelZoom:false,attributionControl:true});
        visitMap=map;
        const layers=new Map();
        L.geoJSON(boundary,{
            style:feature=>{const n=counts.get(String(feature.properties.code))||0;return {fillColor:n?shades[Math.max(1,Math.ceil(n/max*4))]:'#d9e8e4',weight:1,color:'#719188',fillOpacity:.9};},
            onEachFeature:(feature,l)=>{const code=String(feature.properties.code),n=counts.get(code)||0;
                layers.set(code,l);l.bindTooltip(make('span',feature.properties.nom+' : '+display(n)+' consultation(s)'),{sticky:true});}
        }).addTo(map);
        map.attributionControl.setPrefix(false);map.attributionControl.addAttribution('Contours de régions');
        map.fitBounds([[41.2,-5.3],[51.3,9.7]],{padding:[5,5],animate:false,maxZoom:6});
        set('regionTotal',display(data.total));
        for(const entry of data.regions){
            const row=make('button',undefined,'region-row');row.type='button';
            row.append(make('span',entry.name),make('strong',display(entry.count)));
            row.addEventListener('click',()=>{const layer=layers.get(entry.code);if(layer)map.fitBounds(layer.getBounds(),{padding:[15,15],maxZoom:8,animate:false});});
            list.append(row);
        }
        set('mapStatus',data.total===0?'Aucune consultation mesurée sur cette période. Les clics sont comptés uniquement si la mesure détaillée est autorisée.':
            data.unmapped?display(data.unmapped)+' consultation(s) sans région identifiable.':'Régions des stations consultées, pas des visiteurs.');
    }catch{if(!signal.aborted)set('mapStatus','Carte momentanément indisponible. Actualisez les statistiques.');}
    finally{if(!signal.aborted)card.setAttribute('aria-busy','false');}
}
function resetAudience(){
    legacyKpis.forEach(id=>set(id,'—'));
    $('chartUsers').replaceChildren(make('p','Données indisponibles.','empty-note'));
    $('chartData').querySelector('tbody').replaceChildren();$('pathsTable').querySelector('tbody').replaceChildren();
    $('pathsEmpty').hidden=false;$('pathsEmpty').textContent='Données indisponibles.';
    $('geolocPie').replaceChildren(make('p','Données indisponibles.','empty-note'));
}
async function loadDeliveries(params, signal) {
    const card=$('deliveryCard');
    if(!card)return;
    card.setAttribute('aria-busy','true');
    const ids={map:'deliveryMap',overview:'deliveryOverview',about:'deliveryAbout',city:'deliveryCity'};
    $('deliveryGraph').replaceChildren();
    set('deliveryStatus','Chargement…');
    try{
        const r=await fetch('/api/admin/page-deliveries?'+params,{signal,cache:'no-store'});
        if(!r.ok)throw new Error();
        const d=await r.json();if(signal.aborted)return;
        set('deliveryTotal',display(d.total));
        const visitors=d.daily_browsers;
        set('dailyBrowsersTotal',visitors?.available_since?display(visitors.total):'–');
        set('dailyBrowsersStatus',visitors?.enabled===false?'Comptage des navigateurs désactivé sur le serveur.':visitors?.available_since?'Mesure disponible depuis le '+visitors.available_since+'.':'Pas encore de données de fréquentation quotidienne.');
        const dailyBrowserGraph=$('dailyBrowsersGraph');dailyBrowserGraph.replaceChildren();
        const browserDays=new Map((visitors?.daily||[]).map(x=>[x.day,x.count]));
        const browserMax=Math.max(1,...browserDays.values());
        if(visitors?.available_since && endDate>=startDate){
            for(let day=startDate;day<=endDate;day=moveDay(day,1)){
                const key=formatDate(day),n=browserDays.get(key)||0;
                const cell=make('div');cell.title=key+' : '+display(n)+' navigateur(s) estimé(s)';
                const bar=make('i');bar.style.height=(n/browserMax*100)+'%';cell.append(bar);dailyBrowserGraph.append(cell);
            }
        }
        for(const [key,id] of Object.entries(ids))set(id,display(d.pages[key]));
        const series=new Map(d.daily.map(x=>[x.day,x.count]));
        const max=Math.max(1,...series.values());
        if(d.total && endDate>=startDate){
            for(let day=startDate;day<=endDate;day=moveDay(day,1)){
                const key=formatDate(day),n=series.get(key)||0;
                const cell=make('div');cell.title=key+' : '+display(n)+' page(s)';
                const bar=make('i');bar.style.height=(n/max*100)+'%';cell.append(bar);$('deliveryGraph').append(cell);
            }
        }
        set('deliveryStatus',!d.enabled?'Comptage désactivé sur le serveur.':d.available_since?'Données disponibles depuis le '+d.available_since+'. Les jours antérieurs ne sont pas mesurés.':'Aucune page comptabilisée depuis l’activation du compteur.');
    }catch{if(!signal.aborted){set('deliveryTotal','—');Object.values(ids).forEach(id=>set(id,'—'));set('deliveryStatus','Comptage indisponible. Vérifiez les migrations 0011–0012.');set('dailyBrowsersTotal','–');set('dailyBrowsersStatus','Comptage indisponible.');$('dailyBrowsersGraph').replaceChildren();}}
    finally{if(!signal.aborted)card.setAttribute('aria-busy','false');}
}

async function loadAdminData(){
    updatePeriodLabel();
    const params='from='+formatDate(startDate)+'&to='+formatDate(endDate);
    window.loadProductStats(params);
    adminRequest?.abort();
    const controller=new AbortController();adminRequest=controller;
    loadDeliveries(params,controller.signal);
    const regionMap=renderVisitMap(params,controller.signal);
    $('audienceBody').setAttribute('aria-busy','true');$('audienceError').hidden=true;
    const timeout=setTimeout(()=>controller.abort(),12000);
    try{
        const response=await fetch('/api/admin/data?'+params,{cache:'no-store',signal:controller.signal});
        if(!response.ok)throw new Error('audience');
        const data=await response.json();
        if(!Array.isArray(data))throw new Error('audience format');
        if(adminRequest!==controller)return;
        $('pathsEmpty').textContent='Aucun parcours enregistré sur cette période.';
        renderSummaryStats(data);renderUserGraph(data);renderPathTable(data);renderGeolocPie(data);
    }catch{if(adminRequest===controller){$('audienceError').hidden=false;resetAudience();}}
    finally{await regionMap;clearTimeout(timeout);if(adminRequest===controller){$('audienceBody').setAttribute('aria-busy','false');if(controller.signal.aborted&&$('mapBox').getAttribute('aria-busy')==='true')set('mapStatus','Carte momentanément indisponible. Actualisez les statistiques.');$('mapBox').setAttribute('aria-busy','false');}}
}
$('prevPeriod').addEventListener('click',()=>{endDate=moveDay(startDate,-1);startDate=moveDay(endDate,1-daysRange);loadAdminData();});
$('nextPeriod').addEventListener('click',()=>{const nextEnd=moveDay(endDate,daysRange);endDate=nextEnd>parisToday()?parisToday():nextEnd;startDate=moveDay(endDate,1-daysRange);loadAdminData();});
document.querySelectorAll('.range-buttons button').forEach(button=>button.addEventListener('click',()=>{daysRange=Number(button.dataset.range);endDate=parisToday();startDate=moveDay(endDate,1-daysRange);loadAdminData();}));
$('refreshAll').addEventListener('click',()=>{loadOperations();loadAdminData();});
$('operationsRetry').addEventListener('click',loadOperations);
$('audienceRetry').addEventListener('click',loadAdminData);
let navFrame=0;
function updateNav(){
    const anchors=['#pilotage','#audience','#usage','#setup'];
    const line=Math.min(220,innerHeight*.28);
    let active=anchors[0];
    for(const id of anchors){
        const section=document.querySelector(id);
        if(section&&section.getBoundingClientRect().top<=line)active=id;
    }
    if(scrollY+innerHeight>=document.documentElement.scrollHeight-4)active=anchors.at(-1);
    document.querySelectorAll('.admin-nav a[href^="#"]').forEach(a=>{if(a.getAttribute('href')===active)a.setAttribute('aria-current','location');else a.removeAttribute('aria-current');});
}
function queueNav(){if(!navFrame)navFrame=requestAnimationFrame(()=>{navFrame=0;updateNav();});}
window.addEventListener('hashchange',queueNav);
window.addEventListener('scroll',queueNav,{passive:true});
window.addEventListener('resize',queueNav);
updateNav();
loadOperations();loadAdminData();
