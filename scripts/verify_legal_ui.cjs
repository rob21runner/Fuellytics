const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'../../RobCore/frontend/node_modules/playwright');
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_EXECUTABLE||undefined});
 try{
 for(const [width,height,colorScheme] of [[1440,900,'light'],[402,874,'dark'],[320,700,'light']]){
 const context=await browser.newContext({viewport:{width,height},colorScheme,reducedMotion:'reduce'});
 await context.route('**/*',route=>route.request().url().startsWith(origin)?route.continue():route.abort());
 const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
 for(const route of ['/mentions-legales','/confidentialite','/cgu','/cgv','/retractation']){
   await page.goto(origin+route);assert.equal(await page.locator('h1').count(),1);
   assert(await page.locator('footer a[href="/cgv"]').isVisible());
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),route+' overflow');
 }
 await page.route('**/account/withdrawal',async r=>r.fulfill({json:{ticket_reference:'qa-only',received_at:'2027-01-01T10:00:00Z',email_sent:true},status:201}));
 await page.locator('#withdrawalName').fill('Test Client');await page.locator('#withdrawalEmail').fill('test@example.test');await page.locator('#withdrawalSubmit').click();
 await page.waitForFunction(()=>document.querySelector('#withdrawalStatus').textContent.includes('Accusé de réception envoyé'));
 await page.screenshot({path:'.private/legal-withdrawal-'+width+'.png',fullPage:true});
 await page.goto(origin+'/account');await page.waitForFunction(()=>document.querySelector('#paymentMode')&&!document.querySelector('#paymentMode').hidden);
 assert(await page.locator('#buyAdFree').isDisabled());await page.locator('#acceptSalesTerms').check();assert(await page.locator('#buyAdFree').isEnabled());
 assert.equal(errors.length,0,errors.join(';'));
 await page.screenshot({path:'.private/legal-account-'+width+'.png',fullPage:true});
 await context.close();console.log(width+' '+colorScheme+' OK');
 }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
