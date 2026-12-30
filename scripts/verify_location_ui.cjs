// Actual homepage geolocation regression, with deterministic synthetic GPS and tiles.
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const origin=process.argv[2]||'http://127.0.0.1:8128';
const tile='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#e6eddf"/><path d="M0 128H256M128 0V256M0 0L256 256" stroke="#fff" stroke-width="4"/><path d="M0 128H256M128 0V256M0 0L256 256" stroke="#b3c5a5" stroke-width="1"/></svg>';
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  for(const [name,width,height,mobile,motion] of [['iphone',402,874,true,'no-preference'],['desktop',1440,900,false,'no-preference'],['reduced',390,844,true,'reduce']]) {
   const context=await browser.newContext({viewport:{width,height},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:mobile?3:1,reducedMotion:motion});
   const page=await context.newPage();
   await page.addInitScript(()=>{
    const queue=[];
    navigator.geolocation.getCurrentPosition=(success)=>queue.push(success);
    window.gpsFix=(lat,lon,accuracy)=>queue.shift()?.({coords:{latitude:lat,longitude:lon,accuracy}});
    window.gpsPending=()=>queue.length;
   });
   await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.origin===origin){
      if(u.pathname==='/map/zones')return route.fulfill({json:{zones:[],stale:false,updated_at:null}});
      if(u.pathname==='/stations')return route.fulfill({json:[]});
      if(u.pathname==='/monetization/status')return route.fulfill({json:{ad_free:false,campaign:null}});
      if(u.pathname.startsWith('/track'))return route.fulfill({json:{}});
      return route.continue();
    }
    if(['unpkg.com','cdnjs.cloudflare.com','fonts.googleapis.com','fonts.gstatic.com'].includes(u.hostname))return route.continue();
    if(route.request().resourceType()==='image')return route.fulfill({contentType:'image/svg+xml',body:tile});
    return route.fulfill({status:204,body:''});
   });
   await page.goto(origin,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>typeof map!=='undefined'&&gpsPending()>0);
   await page.evaluate(()=>{window.geoZooms=[];map.on('zoom',()=>geoZooms.push(map.getZoom()));gpsFix(43.53,5.3,500);});
   await page.waitForFunction(()=>map.getZoom()===13&&!!document.querySelector('.user-location-dot')&&document.querySelector('.leaflet-tile-loaded'));
   const waitForTiles=()=>page.waitForFunction(()=>!map._animatingZoom&&Array.from(document.querySelectorAll('.leaflet-tile-container')).some(el=>el.querySelector('.leaflet-tile-loaded')&&new DOMMatrix(getComputedStyle(el).transform).a===1));
   const snapshot=()=>page.evaluate(()=>{
    const el=document.querySelector('.user-location-dot'),rect=el.getBoundingClientRect(),m=document.querySelector('#map').getBoundingClientRect(),p=map.latLngToContainerPoint(userPosition.getLatLng()),style=getComputedStyle(el);
    const levels=Array.from(document.querySelectorAll('.leaflet-tile-container')).filter(el=>el.querySelector('.leaflet-tile-loaded')&&getComputedStyle(el).opacity!=='0').map(el=>{const matrix=new DOMMatrix(getComputedStyle(el).transform);return [matrix.a,matrix.d]});
    return {zoom:map.getZoom(),center:map.getCenter(),zooms:geoZooms.slice(),w:rect.width,h:rect.height,anchorError:Math.hypot(rect.left+rect.width/2-m.left-p.x,rect.top+rect.height/2-m.top-p.y),color:style.backgroundColor,border:style.borderTopWidth,filter:style.filter,ring:!!userAccuracy&&map.hasLayer(userAccuracy),tiles:levels,animation:!!map._animatingZoom,controlsBlur:getComputedStyle(document.querySelector('#controls')).backdropFilter,splash:getComputedStyle(document.querySelector('#splashScreen')).display};
   });
   await waitForTiles();
   await page.locator('#splashScreen').waitFor({state:'hidden',timeout:4000});
   const launch=await snapshot();
   assert.deepEqual(launch.zooms,[13]);assert.equal(launch.ring,true);assert.equal(launch.color,'rgb(0, 122, 255)');
   assert.ok(launch.w===20&&launch.h===20&&launch.anchorError<=1&&launch.filter==='none'&&launch.border==='3px'&&launch.controlsBlur==='none'&&launch.splash==='none');
   assert.ok(launch.tiles.some(s=>s[0]===1&&s[1]===1),JSON.stringify(launch));
   if(process.argv[3])await page.screenshot({path:path.join(process.argv[3],`fuel-location-${name}-launch.png`)});
   await page.evaluate(()=>{map.setView([46.5,2.5],6,{animate:false});geoZooms.length=0;});
   await page.locator('#locateMe').click();await page.waitForFunction(()=>gpsPending()>0);await page.evaluate(()=>gpsFix(43.54,5.31,8));
   await page.waitForFunction(()=>map.getZoom()===13&&Math.abs(map.getCenter().lat-43.54)<.001);
   await waitForTiles();
   const fast=await snapshot();assert.deepEqual(fast.zooms,[13]);assert.equal(fast.ring,false);assert.ok(fast.w===20&&fast.h===20&&fast.anchorError<=1&&fast.tiles.some(s=>s[0]===1&&s[1]===1));
   // Actual manual zoom control still works and keeps the marker the same size.
   await page.locator('.leaflet-control-zoom-in').click();await page.waitForFunction(()=>map.getZoom()===14&&!map._animatingZoom);
   await waitForTiles();
   const manual=await snapshot();assert.ok(manual.w===20&&manual.h===20&&manual.anchorError<=1);
   await page.locator('#locateMe').click();await page.waitForFunction(()=>gpsPending()>0);await page.evaluate(()=>gpsFix(43.55,5.32,8));
   await page.waitForFunction(()=>Math.abs(map.getCenter().lat-43.55)<.001);
   await waitForTiles();
   const recenter=await snapshot();assert.equal(recenter.zoom,14);assert.ok(recenter.anchorError<=1&&recenter.w===20);
   console.log(JSON.stringify({name,launch,fast,manual,recenter}));await context.close();
  }
 } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
