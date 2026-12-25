// Mobile map regression: actual rendered homepage, mocked external map/commune data.
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const origin=process.argv[2]||'http://127.0.0.1:8128';const path=require('node:path');
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  for(const width of [320,390,402,430]) for(const colorScheme of ['light','dark']) {
   const context=await browser.newContext({viewport:{width,height:874},isMobile:true,hasTouch:true,deviceScaleFactor:3,colorScheme,permissions:['geolocation'],geolocation:{latitude:43.5297,longitude:5.4474,accuracy:8}});
   const page=await context.newPage();
   await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.hostname==='geo.api.gouv.fr')return route.fulfill({json:[{nom:'Ventabren',centre:{coordinates:[5.3,43.53]}}]});
    if(u.origin===origin){
      if(u.pathname==='/map/zones')return route.fulfill({json:{zones:[],stale:false,updated_at:null}});
      if(u.pathname==='/stations')return route.fulfill({json:[]});
      if(u.pathname==='/monetization/status')return route.fulfill({json:{ad_free:false,campaign:null}});
      if(u.pathname.startsWith('/track'))return route.fulfill({json:{}});
      return route.continue();
    }
    if(['unpkg.com','cdnjs.cloudflare.com','fonts.googleapis.com','fonts.gstatic.com'].includes(u.hostname))return route.continue();
    return route.fulfill({status:204,body:''});
   });
   await page.goto(origin,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>typeof map!=='undefined'&&typeof FuelMap!=='undefined');
   await page.waitForFunction(()=>map.getZoom()===13&&!!document.querySelector('.user-location-dot'));
   const layout=await page.evaluate(()=>{
    const rect=selector=>document.querySelector(selector).getBoundingClientRect();
    const search=rect('#searchForm'),header=rect('#mapHeader'),fuel=rect('#fuelPicker'),trigger=rect('#fuelTrigger'),nav=rect('#floatingHeader'),brand=rect('.brandmark'),locate=rect('#locateMe'),zoom=rect('.leaflet-control-zoom'),legend=rect('.map-legend'),dock=rect('.map-options'),attrib=rect('.leaflet-control-attribution');
    const buttons=[...document.querySelectorAll('.map-options .favorites-launch:not([hidden]),#floatingHeader a')].map(e=>{const r=e.getBoundingClientRect();return {text:e.textContent.trim(),w:r.width,h:r.height}});
    const noOverlap=(a,b)=>a.right<=b.left+1||b.right<=a.left+1||a.bottom<=b.top+1||b.bottom<=a.top+1;
    return {width:innerWidth,scroll:document.documentElement.scrollWidth,header:{height:header.height,bottom:header.bottom},row:{search:search.width,fuel:fuel.width,left:search.left,right:fuel.right,gap:fuel.left-search.right,headerLeft:header.left,headerRight:header.right},font:parseFloat(getComputedStyle(document.querySelector('#searchInput')).fontSize),button:rect('#searchButton').width,fuelTarget:trigger.height,locate:[locate.width,locate.height],dock:{height:dock.height,bottom:dock.bottom,attributionTop:attrib.top},buttons,fit:[search,fuel,brand,nav].every(q=>q.left>=header.left-1&&q.right<=header.right+1),nonoverlap:noOverlap(brand,nav)&&noOverlap(search,fuel)&&noOverlap(header,locate)&&noOverlap(zoom,legend)&&noOverlap(locate,legend)&&noOverlap(dock,attrib)};
   });
   assert.ok(layout.header.height<=135&&layout.header.height<202*.7,JSON.stringify(layout));
   assert.ok(layout.row.gap>=0&&layout.row.gap<=8&&layout.row.left-layout.row.headerLeft<=10&&layout.row.headerRight-layout.row.right<=10,JSON.stringify(layout));
   assert.ok(layout.font>=16&&layout.button>=44&&layout.fuelTarget>=44&&layout.buttons.every(b=>b.w>=44&&b.h>=44)&&layout.locate.every(v=>v>=44)&&layout.fit&&layout.nonoverlap&&layout.scroll<=width,JSON.stringify(layout));
   if(process.argv[3]&&width===402)await page.screenshot({path:path.join(process.argv[3],`fuel-mobile-header-${colorScheme}.png`)});
   // The fuel picker still opens from its trigger, without horizontal overflow.
   await page.locator('#fuelTrigger').click();await page.locator('#fuelMenu').waitFor({state:'visible'});
   const menu=await page.locator('#fuelMenu').boundingBox();assert.ok(menu.x>=0&&menu.x+menu.width<=width);
   await page.getByRole('option',{name:'SP98',exact:true}).click();assert.equal(await page.locator('#fuelValue').innerText(),'SP98');
   await page.locator('#showFilters').click();await page.locator('#stationFilters').waitFor({state:'visible'});await page.locator('#openNow').check();await page.getByRole('button',{name:'Appliquer',exact:true}).click();assert.equal(await page.locator('#showFilters').getAttribute('data-filtered'),'true');assert.equal(await page.locator('#showFilters svg').count(),1);
   await page.locator('#showFavorites').click();await page.getByRole('dialog',{name:'Mes favoris'}).waitFor({state:'visible'});await page.getByRole('button',{name:'Fermer les favoris'}).click();
   await page.locator('#showRoute').click();await page.locator('#routeSearch').waitFor({state:'visible'});await page.locator('.route-close').click();
   await page.locator('#installFuellytics').click();await page.locator('#installDialog').waitFor({state:'visible'});await page.locator('#installDialog button').click();
   // Simulate visual viewport shrink so the dock can't sit over the iOS keyboard.
   await page.locator('#searchInput').focus();await page.evaluate(()=>{Object.defineProperty(visualViewport,'height',{configurable:true,value:innerHeight-280});visualViewport.dispatchEvent(new Event('resize'));});
   assert.ok(await page.locator('.map-options').isHidden());
   await page.evaluate(()=>{delete visualViewport.height;document.querySelector('#searchInput').blur();visualViewport.dispatchEvent(new Event('resize'));});await page.locator('.map-options').waitFor({state:'visible'});
   await page.locator('#locateMe').click();await page.waitForFunction(()=>map.getZoom()===13&&!!document.querySelector('.user-location-dot'));
   const markers=await page.evaluate(()=>{
    map.setView([43.53,5.3],16,{animate:false});
    const result=[];
    for(const brand of [null,'Station-service','TotalEnergies']){
     const station={brand,available:true,price:1.910};
     const m=L.marker([43.53,5.3],{icon:icon(station)}).addTo(map),el=m.getElement();
     const pin=el.querySelector('.station-pin').getBoundingClientRect(),dot=el.querySelector('.station-location-point').getBoundingClientRect();
     const pt=map.latLngToContainerPoint(m.getLatLng()),rect=document.querySelector('#map').getBoundingClientRect();
     result.push({brand,w:pin.width,h:pin.height,labels:el.querySelectorAll('.pin-brand').length,error:Math.hypot(dot.left+dot.width/2-rect.left-pt.x,dot.top+dot.height/2-rect.top-pt.y)});
     m.remove();
    }
    return result;
   });
   assert.deepEqual(markers.map(m=>m.labels),[0,0,1]);
   assert.deepEqual(markers.map(m=>[m.w,m.h]),[[88,34],[88,34],[108,58]]);
   assert.ok(markers.every(m=>m.error<=1.5),JSON.stringify(markers));
   await page.locator('#searchInput').fill('Ventabren');
   await page.locator('#searchButton').click();
   await page.waitForFunction(()=>map.getZoom()===13&&Math.abs(map.getCenter().lng-5.3)<.001);
   console.log(JSON.stringify({colorScheme,layout,markers,search:'ok',controls:'ok'}));await context.close();
  }
 } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
