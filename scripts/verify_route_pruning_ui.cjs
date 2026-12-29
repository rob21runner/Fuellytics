const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const origin=process.argv[2]||'http://127.0.0.1:8010',departure={lat:43.54,lon:5.28};
(async()=>{
 const browser=await chromium.launch({headless:true}),report=[];
 try{
  for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
   const context=await browser.newContext({viewport,geolocation:{latitude:departure.lat,longitude:departure.lon},permissions:['geolocation']});
   const page=await context.newPage(),calls=[],errors=[];let selectedClosed=false,selectedFar=false,allClosed=false;
   page.on('pageerror',e=>errors.push(e.message));
   const rows=()=>[{id:1,km:.2,price:2.359},{id:2,km:3.5,price:2.25},{id:3,km:7,price:2.25},{id:4,km:8,price:2.25},{id:5,km:9,price:2.25},{id:6,km:.1,price:1.5}].map(s=>({...s,lat:departure.lat+s.km/111.195,lon:departure.lon,brand:'Station '+s.id,fuel:'E10',is_sold:true,available:true,price_stale:false,freshness:'fresh',price_updated_at:new Date().toISOString(),opening_state:allClosed||s.id===6||(s.id===1&&selectedClosed)?'closed':'open',opening_label:allClosed||s.id===6||(s.id===1&&selectedClosed)?'Fermée selon les horaires':'Automate 24h/24'}));
   await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.origin===origin){
     if(u.pathname==='/track')return route.fulfill({json:{status:'ok'}});
     if(u.pathname==='/stations')return route.fulfill({json:rows(),headers:{'Cache-Control':'no-store'}});
     if(u.pathname==='/stations/1'){
      const s=rows()[0];return route.fulfill({json:{id:1,brand:s.brand,address:'Test',city:'Ventabren',location:{lat:s.lat,lon:s.lon},fuels:[s],history:{E10:[]},services:[],opening_hours:null,opening_state:s.opening_state,opening_label:s.opening_label},headers:{'Cache-Control':'no-store'}});
     }
     return route.continue();
    }
    if(u.hostname==='routing.openstreetmap.de'){
     const coords=u.pathname.split('/').at(-1).split(';').map(p=>p.split(',').map(Number));
     const s=rows().reduce((a,b)=>Math.abs(a.lat-coords[1][1])<Math.abs(b.lat-coords[1][1])?a:b);
     calls.push(s.id);const km=s.id===1?(selectedFar?20:1):s.id===2?10:s.km*2.5;
     return route.fulfill({json:{code:'Ok',routes:[{distance:km*1000,duration:km*90,legs:[{},{}],geometry:{type:'LineString',coordinates:coords}}]}});
    }
    if(['unpkg.com','cdnjs.cloudflare.com'].includes(u.hostname))return route.continue();
    return route.fulfill({status:204,body:''});
   });
   await page.goto(origin,{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>!!document.querySelector('.leaflet-control-zoom'));
   await page.evaluate(async()=>{fuelSelect.value=FuelMap.names.E10;fuelSelect.dispatchEvent(new Event('change'));await fetchHistory(1);});
   await page.locator('.trip-open').click();await page.getByRole('combobox',{name:'Rayon'}).click();await page.getByRole('option',{name:'20 km',exact:true}).click();
   await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();
   assert.deepEqual(calls,[1,2]);assert.equal(await page.locator('.trip-ranking').count(),2);
   assert.ok((await page.locator('.trip-ranking').allTextContents()).every(t=>!t.includes('Station 6')));
   assert.match(await page.locator('.trip-closed-reference').textContent(),/Station 6/);
   assert.match(await page.locator('.trip-closed-reference').textContent(),/vol d’oiseau/);
   selectedClosed=true;
   await page.evaluate(async()=>{await fetchHistory(1);});
   assert.match(await page.locator('.station-header .opening-status').textContent(),/Fermée/);
   await page.locator('.trip-open').click();assert.match(await page.locator('.trip-exclusion').textContent(),/fermée/);
   await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();
   assert.equal(await page.locator('.trip-ranking').count(),1);
   assert.match(await page.locator('.trip-ranking').textContent(),/Station 2/);
   assert.match(await page.locator('.trip-ranking .opening-status').textContent(),/24h/);
   assert.match(await page.locator('.trip-closed-reference').textContent(),/Fermée/);
   assert.deepEqual(calls,[1,2],'Closed station is not routed; remaining trip reuses cache');
   selectedClosed=false;selectedFar=true;
   await page.evaluate(()=>{navigator.geolocation.getCurrentPosition=ok=>ok({coords:{latitude:43.5399,longitude:5.28}});});
   await page.evaluate(async()=>{await fetchHistory(1);});
   await page.locator('.trip-open').click();await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();
   assert.deepEqual(calls,[1,2,1,2]);assert.equal(await page.locator('.trip-ranking').count(),1);
   assert.match(await page.locator('.trip-ranking').textContent(),/Station 2/);
   assert.match(await page.locator('.trip-saving').textContent(),/Station 2 est ouverte/);
   assert.match(await page.locator('.station-header').textContent(),/Station 1/);
   allClosed=true;
   await page.evaluate(async()=>{await fetchHistory(1);});
   await page.locator('.trip-open').click();await page.locator('.trip-submit').click();await page.locator('.trip-saving').waitFor();
   assert.match(await page.locator('.trip-saving').textContent(),/Aucune alternative/);
   assert.equal(await page.locator('.trip-ranking').count(),0);
   assert.match(await page.locator('.trip-closed-reference').textContent(),/Station 6/);
   assert.deepEqual(calls,[1,2,1,2],'No routing when every station is closed');
   await page.locator('.trip-closed-reference').scrollIntoViewIfNeeded();
   await page.screenshot({path:`.private/pruned-routes-${viewport.width}.png`});
   assert.deepEqual(errors,[]);report.push({viewport,first_comparison_routes:2,dominated_skipped:3,closed_stations_not_routed:true,cheapest_closed_retained:true,measured_worse_recommendation_removed:true,selected_cost_retained:true,all_closed_without_routing:true,open_replacement:true,cache_reused:true,errors});
   await context.close();
  }
  fs.writeFileSync('benchmarks/route-pruning-ui.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
