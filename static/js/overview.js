trackPageView("overview");

let sessionStart = Date.now();

window.addEventListener("beforeunload", () => {
  if(!analyticsAllowed())return;
  const duration = Date.now() - sessionStart;
  const payload = {
    type: "leave",
    page: "overview",
    data: { durationMs: duration },
    userId: localStorage.getItem("userId")
  };

  navigator.sendBeacon(`${API_BASE_URL}/track`, new Blob([JSON.stringify(payload)], {
    type: "application/json"
  }));
});

const serviceIcons = {
  "Aire de camping-cars": "fa-caravan",
  "Automate CB 24/24": "fa-credit-card",
  "Bar": "fa-mug-hot",
  "Bornes électriques": "fa-bolt",
  "Boutique alimentaire": "fa-apple-alt",
  "Boutique non alimentaire": "fa-store",
  "Carburant additivé": "fa-vial",
  "DAB (Distributeur automatique de billets)": "fa-money-bill-alt",
  "Douches": "fa-shower",
  "Espace bébé": "fa-baby",
  "GNV": "fa-gas-pump",
  "Lavage automatique": "fa-car-side",
  "Lavage manuel": "fa-hands-wash",
  "Laverie": "fa-soap",
  "Location de véhicule": "fa-car",
  "Piste poids lourds": "fa-truck",
  "Relais colis": "fa-box-open",
  "Restauration sur place": "fa-utensils",
  "Restauration à emporter": "fa-hamburger",
  "Services réparation / entretien": "fa-tools",
  "Station de gonflage": "fa-wind",
  "Toilettes publiques": "fa-restroom",
  "Vente d'additifs carburants": "fa-vial",
  "Vente de fioul domestique": "fa-fire",
  "Vente de gaz domestique (Butane, Propane)": "fa-gas-pump",
  "Vente de pétrole lampant": "fa-flask",
  "Wifi": "fa-wifi"
};


// PAS TOUCHER PARTIE AU DESSUS OMFG
let fuelType = localStorage.getItem('preferredFuel') || 'E10';
const fuelSelect = document.getElementById("fuelSelect");

if (fuelSelect) {
    fuelSelect.value = fuelType;
    if(!fuelSelect.value){fuelType="E10";fuelSelect.value=fuelType;}
    fuelSelect.addEventListener("change", () => {
        fuelType = fuelSelect.value;
        trackEvent("fuelChange", { fuel: fuelType });
        localStorage.setItem('preferredFuel', fuelType);
        const msg = document.getElementById("fuelMessage");
        if (msg) {
            msg.style.display = "inline";
            setTimeout(() => msg.style.display = "none", 1500);
        }

    });
}

let currentFuel = fuelType;
let currentZoneType = 'region'; // par défaut
let currentSelectedZone = 'france'; // par défaut

async function fetchRecap(zone = 'france', fuel = 'SP95') {
  const params = new URLSearchParams({ zone, fuel });
  const res = await fetch(`${API_BASE_URL}/recap?${params}`);
  if (!res.ok) throw new Error("Erreur /recap");
  return await res.json();
}

async function fetchZonePrices(zoneType = 'region', fuel = 'SP95') {
  const params = new URLSearchParams({ zone_type: zoneType, fuel });
  const res = await fetch(`${API_BASE_URL}/recap/price?${params}`);
  if (!res.ok) throw new Error("Erreur /recap/price");
  return await res.json();
}

let overviewRevision=0,currentRecap=null;
async function loadOverviewData() {
  const revision=++overviewRevision, summary=document.getElementById("summaryBox"), chart=document.getElementById("pricePlot");
  const status=document.getElementById("overviewStatus"), retry=document.getElementById("overviewRetry");
  summary.setAttribute("aria-busy","true");chart.setAttribute("aria-busy","true");status.hidden=true;retry.hidden=true;
  try {
    const [recapData, priceZones] = await Promise.all([
      fetchRecap(currentSelectedZone, currentFuel),
      fetchZonePrices(currentZoneType, currentFuel)
    ]);
    if(revision!==overviewRevision)return;
    const values=priceZones.map(z=>z.valeur).filter(Number.isFinite);
    window.globalMinPrice = values.length?Math.min(...values):null;
    window.globalMaxPrice = values.length?Math.max(...values):null;


    updateSummary(recapData);
    await updatePriceGraph(recapData);
    if(revision!==overviewRevision)return;
    currentRecap=recapData;
    updateHistoryDates(recapData);
    updateStationDetails(recapData);
    await updateMap(priceZones,revision);
    if(revision!==overviewRevision)return;

    document.getElementById("selectedZoneTitle").textContent = currentSelectedZone === "france" ? "France" : currentSelectedZone;
  } catch (err) {
    if(revision===overviewRevision){status.textContent=currentRecap?"Statistiques momentanément indisponibles. Dernières données chargées affichées.":"Statistiques momentanément indisponibles.";status.hidden=false;retry.hidden=false;}
  } finally { if(revision===overviewRevision){summary.setAttribute("aria-busy","false");chart.setAttribute("aria-busy","false");} }
}

