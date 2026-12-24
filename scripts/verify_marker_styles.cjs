const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict'),fs=require('node:fs');
const origin=process.argv[2]||'http://127.0.0.1:8010';
(async()=>{
 const browser=await chromium.launch({headless:true}),results=[];
 try{
  for(const viewport of [{width:1440,height:900},{width:390,height:844}]){
   const context=await browser.newContext({viewport});const page=await context.newPage();
   await page.route('**/*',route=>{
    const u=new URL(route.request().url());
    if(u.origin===origin){if(u.pathname==='/track')return route.fulfill({json:{status:'ok'}});return route.continue();}
    if(['unpkg.com','cdnjs.cloudflare.com'].includes(u.hostname))return route.continue();
    return route.fulfill({status:204,body:''});
   });
   await page.goto(origin,{waitUntil:'load'});
   await page.waitForFunction(()=>typeof FuelMap!=='undefined');
   const styles=await page.evaluate(()=>{
    const result=[];
    for(const [index,state] of ['normal','cheap','expensive'].entries()){
     const marker=document.createElement('div');marker.className='price-marker';
     Object.assign(marker.style,{position:'fixed',left:20+index*120+'px',top:'330px',width:'108px',height:'70px',zIndex:1600});
     marker.innerHTML=FuelMap.markerHTML({available:true,is_sold:true,price:1.799,brand:state,comparison_class:state});document.body.append(marker);
     const pin=marker.querySelector('.station-pin'),s=getComputedStyle(pin);
     result.push({state,borderColor:s.borderTopColor,borderWidth:s.borderTopWidth,radii:[s.borderTopLeftRadius,s.borderTopRightRadius,s.borderBottomRightRadius,s.borderBottomLeftRadius],priceRadius:getComputedStyle(pin.querySelector('.pin-price')).borderTopLeftRadius,brandRadius:getComputedStyle(pin.querySelector('.pin-brand')).borderBottomLeftRadius});
    }return result;
   });
   const colors={normal:'rgb(37, 76, 145)',cheap:'rgb(8, 127, 79)',expensive:'rgb(198, 56, 66)'};
   for(const s of styles){assert.equal(s.borderColor,colors[s.state]);assert.equal(s.borderWidth,'2px');assert.deepEqual(s.radii,['5px','5px','5px','5px']);assert.equal(s.priceRadius,'3px');assert.equal(s.brandRadius,'3px');}
   results.push({viewport,styles});
   await page.screenshot({path:`.private/marker-styles-${viewport.width}.png`});await context.close();
  }
  fs.writeFileSync('benchmarks/marker-styles.json',JSON.stringify(results,null,2)+'\n');console.log(JSON.stringify(results));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
