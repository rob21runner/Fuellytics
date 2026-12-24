const {chromium}=require('../..//RobCore/frontend/node_modules/playwright');
const fs=require('node:fs');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  const page=await browser.newPage({viewport:{width:1280,height:900}});
  await page.route('**/*',route=>{
   const u=new URL(route.request().url());
   if(u.origin==='http://127.0.0.1:8010') return u.pathname==='/track'?route.fulfill({json:{status:'ok'}}):route.continue();
   if(u.hostname==='unpkg.com'||u.hostname==='cdnjs.cloudflare.com'||u.hostname.endsWith('.tile.openstreetmap.fr')) return route.continue();
   return route.fulfill({status:204,body:''});
  });
  await page.goto('http://127.0.0.1:8010',{waitUntil:'domcontentloaded'});
  const detail=await (await page.request.get('http://127.0.0.1:8010/stations/13090017')).json();
  await page.evaluate(d=>{document.getElementById('fuelSelect').value='E10';document.getElementById('fuelSelect').dispatchEvent(new Event('change'));map.setView([d.location.lat,d.location.lon],18,{animate:false});},detail);
  await page.waitForFunction(()=>stationsCache.get(13090017)?.getElement());
  await page.waitForFunction(()=>{
   const layer=Object.values(map._layers).find(l=>l instanceof L.TileLayer);
   const tiles=Object.values(layer._tiles).filter(t=>t.current);
   return tiles.length>0&&tiles.every(t=>t.el.complete&&t.el.naturalWidth&&t.active);
  },{},{timeout:45000});
  const result=await page.evaluate(()=>{
   const m=stationsCache.get(13090017),el=m.getElement(),dot=el.querySelector('.station-location-point').getBoundingClientRect();
   const point=map.latLngToContainerPoint(m.getLatLng()),rect=document.getElementById('map').getBoundingClientRect();
   const image=el.querySelector('img'),style=image&&getComputedStyle(image);
   const tileLayer=Object.values(map._layers).find(l=>l instanceof L.TileLayer);
   const tiles=Object.values(tileLayer._tiles).filter(t=>t.current&&t.el.complete&&t.el.naturalWidth);
   const errors=tiles.map(t=>{
    const corner=map.project(map.unproject(L.point(t.coords.x*256,t.coords.y*256),t.coords.z),map.getZoom()).subtract(map.getPixelOrigin()).add(map._getMapPanePos());
    const r=t.el.getBoundingClientRect();return Math.hypot(r.left-rect.left-corner.x,r.top-rect.top-corner.y);
   });
   return {marker:m.getLatLng(),dot_error_px:Math.hypot(dot.left+dot.width/2-rect.left-point.x,dot.top+dot.height/2-rect.top-point.y),tile_count:tiles.length,max_tile_alignment_error_px:Math.max(...errors),logo:style&&{width:style.width,height:style.height,html:image.outerHTML}};
  });
  assert.ok(result.dot_error_px<=1.5,'Station point must match its projected coordinate');
  assert.ok(result.max_tile_alignment_error_px<1,'Basemap tiles must match map projection');
  assert.equal(result.logo.width,'18px','Leaflet must not stretch brand images');
  await page.screenshot({path:'.private/map-alignment-real.png'});
  fs.writeFileSync('benchmarks/map-alignment-real.json',JSON.stringify({detail:detail.location,brand_source:detail.brand_source,...result},null,2));
  console.log(JSON.stringify({detail:detail.location,brand_source:detail.brand_source,...result}));
 } finally {await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
