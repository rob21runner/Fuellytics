const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');const path=require('node:path');
const origin=process.argv[2]||'http://127.0.0.1:8128',style=process.argv[3]||'liberty',out=process.argv[4];
(async()=>{const browser=await chromium.launch({headless:true,args:['--enable-webgl','--use-angle=swiftshader','--enable-unsafe-swiftshader']});try{
 for(const [name,width,height,mobile,failure] of [['desktop',1440,900,false,null],['iphone',402,874,true,null],['no-webgl',402,874,true,'no-webgl'],['no-style',402,874,true,'no-style']]){
  const context=await browser.newContext({viewport:{width,height},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:mobile?3:1,permissions:['geolocation'],geolocation:{latitude:43.5297,longitude:5.4474,accuracy:8}});
  const page=await context.newPage();const network=[],errors=[];await page.addInitScript(()=>{window.cspViolations=[];document.addEventListener('securitypolicyviolation',e=>cspViolations.push([e.violatedDirective,e.blockedURI]));});page.on('pageerror',err=>errors.push(err.message));page.on('response',res=>{if(res.url().includes('tiles.openfreemap.org')||res.url().includes('data.geopf.fr'))network.push({url:res.url(),status:res.status()});});
  if(failure==='no-webgl')await page.addInitScript(()=>{const original=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(type,...args){if(type==='webgl2'||type==='webgl')return null;return original.call(this,type,...args);}});
  await page.route('**/*',async route=>{const u=new URL(route.request().url());if(failure==='no-style'&&u.hostname==='tiles.openfreemap.org'&&u.pathname.startsWith('/styles/'))return route.abort();if(u.origin!==origin)return route.continue();
    if(u.pathname==='/'&&route.request().isNavigationRequest()){const response=await route.fetch();return route.fulfill({response,headers:{...response.headers(),'content-security-policy':"default-src 'self'; script-src 'self' 'unsafe-inline' https://unpkg.com https://cdnjs.cloudflare.com; style-src 'self' 'unsafe-inline' https://unpkg.com https://cdnjs.cloudflare.com https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com; img-src 'self' data: blob: https://tiles.openfreemap.org https://data.geopf.fr https://unpkg.com; connect-src 'self' https://tiles.openfreemap.org https://data.geopf.fr https://geo.api.gouv.fr; worker-src 'self'; object-src 'none'"}});}
    if(u.pathname==='/recap')return route.fulfill({json:{station_count:100,date:['2026-12-25'],min_price:[1.5],avg_price:[1.7],max_price:[1.9],history:{}}});
    if(u.pathname==='/recap/price')return route.fulfill({json:[{nom:'Bretagne',valeur:1.75},{nom:'Île-de-France',valeur:1.9}]});
    if(u.pathname==='/map/zones')return route.fulfill({json:{zones:[],stale:false,updated_at:null}});
    if(u.pathname==='/stations')return route.fulfill({json:[]});
    if(u.pathname==='/monetization/status')return route.fulfill({json:{ad_free:false,campaign:null}});
    if(u.pathname.startsWith('/track'))return route.fulfill({json:{}});return route.continue();});
  let start=Date.now();await page.goto(origin,{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>typeof map!=='undefined'&&map.getZoom()===13&&!!document.querySelector('.user-location-dot'));
  if(style==='raster'||failure){await page.waitForFunction(()=>document.querySelector('#map').dataset.basemap==='raster');assert.equal(await page.locator('#map').getAttribute('data-basemap-reason'),failure==='no-style'?'vector-init-failed':failure==='no-webgl'?'webgl-unavailable':'configured');await page.waitForFunction(()=>{let raster;map.eachLayer(l=>{if(l instanceof L.TileLayer)raster=l});return raster&&!raster.isLoading()&&document.querySelectorAll('.leaflet-tile-loaded').length>0});console.log(JSON.stringify({name,style,raster:await page.locator('#map').getAttribute('data-basemap-reason'),http:network.filter(n=>n.status===200).length,ms:Date.now()-start,errors}));}
  else {
    await page.waitForFunction(()=>document.querySelector('#map').dataset.basemap!=='loading',{},{timeout:20000});
    const mode=await page.locator('#map').getAttribute('data-basemap');assert.equal(mode,'openfreemap',JSON.stringify({name,reason:await page.locator('#map').getAttribute('data-basemap-reason'),network:network.slice(0,20),errors}));
    await page.waitForFunction(()=>{let gl;map.eachLayer(l=>{if(l.getMaplibreMap)gl=l.getMaplibreMap()});return gl?.areTilesLoaded()&&gl?.isStyleLoaded()&&Math.abs(gl.getCenter().lng-5.4474)<.001;});
    const proof=await page.evaluate(()=>{let gl;map.eachLayer(l=>{if(l.getMaplibreMap)gl=l.getMaplibreMap()});const c=gl.getCanvas(),r=c.getBoundingClientRect();const station=L.marker([43.538,5.451],{icon:icon({brand:'TotalEnergies',available:true,price:1.689})}).addTo(map);window.fixtureStation=station; const dot=document.querySelector('.user-location-dot').getBoundingClientRect();return {style:gl.getStyle().name,tiles:gl.areTilesLoaded(),canvas:[c.width,c.height],css:[r.width,r.height],dot:[dot.width,dot.height],center:gl.getCenter(),zoom:gl.getZoom(),layers:gl.getStyle().layers.length,features:gl.queryRenderedFeatures().length,attribution:document.querySelector('.leaflet-control-attribution').innerText,station:!!station.getElement()};});
    assert.ok(proof.layers>10&&proof.features>0&&proof.dot[0]===20&&proof.station&&proof.attribution.includes('OpenMapTiles')&&proof.attribution.includes('OpenStreetMap'),JSON.stringify(proof));
    assert.ok(network.some(n=>n.status===200&&/styles\//.test(n.url))&&network.some(n=>n.status===200&&/\.pbf(?:\?|$)/.test(n.url)),JSON.stringify(network.slice(0,20)));
    const elapsed=Date.now()-start;
    await page.evaluate(()=>document.querySelector('.map-message').hidden=true);if(out)await page.screenshot({path:path.join(out,`fuel-map-${style}-${name}.png`)});
    await page.locator('.leaflet-control-zoom-in').click();await page.waitForFunction(()=>map.getZoom()===14&&!map._animatingZoom);await page.waitForFunction(()=>{let gl;map.eachLayer(l=>{if(l.getMaplibreMap)gl=l.getMaplibreMap()});return gl?.areTilesLoaded()&&gl.getZoom()===13});
    await page.evaluate(()=>map.panBy([40,25],{animate:false}));await page.waitForFunction(()=>{let gl;map.eachLayer(l=>{if(l.getMaplibreMap)gl=l.getMaplibreMap()});return Math.abs(gl.getCenter().lng-map.getCenter().lng)<.001});
    await page.locator('#locateMe').click();await page.waitForFunction(()=>Math.abs(map.getCenter().lng-5.4474)<.0002&&map.getZoom()===14);
    console.log(JSON.stringify({name,style,proof,elapsed,successfulResponses:network.filter(n=>n.status===200).length,errors}));
  }
  if(out&&style==='raster'&&name==='desktop'){await page.evaluate(()=>document.querySelector('.map-message').hidden=true);await page.waitForTimeout(300);await page.screenshot({path:path.join(out,'fuel-map-raster-desktop.png')});}
  assert.deepEqual(errors,[]);assert.deepEqual(await page.evaluate(()=>cspViolations),[]);
  if(name==='desktop'&&style==='liberty'){
    await page.goto(origin+'/overview',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>document.querySelector('#statMap').dataset.basemap==='openfreemap'&&document.querySelector('#pricePlot').data?.length===3&&document.querySelector('#zoneSelect').options.length>1,{}, {timeout:30000});
    const overview=await page.evaluate(()=>({provider:document.querySelector('#statMap').dataset.basemap,zones:geoLayer.getLayers().length,chart:document.querySelector('#pricePlot').data.length}));assert.ok(overview.zones>0&&overview.chart===3);console.log(JSON.stringify({overview}));
  }
  await context.close();
  if(style==='raster'||style==='bright')break;
 }
}finally{await browser.close()}})().catch(err=>{console.error(err);process.exitCode=1;});
