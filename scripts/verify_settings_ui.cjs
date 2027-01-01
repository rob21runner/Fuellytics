const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||path.resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch(process.env.PLAYWRIGHT_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_EXECUTABLE}:{});
 try{
  let i=0;
  for(const [width,height,theme] of [[1440,1000,'light'],[402,874,'dark'],[320,700,'light']]){
   i++;const purchase='22222222-2222-4222-8222-22222222222'+i;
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
   await page.locator('#manualRecovery summary').click();
   await page.locator('#recoveryEmail').fill('local-only-'+i+'@example.test');
   await page.locator('#recoveryReference').fill(purchase);await page.locator('#sendRecovery').click();
   await page.locator('#ticketIdentity').waitFor({state:'visible'});
   const ticket=await page.locator('#ticketId').textContent();
   assert.match(ticket,/^[0-9a-f-]{36}$/);
   const paid=await context.request.get(origin+'/monetization/status');assert.equal(paid.status(),200);
   await context.addCookies([{name:'fuellytics_device',value:'qa-device-token-123456789012345678901234567890-'+i,url:origin}]);
   await page.reload();await page.locator('#accessBadge').filter({hasText:'Sans Pub actif'}).waitFor();
   assert(await page.locator('#supportId').textContent()===purchase);
   assert(await page.locator('#buyAdFree').isHidden());
   await page.goto(origin+'/admin#setup');await page.locator('#setupData[aria-busy=false]').waitFor();
   assert.equal(await page.locator('#setupMode').textContent(),'Test');
   assert.equal(await page.locator('#setupPaid').textContent(),'3');
   assert.equal(await page.locator('#setupEntitlements').textContent(),'3');
   await page.locator('#supportReference').fill(purchase);
   await page.locator('#supportSubmit').click();
   await page.locator('#supportResult').getByText(/Sans Pub actif/).waitFor();
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   const ticketCard=page.locator('.ticket-card').filter({hasText:ticket});
   await ticketCard.waitFor();await ticketCard.locator('input[name^=purchase]').check();
   await ticketCard.locator('input[value=verified_receipt]').check();await ticketCard.locator('input[type=checkbox]').check();
   const issueRoute='**/api/admin/setup/tickets/'+ticket+'/issue';
   await page.route(issueRoute,r=>r.fulfill({status:403,contentType:'application/json',body:JSON.stringify({detail:'Origine de la demande invalide.'})}),{times:1});
   page.once('dialog',d=>d.accept());await ticketCard.getByRole('button',{name:'Émettre un code',exact:true}).click();
   await ticketCard.locator('.ticket-feedback').getByText('Origine de la demande invalide.',{exact:true}).waitFor();
   page.once('dialog',d=>d.accept());await ticketCard.getByRole('button',{name:'Émettre un code',exact:true}).click();
   const codeNode=ticketCard.locator('.ticket-code code');await codeNode.waitFor({state:'visible'});const code=await codeNode.textContent();
   assert.match(code,/^[A-Za-z0-9_-]{43}$/);
   const restored=await browser.newContext({viewport:{width,height},colorScheme:theme,reducedMotion:'reduce'});
   await restored.route('**/*',route=>route.request().url().startsWith(origin)?route.continue():route.abort());
   const target=await restored.newPage();await target.goto(origin+'/account');
   await target.locator('#accessBadge').filter({hasText:'Version gratuite'}).waitFor();
   await target.locator('#transferCode').fill(code);await target.locator('#transferSubmit').click();
   await target.locator('#accessBadge').filter({hasText:'Sans Pub actif'}).waitFor();
   assert.equal(await target.locator('#supportId').textContent(),purchase);
   assert.equal((await (await context.request.get(origin+'/monetization/status')).json()).ad_free,false);
   await restored.close();
   // Never capture the temporary support code in an image.
   await page.locator('#ticketRefresh').click();await page.locator('.ticket-card').filter({hasText:ticket}).getByText('Résolu',{exact:true}).waitFor();
   if(i===1){
     const closeResponse=await context.request.post(origin+'/account/support',{headers:{Origin:origin},data:{email:'local-only-'+i+'@example.test',reference:purchase,details:'QA clôture'}});
     assert.equal(closeResponse.status(),201);
     const closeId=(await closeResponse.json()).ticket_reference;
     await page.locator('#ticketRefresh').click();
     const closeCard=page.locator('.ticket-card').filter({hasText:closeId});
     await closeCard.waitFor();
     await page.route('**/api/admin/setup/tickets/'+closeId+'/close',r=>r.fulfill({status:403,contentType:'application/json',body:JSON.stringify({detail:'Accès refusé.'})}),{times:1});
     page.once('dialog',d=>d.accept());await closeCard.getByRole('button',{name:'Fermer le ticket',exact:true}).click();
     await closeCard.locator('.ticket-feedback').getByText('Accès refusé.',{exact:true}).waitFor();
     page.once('dialog',d=>d.accept());await closeCard.getByRole('button',{name:'Fermer le ticket',exact:true}).click();
     await closeCard.getByText('Fermé',{exact:true}).waitFor();
     await page.locator('#ticketRefresh').click();await closeCard.getByText('Fermé',{exact:true}).waitFor();
   }

   await page.locator('#setup').screenshot({path:'.private/admin-setup-'+width+'-'+theme+'.png'});
   assert.deepEqual(errors,[]);
   console.log(width,theme,'settings + support + admin OK');
   await context.close();
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
