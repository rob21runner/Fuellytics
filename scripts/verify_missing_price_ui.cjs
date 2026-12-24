const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const origin=process.argv[2]||'http://127.0.0.1:8010';
(async()=>{
 const browser=await chromium.launch({headless:true}),results=[];
 try{
  for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
   const context=await browser.newContext({viewport});
   const page=await context.newPage(),errors=[];
   page.on('pageerror',e=>{errors.push(e.message);console.error('Browser:',e.message);});
   await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.origin===origin){if(u.pathname==='/track')return route.fulfill({json:{status:'ok'}});return route.continue();}
    if(['unpkg.com','cdnjs.cloudflare.com'].includes(u.hostname))return route.continue();
    return route.fulfill({status:204,body:''});
   });
   const detail=await(await page.request.get(origin+'/stations/13122001')).json();
   const selected=detail.fuels.find(f=>f.fuel==='E10');
   assert.equal(selected.availability_state,'unknown');assert.equal(selected.price,null);
   assert.ok(selected.last_known_price>0);assert.equal(selected.available,false);
   await page.goto(origin,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>typeof window.FuelMap!=='undefined' && !!document.querySelector('.leaflet-control-zoom'));
   await page.evaluate(async d=>{
    fuelSelect.value=FuelMap.names.E10;fuelSelect.dispatchEvent(new Event('change'));
    ruptureFilter.checked=true;
    map.setView([d.location.lat,d.location.lon],15,{animate:false});await fetchStations(true);
   },detail);
   const marker=page.locator('[data-station-id="13122001"]');
   assert.equal(await marker.count(),0,'Unknown prices are hidden with the rupture filter');
   await page.locator('#showFilters').click();
   await page.uncheck('#hideRuptures');
   await page.getByRole('button',{name:'Appliquer',exact:true}).click();
   await marker.waitFor();assert.equal(await marker.locator('.station-pin.unknown').count(),1);
   assert.ok(!(await marker.textContent()).includes('Rupture'));
   await marker.click();await page.locator('.selected-fuel').waitFor();
   const hero=await page.locator('.selected-fuel').textContent();
   assert.match(hero,/Disponibilité inconnue/);assert.match(hero,/Dernier prix connu/);
   assert.ok(!hero.includes('Prix ancien'));assert.ok(!hero.includes('Non distribué'));
   assert.ok(await page.locator('.trip-open').isEnabled());
   await page.locator('.trip-open').click();
   assert.ok(await page.locator('.trip-submit').isVisible());
   assert.equal(await page.locator('.trip-exclusion').count(),0);
   assert.match(await page.locator('.trip-price-warning').textContent(),/dernier prix connu/);
   const actions=page.locator('#stationActions');
   assert.equal(await actions.locator(':scope > *').count(),2,'Only cost and Y aller actions');
   await actions.getByText('Y aller',{exact:true}).click();
   for(const name of ['Google Maps','Waze','Apple Plans'])assert.ok(await page.getByRole('link',{name,exact:true}).isVisible());
   assert.match(await page.getByRole('link',{name:'Google Maps',exact:true}).getAttribute('href'),/google.com\/maps/);
   await actions.getByText('Y aller',{exact:true}).press('Escape');
   assert.equal(await page.locator('.gps-choice').evaluate(n=>n.open),false);
   assert.ok(await page.locator('#historyBox').isVisible(),'Escape closes the GPS chooser without closing the station');
   assert.equal(errors.length,0,errors.join('\n'));
   results.push({viewport,station_id:detail.id,availability:selected.availability_state,last_known_price:selected.last_known_price,hidden_with_rupture_filter:true,visible_without_filter:true,nearby_comparison_enabled:true,errors});
   await page.screenshot({path:`.private/missing-price-${viewport.width}.png`});
   await context.close();
  }
  fs.writeFileSync('benchmarks/missing-price-ui.json',JSON.stringify({checked_at:new Date().toISOString(),results},null,2)+'\n');
  console.log(JSON.stringify(results));
 }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
