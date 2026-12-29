const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch({headless:true}),results=[];
 try{
  for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
   const context=await browser.newContext({viewport,geolocation:{latitude:43.54,longitude:5.28},permissions:['geolocation']});
   const page=await context.newPage(),errors=[],posts=[],tracking=[],routes=[],requests=[];let providerFails=false;
   page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',async route=>{
    const request=route.request(),u=new URL(request.url());
    if(u.origin===origin){
     if(request.method()==='POST')posts.push({path:u.pathname,body:request.postDataJSON()});
     if(u.pathname==='/track'){tracking.push(request.postDataJSON());return route.fulfill({json:{status:'ok'}});}
     return route.continue();
    }
    if(u.hostname==='routing.openstreetmap.de'){
     requests.push({url:request.url(),method:request.method(),time:Date.now()});
     assert.equal(request.method(),'GET');
     routes.push(request.url());
     if(providerFails)return route.fulfill({status:503,json:{error:'Unavailable'}});
     const coords=u.pathname.split('/').at(-1).split(';').map(p=>p.split(',').map(Number)),[a,b]=coords;
     assert.deepEqual(coords[0],coords[2]);
     const km=Math.hypot((a[0]-b[0])*81,(a[1]-b[1])*111)*2.8;
     return route.fulfill({json:{code:'Ok',routes:[{distance:km*1000,duration:km*90,legs:[{},{}],geometry:{type:'LineString',coordinates:[a,b,a]}}]}});
    }
    if(['unpkg.com','cdnjs.cloudflare.com'].includes(u.hostname))return route.continue();
    return route.fulfill({status:204,body:''});
   });
   await page.goto(origin,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>typeof map!=='undefined'&&typeof FuelTripRouting!=='undefined');
   const nearby=await (await page.request.get(origin+'/stations?x_min=5.15&x_max=5.4&y_min=43.4&y_max=43.65&fuel=E10')).json();
   const target=nearby.find(s=>s.available&&!s.price_stale);assert.ok(target,'A current priced station is needed for the cost comparison');
   const detail=await (await page.request.get(origin+'/stations/'+target.id)).json();
   const fuel=detail.fuels.find(f=>f.available&&!f.price_stale)?.fuel;assert.ok(fuel);
   await page.evaluate(async({d,f})=>{
    fuelSelect.value=FuelMap.names[f];fuelSelect.dispatchEvent(new Event('change'));
    map.setView([d.location.lat,d.location.lon],14,{animate:false});await fetchStations(true);await fetchHistory(d.id);
   },{d:detail,f:fuel});
   await page.locator('.trip-open').waitFor();assert.equal(requests.length,0,'No IGN request before explicit calculation');
   assert.equal(await page.locator('.trip-open').textContent(),'Comparer');
   for(const colorScheme of ['light','dark']){
    await page.emulateMedia({colorScheme});
    const close=await page.locator('#closeStation').evaluate(n=>{const s=getComputedStyle(n);return {background:s.backgroundColor,radius:s.borderRadius,shadow:s.boxShadow};});
    assert.equal(close.background,'rgba(0, 0, 0, 0)');assert.equal(close.radius,'0px');assert.equal(close.shadow,'none');
   }
   await page.emulateMedia({colorScheme:'light'});
   await page.click('.trip-open');assert.equal(requests.length,0,'Opening the calculator does not contact IGN');
   await page.locator('.trip-form input').nth(0).fill('6.5');await page.locator('.trip-form input').nth(1).fill('40');
   await page.getByRole('combobox',{name:'Rayon'}).click();await page.getByRole('option',{name:'20 km',exact:true}).click();
   assert.equal(await page.locator('.trip-form select').count(),2,'No provider selection');
   await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor({timeout:25000});
   const routeCount=routes.length;assert.ok(routeCount>=1&&routeCount<=5);assert.equal(new Set(routes).size,routeCount);
   assert.match(await page.locator('.trip-mode').textContent(),/routiers/);
   const rankedCount=await page.locator('.trip-ranking').count();assert.ok(rankedCount>=1&&rankedCount<=routeCount);
   assert.equal(await page.locator('.trip-submit').textContent(),'Comparer');
   assert.ok(!(await page.locator('.trip-output').textContent()).includes('stations sélectionnées parmi'));
   assert.equal(await page.locator('.trip-output a').count(),0,'No technical credits below results');
   assert.ok((await page.locator('.leaflet-control-attribution').textContent()).includes('OSRM/FOSSGIS'));
   await page.locator('.trip-ranking').last().scrollIntoViewIfNeeded();
   const lastCard=await page.locator('.trip-ranking').last().boundingBox(),actions=await page.locator('#stationActions').boundingBox();
   assert.ok(lastCard.y+lastCard.height<=actions.y+1,'The fifth station can be reached above fixed actions');
   for(let i=1;i<requests.length;i++)assert.ok(requests[i].time-requests[i-1].time>=300);
   assert.ok(!posts.some(p=>p.path==='/trips/compare'));
   assert.ok(!/latitude|longitude/.test(JSON.stringify(tracking)));
   const stored=await page.evaluate(()=>JSON.parse(localStorage.getItem('fuellytics.vehicle.v1')));
   assert.equal(stored.liters,40);assert.ok(!('latitude'in stored)&&!('longitude'in stored));
   // An identical second calculation must reuse all five device-side routes.
   await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();assert.equal(routes.length,routeCount);
   await page.locator('.gps-choice summary').click();
   for(const name of ['Google Maps','Waze','Apple Plans'])assert.ok(await page.getByRole('link',{name,exact:true}).count());
   await page.locator('.gps-choice summary').click();
   await page.locator('.trip-output').screenshot({path:`.private/trip-results-${viewport.width}.png`});
   await page.evaluate(()=>Object.defineProperty(navigator,'geolocation',{configurable:true,value:{getCurrentPosition:(ok,fail)=>fail({code:1})}}));
   await page.locator('.trip-submit').click();await page.locator('.trip-error').waitFor();assert.match(await page.locator('.trip-error').textContent(),/centre de la carte/);
   await page.getByRole('combobox',{name:'Point de départ'}).click();await page.getByRole('option',{name:'Centre de la carte',exact:true}).click();
   await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();assert.match(await page.locator('.trip-mode').textContent(),/routiers/);
   // A different explicit departure bypasses old route cache; failed IGN is visibly estimated.
   providerFails=true;
   await page.evaluate(()=>map.setView([43.55,5.29],14,{animate:false}));
   await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();
   assert.match(await page.locator('.trip-mode').textContent(),/vol d’oiseau/);
   assert.ok((await page.locator('.trip-notice').allTextContents()).some(text=>text.includes('OSRM')&&text.includes('indisponible')));
   assert.equal(await page.locator('.trip-submit').textContent(),'Comparer');
   assert.deepEqual(errors,[]);
   assert.ok(!posts.some(p=>p.path==='/trips/compare'));
   results.push({viewport,postgresql_prices:true,osrm_mocked:true,no_provider_selector:true,route_count:routeCount,at_most_five_routes:true,all_cards_reachable:true,direct_browser_calls:true,no_server_comparison:true,cache_reused:true,denied_location_fallback:true,provider_failure_explicit:true,page_errors:errors});
   await context.close();
  }
  fs.writeFileSync('benchmarks/trip-ui.json',JSON.stringify(results,null,2)+'\n');console.log(JSON.stringify(results));
 }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
