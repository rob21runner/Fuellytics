// Actual page, isolated DB, deterministic geocoder and route, no external traffic.
const {chromium}=require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert=require('node:assert/strict');
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch();
 try{
  for(const viewport of [{width:1920,height:944},{width:402,height:874},{width:320,height:650}])for(const colorScheme of ['light','dark']){
   const mobile=viewport.width<500;
   const context=await browser.newContext({viewport,colorScheme,isMobile:mobile,hasTouch:mobile,deviceScaleFactor:mobile?3:1,reducedMotion:'reduce'});
   const page=await context.newPage(),errors=[],payloads=[];let stationAttempts=0,releaseStation;const firstStationGate=new Promise(r=>releaseStation=r);
   page.on('pageerror',error=>errors.push(error.message));
   await page.route('**/*',async route=>{
    const url=new URL(route.request().url()),path=url.pathname;
    if(url.hostname==='geo.api.gouv.fr'){
      const city=(nom,coords,dep)=>({nom,centre:{coordinates:coords},codeDepartement:dep});
      return route.fulfill({json:url.searchParams.get('nom')==='Aix'?[city('Aix-en-Provence',[5.44,43.53],'13'),city('Aix-les-Bains',[5.91,45.68],'73')]:[city('Pertuis',[5.5,43.53],'84'),city('Autre commune',[2,48],'75')]});
    }
    if(url.hostname==='routing.openstreetmap.de'){
      return route.fulfill({json:{code:'Ok',waypoints:[{location:[5.44,43.53]},{location:[5.5,43.53]}],routes:[{distance:12000,duration:900,legs:[{}],geometry:{type:'LineString',coordinates:[[5.44,43.53],[5.5,43.53]]}}]}});
    }
    if(url.origin!==origin)return route.fulfill({status:204,body:''});
    if(path==='/stations/1'&&++stationAttempts===1){await firstStationGate;return route.fulfill({status:503,body:'unavailable'});}
    if(path==='/trips/corridor')return route.fulfill({json:{stations:[],truncated:false}});
    if(/\/stations\/\d+\/reports$/.test(path)&&route.request().method()==='POST'){
      payloads.push(route.request().postDataJSON());return route.fulfill({status:201,json:{received:true}});
    }
    return route.continue();
   });
   await page.goto(origin+'/#fuel=SP95&lat=48.85&lon=2.35&station=1',{waitUntil:'domcontentloaded'});
   await page.locator('#stationInfo[aria-busy=true] .station-skeleton').waitFor();releaseStation();
   await page.locator('#retryStation').waitFor();await page.locator('#retryStation').click();
   await page.getByRole('button',{name:'Proposer une correction de position',exact:true}).click();
   const dialog=page.locator('#stationReport'), scroll=dialog.locator('.report-scroll'), footer=dialog.locator('.report-actions');
   await dialog.locator('#reportLocationMap .leaflet-marker-icon').waitFor();
   const dimensions=await dialog.evaluate(e=>{
      const r=e.getBoundingClientRect(),scroll=e.querySelector('.report-scroll'),button=e.querySelector('#reportSend'),b=button.getBoundingClientRect(),s=scroll.getBoundingClientRect();
      return {within:r.x>=0&&r.right<=innerWidth+1&&r.y>=0&&r.bottom<=innerHeight+1,clipped:e.scrollHeight<=e.clientHeight+1,innerScrollbar:getComputedStyle(scroll).scrollbarWidth,scrollCanMove:scroll.scrollHeight>scroll.clientHeight,actionFits:b.top>=s.bottom-1&&b.bottom<=r.bottom+1,buttonHeight:b.height}
   });
   assert(dimensions.within&&dimensions.clipped&&dimensions.actionFits&&dimensions.buttonHeight>=44,JSON.stringify(dimensions));
   assert.equal(dimensions.innerScrollbar,'thin');
   const kind=dialog.getByRole('combobox',{name:'Information à vérifier'});
   await (mobile?kind.tap():kind.click());
   const menu=dialog.locator('#reportKindMenu');
   const menuBox=await menu.boundingBox(),triggerBox=await kind.boundingBox();
   assert(Math.abs(menuBox.x-triggerBox.x)<1.1&&Math.abs(menuBox.width-triggerBox.width)<1.1,JSON.stringify({menuBox,triggerBox}));
   await page.keyboard.press('Escape');assert(await menu.isHidden());assert(await dialog.isVisible());
   const map=dialog.locator('#reportLocationMap');await map.scrollIntoViewIfNeeded();
   const mapBox=await map.boundingBox();await map.click({position:{x:mapBox.width*.7,y:mapBox.height*.62}});
   await dialog.getByText(/Déplacement proposé/).waitFor();
   if(!mobile){
     const marker=await map.locator('.leaflet-marker-icon').boundingBox();
     const beforeCoord=await dialog.locator('#reportLatitude').inputValue();
     await page.mouse.move(marker.x+marker.width/2,marker.y+marker.height/2);
     await page.mouse.down();await page.mouse.move(marker.x+marker.width/2-18,marker.y+marker.height/2+27,{steps:10});await page.mouse.up();
     assert.notEqual(await dialog.locator('#reportLatitude').inputValue(),beforeCoord);
   }
   await page.screenshot({path:'.private/polish-report-'+viewport.width+'-'+colorScheme+'.png'});
   await scroll.evaluate(el=>el.scrollTop=el.scrollHeight);
   const before=await footer.boundingBox();await dialog.getByLabel('Adresse ou emplacement correct').fill('Entrée côté rue');
   const after=await footer.boundingBox();assert(Math.abs(before.y-after.y)<2);
   await dialog.locator('#reportSend').click();await dialog.getByText('Signalement envoyé. Merci !').waitFor();assert.equal(payloads.length,1);assert.equal(payloads[0].kind,'location');assert(await dialog.locator('#reportSend').isHidden());
   assert(Number.isFinite(payloads[0].proposed_latitude));
   await dialog.locator('#reportClose').click();
   await page.locator('.trip-open').click();
   const trip=page.locator('.trip-form');
   for(const [name,option] of [['Rayon','20 km'],['Point de départ','Centre de la carte']]){
     const field=trip.getByRole('combobox',{name});
     await field.scrollIntoViewIfNeeded();
     await (mobile?field.tap():field.click());
     const item=trip.getByRole('option',{name:option,exact:true});
     await (mobile?item.tap():item.click());
     assert.equal(await field.locator('span').textContent(),option);
   }
   assert.equal(await trip.locator('select').nth(0).inputValue(),'20');
   assert.equal(await trip.locator('select').nth(1).inputValue(),'map');
   await page.screenshot({path:'.private/polish-calculator-'+viewport.width+'-'+colorScheme+'.png'});
   await page.locator('#closeStation').click();
   await page.locator('#showRoute').click();
   const routeDialog=page.locator('#routeSearch'),detour=routeDialog.getByRole('combobox',{name:/Détour maximal/});
   if(mobile){const rb=await routeDialog.boundingBox();assert(Math.abs(rb.y+rb.height-viewport.height)<=1,JSON.stringify(rb));}
   await (mobile?detour.tap():detour.click());const detourMenu=routeDialog.locator('#routeDetourMenu');
   const db=await detourMenu.boundingBox(),tb=await detour.boundingBox();
   const inputBox=await routeDialog.locator('#routeDestination').boundingBox();
   assert(Math.abs(db.x-tb.x)<1.1&&Math.abs(db.width-tb.width)<1.1&&db.y>=0&&db.y+db.height<=viewport.height+1);
   assert(Math.abs(tb.x-inputBox.x)<1.1&&Math.abs(tb.width-inputBox.width)<1.1,JSON.stringify({tb,inputBox}));
   await page.screenshot({path:'.private/polish-route-'+viewport.width+'-'+colorScheme+'.png'});
   await page.keyboard.press('End');await page.keyboard.press('Enter');assert.equal(await routeDialog.locator('#routeDetour').inputValue(),'15');
   await routeDialog.locator('#routeDeparture').fill('Aix');await routeDialog.locator('#routeDestination').fill('Pertuis');
   await routeDialog.locator('#routeSubmit').click();await routeDialog.getByText(/Choisissez les communes/).waitFor();
   for(const [name,option] of [['Commune de départ','Aix-en-Provence (13)'],['Commune de destination','Pertuis (84)']]){
     const field=routeDialog.getByRole('combobox',{name});const item=routeDialog.getByRole('option',{name:option,exact:true});await (mobile?field.tap():field.click());await (mobile?item.tap():item.click());
   }
   await routeDialog.locator('#routeSubmit').click();await routeDialog.getByText(/Aucune station vérifiée/).waitFor();
   await routeDialog.locator('.route-close').click();
   // Verify the settings return affordance (no payment actions).
   await page.goto(origin+'/account',{waitUntil:'domcontentloaded'});
   const back=page.getByRole('link',{name:/Retour à la carte/});
   assert.equal(await back.getAttribute('href'),'/');const b=await back.boundingBox();assert(b.height>=44&&b.x>=0&&b.x+b.width<=viewport.width+1);
   assert.equal(await back.evaluate(e=>getComputedStyle(e).textDecorationLine),'none');
   await page.screenshot({path:'.private/polish-return-'+viewport.width+'-'+colorScheme+'.png'});
   assert.deepEqual(errors,[]);
   console.log(JSON.stringify({viewport,colorScheme,dimensions,route:true,report:true,calculator:true,return:true}));await context.close();
  }
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1;});
