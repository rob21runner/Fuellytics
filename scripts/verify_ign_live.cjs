/* One synthetic public-city departure; no real user's GPS and no mocked IGN. */
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const fs=require('node:fs'),origin=process.argv[2]||'http://127.0.0.1:8010';
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage(),http=[];
  page.on('response',response=>{if(new URL(response.url()).hostname==='data.geopf.fr')http.push({path:new URL(response.url()).pathname,status:response.status()});});
  await page.route('**/*',route=>{
   const u=new URL(route.request().url());
   if(u.origin===origin){if(u.pathname==='/track')return route.fulfill({json:{status:'ok'}});return route.continue();}
   if(['unpkg.com','cdnjs.cloudflare.com','data.geopf.fr'].includes(u.hostname))return route.continue();
   return route.fulfill({status:204,body:''});
  });
  await page.goto(origin,{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>typeof FuelTripRouting!=='undefined');
  const result=await page.evaluate(async()=>{
   const origin={lat:43.54,lon:5.28},options={radius:20,liters:40,consumption:6.5,stationId:13122001};
   const response=await fetch(`/stations?${new URLSearchParams({...FuelTripRouting.bounds(origin,options.radius),fuel:'E10',hide_ruptures:'true',limit:'2000'})}`);
   if(!response.ok)throw new Error('Station data unavailable');
   const selection=FuelTripRouting.shortlist(await response.json(),origin,options);
   const r=await FuelTripRouting.compare(selection,origin,options);
   return {mode:r.mode,warning:r.warning,warning_code:r.warning_code,requested_count:r.requested_count,candidate_count:r.candidate_count,failures:r.failures,km:r.selected?.round_trip_km,minutes:r.selected?.duration_minutes};
  });
  const report={checked_at:new Date().toISOString(),synthetic_origin:true,mocked:false,...result,http};
  fs.writeFileSync('benchmarks/ign-live.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
 }finally{await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