function updateSummary(data) {
  document.getElementById("stat-stations").textContent = Number.isFinite(data.station_count)?data.station_count.toLocaleString("fr-FR"):"–";
  document.getElementById("stat-avg-price").textContent = Number.isFinite(data.avg_price?.at(-1)) ? data.avg_price.at(-1).toLocaleString("fr-FR",{minimumFractionDigits:3,maximumFractionDigits:3}) + " €" : "—";
  document.getElementById("stat-economic").textContent = data.cheapest_ville ?? '–';
}

function formatPrice(value) {return Number.isFinite(value)?value.toLocaleString('fr-FR',{minimumFractionDigits:3,maximumFractionDigits:3})+' €':'–';}
function themeToken(name){return getComputedStyle(document.body).getPropertyValue(name).trim();}
async function updatePriceGraph(data) {
  const graph=document.getElementById('pricePlot');
  if (!data || !Array.isArray(data.date) || !data.date.length) {
    if(graph.data)Plotly.purge(graph);
    graph.textContent='Aucun historique disponible pour cette zone.';return;
  }
  if(!graph.data)graph.textContent='';
  const dates=data.date;
  const color={min:themeToken('--cheap'),avg:themeToken('--normal'),max:themeToken('--expensive')};
  const lines=[['max_price','Maximum',color.max],['avg_price','Moyenne',color.avg],['min_price','Minimum',color.min]].map(([key,name,c])=>({x:dates,y:data[key],name,mode:'lines+markers',line:{color:c,width:2.5,shape:'linear'},marker:{size:4},hovertemplate:'%{y:.3f} €/L<extra>'+name+'</extra>'}));
  await Plotly.react(graph,lines,{
    hovermode:'x unified',margin:{t:8,l:43,r:12,b:33},showlegend:false,
    yaxis:{gridcolor:themeToken('--grid'),range:[0,2.5],ticksuffix:' €',tickfont:{size:11},fixedrange:true},
    xaxis:{gridcolor:themeToken('--grid'),tickformat:'%d/%m',nticks:5,tickfont:{size:11},fixedrange:true},
    paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',font:{color:themeToken('--map-ink'),family:'Inter, sans-serif',size:12},
    hoverlabel:{bgcolor:themeToken('--map-surface'),bordercolor:themeToken('--grid'),font:{color:themeToken('--map-ink')}}
  },{responsive:true,displayModeBar:false,displaylogo:false});
  graph.removeAllListeners?.('plotly_click');
  graph.on('plotly_click',event=>{
    const index=event.points[0]?.pointIndex;if(!Number.isInteger(index))return;
    document.getElementById('historyDate').value=String(index);window.FuelPicker?.sync(document.getElementById('historyDate'));updateStationDetails(data,index);
  });
}
function dateLabel(date){const d=new Date(date);return Number.isNaN(d.getTime())?String(date||''):d.toLocaleDateString('fr-FR',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});}
function updateHistoryDates(data){
  const select=document.getElementById('historyDate');select.replaceChildren();
  (data.date||[]).forEach((date,index)=>select.append(new Option(dateLabel(date),String(index))));
  if(select.options.length)select.selectedIndex=select.options.length-1;
  else select.append(new Option('Aucun relevé','-1'));
  select.disabled=!data.date?.length;
}
function updateStationDetails(data, day=-1){
  const lastDate=data.date?.at(day),history=data.history?.[lastDate];
  document.getElementById('extremeDate').textContent=lastDate?dateLabel(lastDate):'';
  for(const [id,title,record] of [['moins','Station la moins chère',history?.min],['plus','Station la plus chère',history?.max]]){
    const box=document.getElementById(id);box.replaceChildren();
    const h=document.createElement('h3');h.textContent=title;
    const price=document.createElement('div');price.className='extreme-price';price.textContent=formatPrice(record?.prix);
    const addr=document.createElement('p');addr.className='address muted';addr.textContent=[record?.adresse,record?.ville].filter(Boolean).join(', ')||'Aucune donnée pour cette date.';
    box.append(h,price,addr);
    const services=document.createElement('div');services.className='station-services';services.innerHTML=parseServices(record?.services);if(services.childElementCount)box.append(services);
  }
}
function parseServices(serviceStr) {
  try {
    const parsed = JSON.parse(serviceStr);
    const servicesArray = Array.isArray(parsed.service) ? parsed.service : [parsed.service];

    return servicesArray.map(s => {
      const icon = serviceIcons[s];
      const safeLabel = String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
      if (!icon) return '';

      return `
        <div class="service-icon" title="${safeLabel}" aria-label="${safeLabel}">
          <i class="fas ${icon}"></i>

        </div>
      `;
    }).join('');
  } catch (err) {
    return '';
  }
}


