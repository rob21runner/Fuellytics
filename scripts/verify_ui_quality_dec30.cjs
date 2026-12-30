// Real map and overview HTML with isolated synthetic inputs, no production data.
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const origin=process.argv[2];
const dates=['2026-12-29','2026-12-30'];
const history=Object.fromEntries(dates.map(date=>[date,{min:{adresse:'10 rue de la Gare',ville:'Aix-en-Provence',prix:1.55},max:{adresse:'12 rue de la Gare',ville:'Marseille',prix:1.95}}]));
const tile='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#e6eddf"/></svg>';
(async()=>{const browser=await chromium.launch();try{
 for(const width of (process.env.UI_QA_WIDTHS||'320,380,402,430,800,1280,1440,1920').split(',').map(Number))for(const colorScheme of (process.env.UI_QA_SCHEMES||'light,dark').split(',')){
   const mobile=width<=430,height=width===1920?944:874;
   const context=await browser.newContext({viewport:{width,height},colorScheme,isMobile:mobile,hasTouch:mobile,deviceScaleFactor:mobile?3:1,reducedMotion:'reduce'});
   const page=await context.newPage();const errors=[];page.on('pageerror',err=>errors.push(err.message));
   await page.addInitScript(()=>{
     window.uiMetricSamples={lcp:null,cls:0,eventMax:0};
     for(const [type,cb] of [
       ['largest-contentful-paint',e=>window.uiMetricSamples.lcp=e.startTime],
       ['layout-shift',e=>{if(!e.hadRecentInput)window.uiMetricSamples.cls+=e.value;}],
       ['event',e=>{if(e.interactionId)window.uiMetricSamples.eventMax=Math.max(window.uiMetricSamples.eventMax,e.duration);}]
     ])try{new PerformanceObserver(list=>list.getEntries().forEach(cb)).observe({type,buffered:true,durationThreshold:16});}catch{}
   });
   let failure=false,lastZone,lastRecap;
   await page.route('**/*',route=>{
     const u=new URL(route.request().url()),path=u.pathname;
     if(u.origin!==origin){
       if(u.hostname==='cdn.plot.ly')return route.continue();
       if(route.request().resourceType()==='image')return route.fulfill({contentType:'image/svg+xml',body:tile});
       return route.fulfill({status:204,body:''});
     }
     if(path==='/recap'){lastRecap=Object.fromEntries(u.searchParams);return failure?route.fulfill({status:503,body:'unavailable'}):route.fulfill({json:{station_count:12345,avg_price:[1.71,1.72],min_price:[1.55,1.56],max_price:[1.95,1.96],date:dates,history,cheapest_ville:'Aix-en-Provence'}})}
     if(path==='/recap/price'){lastZone=Object.fromEntries(u.searchParams);return route.fulfill({json:[]})}
     if(path==='/map/zones')return route.fulfill({json:{zones:[],stale:false,updated_at:null}});
     if(path==='/stations')return route.fulfill({json:[]});
     return route.continue();
   });
   await page.goto(origin+'/',{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>typeof map!=='undefined'&&typeof FuelMap!=='undefined');
   await page.locator('#splashScreen').waitFor({state:'hidden',timeout:15000});
   await page.waitForTimeout(300);
   const mapMetrics=await page.evaluate(()=>window.uiMetricSamples);
   const measure=()=>page.evaluate(()=>{
     const r=s=>{const el=document.querySelector(s),b=el.getBoundingClientRect();return {x:b.x,y:b.y,w:b.width,h:b.height,scroll:el.scrollWidth,client:el.clientWidth}};
     return {fuel:r('#fuelPicker'),trigger:r('#fuelTrigger'),value:r('#fuelValue'),search:r('#searchForm'),gps:r('#locateMe'),header:r('#mapHeader'),scroll:document.documentElement.scrollWidth};
   });
   const mapLayout=await measure();
   assert(Math.abs(mapLayout.fuel.h-mapLayout.search.h)<1,JSON.stringify(mapLayout));
   assert(mapLayout.trigger.h>=44&&mapLayout.search.h>=44&&mapLayout.scroll<=width,JSON.stringify(mapLayout));
   if(!mobile)assert(Math.abs(mapLayout.fuel.h-mapLayout.gps.h)<1&&Math.abs(mapLayout.fuel.y-mapLayout.search.y)<1&&Math.abs(mapLayout.fuel.y-mapLayout.gps.y)<1,JSON.stringify(mapLayout));
   await page.locator('#fuelTrigger').click();
   await page.getByRole('option',{name:'Gazole',exact:true}).click();
   const selected=await measure();
   assert(selected.value.scroll<=selected.value.client+1,JSON.stringify({width,selected}));
   assert.equal(await page.locator('#fuelValue').textContent(),'Gazole');
   if(colorScheme==='dark'&&[380,402,1440].includes(width)){
     if(mobile)await page.locator('#mapHeader').screenshot({path:'.private/ui-quality-toolbar-'+width+'-dark.png'});
     else{
       await page.locator('#fuelTrigger').blur();
       const f=await page.locator('#fuelPicker').boundingBox(),g=await page.locator('#locateMe').boundingBox();
       await page.screenshot({path:'.private/ui-quality-toolbar-'+width+'-dark.png',clip:{x:f.x-4,y:f.y-4,width:g.x+g.width-f.x+8,height:f.height+8}});
     }
   }
   await page.locator('#fuelTrigger').focus();await page.keyboard.press('ArrowDown');await page.keyboard.press('End');
   const menu=await page.locator('#fuelMenu').boundingBox();
   assert(menu.x>=0&&menu.x+menu.width<=width&&menu.y>=0&&menu.y+menu.height<=height,JSON.stringify(menu));
   assert(await page.locator('#fuelTrigger').getAttribute('aria-activedescendant'));
   await page.keyboard.press('Enter');assert.equal(await page.locator('#fuelValue').textContent(),'GPLc');
   assert(await page.locator('#fuelMenu').isHidden());
   await page.locator('#fuelTrigger').click();await page.keyboard.press('Escape');
   assert.equal(await page.locator('#fuelTrigger').getAttribute('aria-expanded'),'false');
   assert.equal(await page.locator('#fuelTrigger').evaluate(el=>document.activeElement===el),true);
   await page.locator('#fuelTrigger').click();await page.locator('#searchInput').click();assert(await page.locator('#fuelMenu').isHidden());
   await page.locator('#searchInput').blur();
   if([380,1440].includes(width))await page.screenshot({path:'.private/ui-quality-map-'+width+'-'+colorScheme+'.png'});
   const mapEventMetrics=await page.evaluate(()=>window.uiMetricSamples.eventMax);
   const metrics={...mapMetrics,eventMax:mapEventMetrics};
   // Stats acceptance at representative mobile and desktop sizes.
   if([320,402,1440].includes(width)){
     await page.goto(origin+'/overview',{waitUntil:'domcontentloaded'});
     await page.waitForFunction(()=>document.querySelector('#summaryBox').getAttribute('aria-busy')==='false'&&document.querySelector('#zoneSelect').options.length>1&&document.querySelector('#pricePlot').data?.length===3,{},{timeout:20000});
     const banner=page.locator('#audienceChoice');
     if(await banner.isVisible()){assert(await banner.evaluate(box=>parseInt(getComputedStyle(box).zIndex,10)>1000));await banner.getByRole('button',{name:'Comptage simple',exact:true}).click();await banner.waitFor({state:'hidden'});}
     const fuel=page.locator('#fuelSelectTrigger'),zone=page.locator('#zoneSelectTrigger'),date=page.locator('#historyDateTrigger');
     assert(await fuel.isVisible());assert(await zone.isVisible());assert(await date.isVisible());
     for(const el of [fuel,zone,date])assert((await el.boundingBox()).height>=44);
     await fuel.focus();await page.keyboard.press('ArrowDown');await page.keyboard.press('Home');await page.keyboard.press('Enter');
     await page.waitForFunction(()=>document.querySelector('#summaryBox').getAttribute('aria-busy')==='false');
     assert.equal(lastRecap.fuel,'SP98');
     await page.locator('#departementButton').click();
     await page.waitForFunction(()=>document.querySelector('#summaryBox').getAttribute('aria-busy')==='false'&&document.querySelector('#zoneSelect').options.length>20);
     assert.equal(lastZone.zone_type,'departement');
     await zone.click();
     const input=page.getByRole('searchbox',{name:'Rechercher une zone'});
     await input.fill('nothinghere');await page.getByText('Aucun résultat',{exact:true}).waitFor();
     await input.fill('bouches du rhone');
     // Hyphens and accents match the official French region name.
     await page.locator('#zoneSelectMenu').getByRole('option',{name:'Bouches-du-Rhône',exact:true}).waitFor();
     const matches=await page.locator('#zoneSelectMenu .fuel-picker-option:visible').count();
     assert.equal(matches,1);
     if(colorScheme==='dark'&&[402,1440].includes(width))await page.screenshot({path:'.private/ui-quality-stats-menu-'+width+'-dark.png'});
     await page.keyboard.press('Enter');
     await page.waitForFunction(()=>document.querySelector('#selectedZoneTitle').textContent==='Bouches-du-Rhône');
     assert.equal(lastRecap.zone,'Bouches-du-Rhône');
     await date.click();await page.keyboard.press('Home');await page.keyboard.press('Enter');assert.equal(await page.locator('#historyDate').inputValue(),'0');
     failure=true;await fuel.click();await page.getByRole('option',{name:'E10',exact:true}).click();
     await page.locator('#overviewRetry').waitFor({state:'visible'});failure=false;await page.locator('#overviewRetry').click();await page.waitForFunction(()=>document.querySelector('#overviewRetry').hidden&&document.querySelector('#summaryBox').getAttribute('aria-busy')==='false');
     assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
     if(width===402)await page.screenshot({path:'.private/ui-quality-stats-'+width+'-'+colorScheme+'.png',fullPage:true});
   }
   assert.deepEqual(errors,[]);
   console.log(JSON.stringify({width,colorScheme,controlHeights:[mapLayout.fuel.h,mapLayout.search.h,mapLayout.gps.h],target:mapLayout.trigger.h,metrics,overview:[320,402,1440].includes(width)}));
   await context.close();
 }
}finally{await browser.close()}})().catch(err=>{console.error(err);process.exitCode=1});
