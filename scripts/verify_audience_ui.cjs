const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require(path.resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch();
 try{
  for(const [width,height,colorScheme] of [[1920,944,'dark'],[402,874,'light'],[320,700,'dark']]){
   const context=await browser.newContext({viewport:{width,height},colorScheme,reducedMotion:'reduce',httpCredentials:{username:'qa-admin',password:'only-local-test'}});
   await context.route('**/*',route=>route.request().url().startsWith(origin)?route.continue():route.abort());
   const page=await context.newPage();const errors=[];const tracks=[];
   page.on('pageerror',err=>errors.push(err.message));
   page.on('request',req=>{if(req.url().includes('/track/'))tracks.push(req)});
   await page.goto(origin+'/');
   await page.locator('#audienceChoice').waitFor();
   assert.equal(tracks.length,0);
   const actions=await page.locator('#audienceChoice button').evaluateAll(nodes=>nodes.map(x=>({w:x.getBoundingClientRect().width,h:x.getBoundingClientRect().height})));
   assert.equal(actions[0].w,actions[1].w);assert(actions.every(x=>x.h>=44));
   await page.waitForFunction(()=>document.cookie.includes('fuellytics_privacy=')===false);
   await page.waitForTimeout(300);
   assert((await context.cookies()).some(c=>c.name==='fuellytics_audience_day'));
   assert(await page.locator('#audienceChoice').evaluate(el=>{const b=el.getBoundingClientRect();return b.right<=innerWidth&&b.left>=0&&b.top>=0&&b.bottom<=innerHeight}));
   await page.screenshot({path:'.private/audience-choice-'+width+'-'+colorScheme+'.png'});
   await page.getByRole('button',{name:'Tout refuser',exact:true}).click();
   await page.locator('#audienceChoice').waitFor({state:'detached'});
   await page.reload();await page.waitForTimeout(300);
   await page.goto(origin+'/account');
   assert.equal(await page.locator('#basicAudienceSetting').isChecked(),false);
   assert.equal(await page.locator('#analyticsSetting').isChecked(),false);
   await page.goto(origin+'/overview');
   await page.waitForTimeout(100);
   assert.equal(await page.locator('#audienceChoice').count(),0);
   assert.equal(tracks.length,0);
   await context.clearCookies();await page.goto(origin+'/');
   await page.locator('#audienceChoice').waitFor();
   await page.getByRole('button',{name:'Autoriser les détails',exact:true}).click();
   await page.locator('#audienceChoice').waitFor({state:'detached'});
   await page.waitForTimeout(350);
   assert(tracks.length>=2);
   await page.goto(origin+'/admin#audience');await page.locator('#deliveryCard[aria-busy=false]').waitFor();
   assert(Number((await page.locator('#deliveryTotal').textContent()).replace(/\D/g,''))>=3);
   assert(Number((await page.locator('#dailyBrowsersTotal').textContent()).replace(/\D/g,''))>=2);
   assert.equal((await page.locator('.admin-sidebar').boundingBox()).x,0);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   assert.deepEqual(errors,[]);
   console.log(width,colorScheme,'anonymous counts, opt-in and layout passed');
   await context.close();
  }
  const context=await browser.newContext({viewport:{width:402,height:874}});
  await context.route('**/*',async route=>{
   if(!route.request().url().startsWith(origin))return route.abort();
   if(new URL(route.request().url()).pathname==='/monetization/status'){
    const response=await route.fetch(),data=await response.json();
    return route.fulfill({response,json:{...data,checkout_ready:true}});
   }
   return route.continue();
  });
  const page=await context.newPage();
  await page.goto(origin+'/account?checkout=success&session_id=cs_test_delayed_fixture');
  await page.waitForFunction(()=>document.querySelector('#purchaseStatus').textContent.includes('ne payez pas'));
  assert.equal(await page.locator('#buyAdFree').isVisible(),false);
  await page.reload();
  await page.waitForFunction(()=>document.querySelector('#purchaseStatus').textContent.includes('ne payez pas'));
  assert.equal(await page.locator('#buyAdFree').isVisible(),false);
  assert.equal(await page.locator('#emailRecoveryForm').isVisible(),true);
  assert.equal(new URL(page.url()).search,'');
  await context.close();
  console.log('Missing-proof return and reload: support available, no repeat purchase button');
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);})
