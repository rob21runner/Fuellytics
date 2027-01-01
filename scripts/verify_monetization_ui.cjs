const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch({headless:true}),results=[];
 try{
  for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
   for(const premium of [false,true]){
    const context=await browser.newContext({viewport}),page=await context.newPage(),errors=[],tracked=[];
    if(premium)await context.addCookies([{name:'fuellytics_device',value:process.env.QA_PREMIUM_DEVICE,url:origin,httpOnly:true,sameSite:'Lax'}]);
    else await context.addInitScript(()=>localStorage.setItem('premium','true'));
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(new URL(r.url()).pathname.startsWith('/track'))tracked.push(r.postData());});
    await page.route('**/*',route=>{
     const u=new URL(route.request().url());
     if(u.origin===origin||['unpkg.com','cdnjs.cloudflare.com'].includes(u.hostname))return route.continue();
     return route.fulfill({status:204,body:''});
    });
    await page.goto(origin,{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>!!document.querySelector('.leaflet-control-zoom'));
    assert.equal(await page.locator('[data-ad-placement=splash]').count(),0,'No splash advertisement');
    await page.locator('#splashScreen').waitFor({state:'hidden',timeout:4000});
    assert.equal(tracked.length,0,'No analytics without consent');
    assert.equal(await page.evaluate(()=>localStorage.getItem('userId')),null);
    await page.evaluate(async()=>{fuelSelect.value='E10';fuelSelect.dispatchEvent(new Event('change'));map.setView([48.85,2.35],15,{animate:false});await fetchHistory(1);});
    assert.equal(await page.locator('[data-ad-placement=station]').count(),premium?0:1);
    if(premium)assert.equal(await page.locator('[data-ad-placement]').count(),0,'No ad containers for server-verified entitlement');
    else{
     assert.equal(await page.locator('[data-ad-placement=splash]').count(),0);
     assert.equal(await page.locator('#stationInfo').evaluate(n=>n.lastElementChild.dataset.adPlacement),'station');
     if(viewport.width<640)await page.locator('#panelHandle').click();
     await page.locator('[data-ad-placement=station]').scrollIntoViewIfNeeded();
     const ad=await page.locator('[data-ad-placement=station]').boundingBox(),actions=await page.locator('#stationActions').boundingBox();
     assert.ok(ad.y+ad.height<=actions.y+1,'Banner does not cover navigation');assert.equal(Math.round(ad.height),100);
     await page.locator('#stationInfo [data-privacy-settings]').click();
     const measured=page.waitForResponse(r=>new URL(r.url()).pathname==='/track/'&&r.status()===200);
     await page.getByRole('button',{name:'Autoriser les détails',exact:true}).click();
     await page.waitForFunction(()=>!!localStorage.getItem('userId'));
     await measured;
     assert.ok(tracked.length>0);
     await page.locator('#stationInfo [data-privacy-settings]').click();await page.getByRole('button',{name:'Tout refuser',exact:true}).click();
     await page.locator('#privacyDialog').waitFor({state:'detached'});
     const count=tracked.length;await page.evaluate(()=>trackEvent('search'));assert.equal(tracked.length,count);assert.equal(await page.evaluate(()=>localStorage.getItem('userId')),null);
    }
    await page.screenshot({path:`.private/monetization-${premium?'premium':'free'}-${viewport.width}.png`});
    await page.goto(origin+'/account',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>!document.getElementById('purchaseStatus').textContent.includes('Vérification'));
    if(premium)assert.match(await page.locator('#purchaseStatus').textContent(),/activé/);
    else {assert.ok(await page.locator('#buyAdFree').isDisabled());await page.locator('#acceptSalesTerms').check();assert.ok(await page.locator('#buyAdFree').isEnabled());assert.ok(await page.locator('#paymentMode').isVisible());}
    assert.deepEqual(errors,[]);
    results.push({viewport,premium,server_verified:true,nonblocking_splash:true,bottom_banner_without_overlap:true,no_analytics_before_consent:true,privacy_reversible:true,errors});
    await context.close();
   }
  }
  const context=await browser.newContext(),page=await context.newPage();
  await page.goto(origin+'/account#magic='+process.env.QA_MAGIC_LINK,{waitUntil:'domcontentloaded'});
  assert.equal(new URL(page.url()).hash,'','Recovery token removed from URL');
  await page.locator('#activateMagic').click();await page.getByRole('button',{name:'Remplacer',exact:true}).first().waitFor();
  assert.equal(await page.getByRole('button',{name:'Remplacer',exact:true}).count(),3);
  await page.getByRole('button',{name:'Remplacer',exact:true}).first().click();
  await page.waitForFunction(()=>document.getElementById('magicActivation').hidden);
  assert.match(await page.locator('#purchaseStatus').textContent(),/activé/);
  assert.equal(await page.locator('#devicesList .device-row').count(),3);
  results.push({email_recovery:true,device_limit_enforced:true,replacement_works:true});
  await context.close();fs.writeFileSync('benchmarks/monetization-ui.json',JSON.stringify(results,null,2)+'\n');console.log(JSON.stringify(results));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
