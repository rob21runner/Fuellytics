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
   assert(await page.locator('#audienceChoice').evaluate(el=>{const b=el.getBoundingClientRect();return b.right<=innerWidth&&b.left>=0&&b.top>=0&&b.bottom<=innerHeight}));
   await page.screenshot({path:'.private/audience-choice-'+width+'-'+colorScheme+'.png'});
   await page.getByRole('button',{name:'Refuser',exact:true}).click();
   await page.locator('#audienceChoice').waitFor({state:'detached'});
   await page.reload();await page.waitForTimeout(300);
   assert.equal(await page.locator('#audienceChoice').count(),0);
   assert.equal(tracks.length,0);
   await context.clearCookies();await page.reload();
   await page.locator('#audienceChoice').waitFor();
   await page.getByRole('button',{name:'Autoriser',exact:true}).click();
   await page.locator('#audienceChoice').waitFor({state:'detached'});
   await page.waitForTimeout(350);
   assert(tracks.length>=2);
   await page.goto(origin+'/admin#audience');await page.locator('#deliveryCard[aria-busy=false]').waitFor();
   assert(Number((await page.locator('#deliveryTotal').textContent()).replace(/\D/g,''))>=3);
   assert.equal((await page.locator('.admin-sidebar').boundingBox()).x,0);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   assert.deepEqual(errors,[]);
   console.log(width,colorScheme,'anonymous counts, opt-in and layout passed');
   await context.close();
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);})
