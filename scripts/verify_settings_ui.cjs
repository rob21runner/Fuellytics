const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require(path.resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch();
 try{
  for(const [width,height,theme] of [[1440,1000,'light'],[402,874,'dark'],[320,700,'light']]){
   const context=await browser.newContext({viewport:{width,height},colorScheme:theme,reducedMotion:'reduce',httpCredentials:{username:'qa-admin',password:'only-local-test'}});
   await context.route('**/*',route=>route.request().url().startsWith(origin)?route.continue():route.abort());
   const page=await context.newPage(),errors=[];page.on('pageerror',err=>errors.push(err.message));
   await page.goto(origin+'/account');
   await page.locator('#accessBadge').filter({hasText:'Version gratuite'}).waitFor();
   await page.locator('label').filter({hasText:/^SP98$/}).click();
   await page.locator('#vehicleConsumption').fill('7.3');
   await page.locator('#vehicleLiters').fill('42');
   await page.locator('label').filter({hasText:/^20 km$/}).click();
   await page.locator('#openNowSetting').check();
   await page.getByRole('button',{name:'Enregistrer mes préférences'}).click();
   assert.match(await page.locator('#vehicleStatus').textContent(),/enregistrées/);
   await page.reload();await page.locator('#accessBadge').filter({hasText:'Version gratuite'}).waitFor();
   assert.equal(await page.locator('input[name=preferredFuel]:checked').inputValue(),'SP98');
   assert.equal(await page.locator('#vehicleConsumption').inputValue(),'7.3');
   assert.equal(await page.locator('#vehicleLiters').inputValue(),'42');
   assert.equal(await page.locator('input[name=radius]:checked').inputValue(),'20');
   assert(await page.locator('#openNowSetting').isChecked());
   await page.locator('#analyticsSetting').check();
   await page.getByText('Mesure autorisée.',{exact:true}).waitFor();
   await page.locator('#analyticsSetting').uncheck();
   await page.getByText('Mesure désactivée.',{exact:true}).waitFor();
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   await page.screenshot({path:'.private/settings-'+width+'-'+theme+'.png',fullPage:true});
   const paid=await context.request.get(origin+'/monetization/status');assert.equal(paid.status(),200);
   await context.addCookies([{name:'fuellytics_device',value:'qa-device-token-123456789012345678901234567890',url:origin}]);
   await page.reload();await page.locator('#accessBadge').filter({hasText:'Sans Pub actif'}).waitFor();
   assert(await page.locator('#supportId').textContent()==='11111111-1111-4111-8111-111111111111');
   assert(await page.locator('#buyAdFree').isHidden());
   await page.goto(origin+'/admin#setup');await page.locator('#setupData[aria-busy=false]').waitFor();
   assert.equal(await page.locator('#setupMode').textContent(),'Test');
   assert.equal(await page.locator('#setupPaid').textContent(),'1');
   assert.equal(await page.locator('#setupEntitlements').textContent(),'1');
   await page.locator('#supportReference').fill('11111111-1111-4111-8111-111111111111');
   await page.locator('#supportSubmit').click();
   await page.locator('#supportResult').getByText(/Sans Pub actif/).waitFor();
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   await page.locator('#setup').screenshot({path:'.private/admin-setup-'+width+'-'+theme+'.png'});
   assert.deepEqual(errors,[]);
   console.log(width,theme,'settings + support + admin OK');
   await context.close();
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
