
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const {chromium}=require('playwright');
const origin='http://localhost:8129', root=path.resolve(__dirname,'..');
const token='test-recovery-token-not-real-0000000000000000';
const purchases=[
    {id:'11111111-1111-4111-8111-111111111111',device:'Safari · iPhone',paid_at:'2027-01-01T10:00:00Z'},
    {id:'22222222-2222-4222-8222-222222222222',device:'Chrome · Windows',paid_at:'2027-01-01T12:00:00Z'}
];
(async()=>{
 const browser=await chromium.launch();
 try{
  for(const [width,height,theme] of [[1440,1000,'light'],[402,874,'dark'],[320,700,'light']]){
   const context=await browser.newContext({viewport:{width,height},colorScheme:theme,reducedMotion:'reduce'});
   let restored=false,called=[],errors=[];
   await context.route('**/*',async route=>{
    const url=new URL(route.request().url());
    if(url.origin!==origin)return route.abort();
    const pathname=url.pathname, body=route.request().postDataJSON();
    if(pathname==='/account')return route.fulfill({path:path.join(root,'templates','account.html'),contentType:'text/html'});
    if(pathname.startsWith('/static/')){
        const file=path.resolve(root,'.'+pathname);
        if(file.startsWith(path.resolve(root,'static')+path.sep)&&fs.existsSync(file))return route.fulfill({path:file});
        return route.abort();
    }
    if(pathname==='/monetization/status')return route.fulfill({json:{ad_free:restored,checkout_ready:true,recovery_ready:true,automatic_recovery_ready:true,payment_mode:'test',campaign:null,
        account:restored?{email:'alice@example.test',support_reference:purchases[0].id,current_device_id:'device',devices:[{id:'device',label:'Chrome',last_seen_at:'2027-01-01T12:00:00Z'}]}:null}});
    if(pathname==='/account/recovery'){called.push([pathname,body]);return route.fulfill({json:{message:'Vérifiez votre boîte e-mail.'}});}
    if(pathname==='/account/recovery/options'){called.push([pathname,body]);return route.fulfill({json:{purchases,legacy:false}});}
    if(pathname==='/account/activate'){called.push([pathname,body]);restored=true;return route.fulfill({json:{ad_free:true}});}
    return route.fulfill({json:{}});
   });
   const page=await context.newPage();page.on('pageerror',err=>errors.push(err.message));
   await page.goto(origin+'/account');
   await page.locator('#accessBadge').filter({hasText:'Version gratuite'}).waitFor();
   await page.locator('#autoRecoveryEmail').fill('alice@example.test');
   await page.locator('#sendEmailRecovery').click();
   await page.locator('#emailRecoveryStatus').filter({hasText:'Vérifiez votre boîte e-mail.'}).waitFor();
   assert.deepEqual(called[0],['/account/recovery',{email:'alice@example.test'}]);
   assert.equal(await page.locator('#recoveryForm').isVisible(),false);
   await page.locator('#manualRecovery summary').click();
   assert.equal(await page.locator('#recoveryForm').isVisible(),true);
   await page.goto(origin+'/account#magic='+token);
   // Same-document fragment changes can otherwise avoid running the account script.
   await page.reload();await page.locator('#magicActivation').waitFor();
   assert(!page.url().includes(token));
   await page.locator('#activateMagic').click();
   await page.locator('.recovery-choice').nth(1).waitFor();
   assert.equal(restored,false);
   assert.equal(called[1][1].token,token);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await page.locator('.recovery-choice').first().getByRole('button',{name:'Restaurer ici'}).click();
   await page.locator('#accessBadge').filter({hasText:'Sans Pub actif'}).waitFor();
   assert.deepEqual(called[2],['/account/activate',{token,purchase_id:purchases[0].id}]);
   assert(await page.locator('#magicActivation').isHidden());
   assert.equal(await page.locator('#supportId').textContent(),purchases[0].id);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert.deepEqual(errors,[]);
   console.log(width,theme,'email recovery UI OK');
   await context.close();
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
