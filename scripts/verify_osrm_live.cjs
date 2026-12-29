/* Five real browser-side OSRM routes with synthetic public coordinates. */
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const origin=process.argv[2]||'http://127.0.0.1:8010';
const missingPrice=process.argv.includes('--missing-price');
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const context=await browser.newContext({viewport:{width:1440,height:900},geolocation:{latitude:43.54,longitude:5.28},permissions:['geolocation']});
  const page=await context.newPage(),calls=[],http=[],errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{const u=new URL(r.url());if(['routing.openstreetmap.de','data.geopf.fr'].includes(u.hostname))calls.push({host:u.hostname,started:Date.now(),method:r.method()});});
  page.on('response',r=>{if(new URL(r.url()).hostname==='routing.openstreetmap.de')http.push(r.status());});
  await page.route('**/*',route=>{
   const u=new URL(route.request().url());
   if(u.origin===origin){if(u.pathname==='/track')return route.fulfill({json:{status:'ok'}});return route.continue();}
   if(['unpkg.com','cdnjs.cloudflare.com','routing.openstreetmap.de','data.geopf.fr'].includes(u.hostname))return route.continue();
   return route.fulfill({status:204,body:''});
  });
  const rows=await(await page.request.get(origin+'/stations?x_min=5.15&x_max=5.4&y_min=43.4&y_max=43.65&fuel=E10&include_address=true')).json();
  const target=rows.find(s=>s.available&&!s.price_stale&&s.opening_state==='open')||rows.find(s=>s.available&&!s.price_stale&&s.opening_state!=='closed');assert.ok(target);
  const detail=await(await page.request.get(origin+'/stations/'+(missingPrice?13122001:target.id))).json();
  await page.goto(origin,{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>!!document.querySelector('.leaflet-control-zoom'));
  await page.evaluate(async d=>{
   fuelSelect.value=FuelMap.names.E10;fuelSelect.dispatchEvent(new Event('change'));
   map.setView([d.location.lat,d.location.lon],14,{animate:false});await fetchStations(true);await fetchHistory(d.id);
  },detail);
  await page.locator('.trip-open').click();
  await page.evaluate(()=>{const compare=FuelTripRouting.compare;FuelTripRouting.compare=async(...args)=>{const result=await compare(...args);window.tripQA=result;return result;};});
  assert.equal(await page.locator('.trip-form select').count(),2,'No routing provider selector');
  assert.equal(calls.length,0,'No coordinates sent before the explicit comparison');
  await page.getByRole('combobox',{name:'Rayon'}).click();await page.getByRole('option',{name:'20 km',exact:true}).click();
  await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor({timeout:30000});
  assert.match(await page.locator('.trip-mode').textContent(),/routiers/);
  const routeCount=calls.length;assert.ok(routeCount>=1&&routeCount<=5);
  const rankedCount=await page.locator('.trip-ranking').count();assert.ok(rankedCount>=1&&rankedCount<=routeCount);
  if(missingPrice){
   const result=await page.evaluate(()=>window.tripQA);
   assert.equal(result.selected.id,13122001);assert.equal(result.selected.comparison_price_is_old,true);
   assert.ok(result.selected.price>0);assert.equal(result.selected.available,false);
   assert.ok((await page.locator('.trip-price-warning').allTextContents()).some(t=>t.includes('tarifs anciens')));
  }
  assert.ok(calls.every(c=>c.host==='routing.openstreetmap.de'&&c.method==='GET'));
  for(let i=1;i<calls.length;i++)assert.ok(calls[i].started-calls[i-1].started>=1000);
  assert.deepEqual(http,Array(routeCount).fill(200));
  assert.ok((await page.locator('.leaflet-control-attribution').textContent()).includes('OSRM/FOSSGIS'));
  await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();assert.equal(calls.length,routeCount,'Route cache reused');
  await page.setViewportSize({width:390,height:844});
  if(!await page.locator('#historyBox').evaluate(n=>n.classList.contains('expanded')))await page.locator('#panelHandle').click();
  await page.locator('.trip-ranking').last().scrollIntoViewIfNeeded();
  const card=await page.locator('.trip-ranking').last().boundingBox(),actions=await page.locator('#stationActions').boundingBox();
  assert.ok(card.y+card.height<=actions.y+1,'All five cards reachable on mobile');
  assert.deepEqual(errors,[]);
  await page.screenshot({path:'.private/osrm-live-mobile.png'});
  const report={checked_at:new Date().toISOString(),mocked_routing:false,synthetic_origin:true,opened_station_id:detail.id,last_known_price_comparison:missingPrice,provider:'osrm-fossgis',routes:routeCount,http,minimum_spacing_ms:routeCount>1?Math.min(...calls.slice(1).map((c,i)=>c.started-calls[i].started)):null,all_mobile_cards_reachable:true,cache_reused:true,errors};
  fs.writeFileSync(missingPrice?'benchmarks/osrm-missing-price-live.json':'benchmarks/osrm-live.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
 }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
