const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch({headless:true}),results=[];
 try {
  for(const state of ['granted','prompt_allowed','prompt_denied','denied','without_permissions','query_error','unsupported','granted_after_pan','granted_after_pan_manual']) {
   const context=await browser.newContext({viewport:{width:390,height:844}});
   await context.addInitScript(({state})=>{
    window.geoCalls=0;
    Object.defineProperty(navigator,'permissions',{value:state==='without_permissions'?undefined:{query:async()=>{
     if(state==='query_error')throw new Error('Permission inspection unavailable');
     return {state:state.startsWith('granted')?'granted':state==='denied'?'denied':'prompt',addEventListener(){}};
    }}});
    Object.defineProperty(navigator,'geolocation',{value:state==='unsupported'?undefined:{getCurrentPosition(success,failure){
     geoCalls++;
     if(state==='denied'||state==='prompt_denied')return failure({code:1});
     if(state.startsWith('granted_after_pan'))window.deliverLocation=()=>success({coords:{latitude:43.54,longitude:5.28}});
     else success({coords:{latitude:43.54,longitude:5.28}});
    }}});
   },{state});
   const page=await context.newPage(),tracked=[],errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.origin===origin){if(u.pathname==='/track'){try{tracked.push(route.request().postDataJSON());}catch{}return route.fulfill({json:{status:'ok'}});}return route.continue();}
    if(['unpkg.com','cdnjs.cloudflare.com'].includes(u.hostname))return route.continue();
    return route.fulfill({status:204,body:''});
   });
   await page.goto(origin,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>typeof map!=='undefined'&&typeof locationRequest!=='undefined');
   if(['granted','prompt_allowed','without_permissions','query_error'].includes(state)) {
    await page.waitForFunction(()=>map.getZoom()===13);
    const center=await page.evaluate(()=>map.getCenter());assert.ok(Math.abs(center.lat-43.54)<.001&&Math.abs(center.lng-5.28)<.001);
    assert.equal(await page.evaluate(()=>geoCalls),1);
   } else if(state.startsWith('granted_after_pan')) {
    await page.waitForFunction(()=>typeof deliverLocation==='function');
    await page.evaluate(state=>{map.setView([48.85,2.35],12,{animate:false});if(state==='granted_after_pan_manual')document.getElementById('locateMe').click();deliverLocation();},state);
    if(state==='granted_after_pan_manual'){await page.waitForFunction(()=>map.getZoom()===13);assert.ok(Math.abs((await page.evaluate(()=>map.getCenter())).lat-43.54)<.001);}
    else assert.ok(Math.abs((await page.evaluate(()=>map.getCenter())).lat-48.85)<.001);
   } else {
    await page.waitForFunction(()=>locationRequest===null);
    assert.equal(await page.evaluate(()=>geoCalls),state==='unsupported'?0:1);assert.equal(await page.evaluate(()=>map.getZoom()),6);
   }
   assert.ok(!/latitude|longitude/.test(JSON.stringify(tracked)));assert.deepEqual(errors,[]);
   results.push({state,requested_on_open:state!=='unsupported',no_location_analytics:true,passes:true});
   await context.close();
  }
  fs.writeFileSync('benchmarks/geolocation-ui.json',JSON.stringify(results,null,2)+'\n');console.log(JSON.stringify(results));
 } finally {await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
