// Mobile map regression: actual rendered homepage, mocked external map/commune data.
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const origin=process.argv[2]||'http://127.0.0.1:8128';
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  for(const width of [320,390,402,430]) {
   const context=await browser.newContext({viewport:{width,height:874},isMobile:true,hasTouch:true,deviceScaleFactor:3});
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
   const layout=await page.evaluate(()=>{
    const r=document.querySelector('#searchForm').getBoundingClientRect(),c=document.querySelector('#controls').getBoundingClientRect();
    const b=document.querySelector('#searchButton').getBoundingClientRect();
    const first=[document.querySelector('.brandmark'),document.querySelector('#fuelPicker'),document.querySelector('#locateMe')].map(e=>e.getBoundingClientRect());
    return {width:innerWidth,scroll:document.documentElement.scrollWidth,search:r.width,grid:c.width,font:parseFloat(getComputedStyle(document.querySelector('#searchInput')).fontSize),button:b.width,fit:first.every(q=>q.left>=c.left-1&&q.right<=c.right+1),nonoverlap:first.every((q,i)=>!i||q.left>=first[i-1].right-1)};
   });
   assert.ok(Math.abs(layout.search-layout.grid)<=1,JSON.stringify(layout));
   assert.ok(layout.font>=16&&layout.button>=44&&layout.fit&&layout.nonoverlap&&layout.scroll<=width,JSON.stringify(layout));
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
   console.log(JSON.stringify({layout,markers,search:'ok'}));await context.close();
  }
 } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