let map;
let geoLayer;
let priceZones = [];

function createMap() {
  map = L.map('statMap', {
    center: [46.5, 2.5], // Centre France
    zoom: 5,
    minZoom: 4,
    maxBounds: [[41, -5], [51.5, 10]],
    maxBoundsViscosity: 1.0,
    zoomControl: false,
    scrollWheelZoom:false,
    zoomAnimation:!matchMedia('(prefers-reduced-motion: reduce)').matches,
    attributionControl: true
  });

  window.FuelMapProvider.add(map);
  L.control.zoom({position:"topright"}).addTo(map);
  map.fitBounds([[41.3,-5.1],[51.2,9.7]],{padding:[12,12],animate:false});
}

async function loadGeoJson(type,revision) {
  const file=type==='region'?'/static/regions.geojson':'/static/departements.geojson';
  const res=await fetch(file);if(!res.ok)throw new Error('Données géographiques indisponibles');
  const geojson=await res.json();if(revision!==overviewRevision)return;
  if(geoLayer)map.removeLayer(geoLayer);
  geoLayer=L.geoJSON(geojson,{style:styleFeature,onEachFeature}).addTo(map);
  const select=document.getElementById('zoneSelect');
  select.replaceChildren(new Option('France entière','france'));
  const names=[...new Set(geojson.features.map(f=>f.properties.nom).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'fr'));
  names.forEach(name=>select.append(new Option(name,name)));
  select.value=currentSelectedZone;
}
function styleFeature(feature) {
  const name = feature.properties.nom; // On suppose propriété 'nom'
  const matching = priceZones.find(p => p.nom === name);
  const value = matching ? matching.valeur : null;

  return {
    fillColor: getColor(value),
    opacity: 1,
    color: currentSelectedZone===name?'#193e48':'#fff',
    weight: currentSelectedZone===name?2.5:1,
    fillOpacity: 0.64
  };
}

function getColor(price) {
    if(!Number.isFinite(price)||!Number.isFinite(window.globalMinPrice)||!Number.isFinite(window.globalMaxPrice))return '#89989c';
    if(window.globalMinPrice===window.globalMaxPrice)return '#254c91';
    const ratio=(price-window.globalMinPrice)/(window.globalMaxPrice-window.globalMinPrice);
    return ratio<1/3?'#087f4f':ratio>2/3?'#c63842':'#254c91';
}
function onEachFeature(feature, layer) {
  const name = feature.properties.nom;
  const matching = priceZones.find(p => p.nom === name);

  const tooltip=document.createElement('span');tooltip.textContent=`${name} · ${formatPrice(matching?.valeur)}`;layer.bindTooltip(tooltip,{sticky:true});

  layer.on({
    click: () => {
      currentSelectedZone = name;
      loadOverviewData(); // Recharge tout
    }
  });
}

async function updateMap(zones,revision) {
  priceZones = zones; // Stockage global
  await loadGeoJson(currentZoneType,revision);
}

createMap()

// Filtres
const zoneSelect=document.getElementById('zoneSelect');
window.FuelPicker?.enhance(fuelSelect,'Carburant');
window.FuelPicker?.enhance(zoneSelect,'Zone géographique',{searchable:true});
window.FuelPicker?.enhance(document.getElementById('historyDate'),'Date du relevé');
zoneSelect.addEventListener('change',()=>{currentSelectedZone=zoneSelect.value;loadOverviewData();});
document.getElementById('historyDate').addEventListener('change',event=>{if(currentRecap)updateStationDetails(currentRecap,Number(event.target.value));});
matchMedia('(prefers-color-scheme: dark)').addEventListener('change',()=>{if(currentRecap)updatePriceGraph(currentRecap);});
document.getElementById("fuelSelect").addEventListener("change", e => {
  currentFuel = e.target.value;
  loadOverviewData();
});

document.getElementById("regionButton").addEventListener("click", () => {
  currentZoneType = "region"; currentSelectedZone="france";
  document.getElementById("regionButton").setAttribute("aria-pressed","true");document.getElementById("departementButton").setAttribute("aria-pressed","false");
  loadOverviewData();
});

document.getElementById("departementButton").addEventListener("click", () => {
  currentZoneType = "departement"; currentSelectedZone="france";
  document.getElementById("regionButton").setAttribute("aria-pressed","false");document.getElementById("departementButton").setAttribute("aria-pressed","true");
  loadOverviewData();
});

// Démarrage
document.getElementById("overviewRetry").addEventListener("click",loadOverviewData);
loadOverviewData();
