const assert=require("node:assert/strict");
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||"../../RobCore/frontend/node_modules/playwright");
const origin=process.argv[2];
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_EXECUTABLE||undefined});
 try{
 for (const [width,height,colorScheme] of [[1440,900,"light"],[402,874,"dark"],[320,700,"light"]]){
  const context=await browser.newContext({viewport:{width,height},colorScheme,javaScriptEnabled:false,deviceScaleFactor:1});
  await context.route("**/*",route=>route.request().url().startsWith(origin)?route.continue():route.abort());
  const page=await context.newPage();
  await page.goto(origin+"/");
  assert.equal(await page.locator('a[href="/prix-carburant"]').count(),0);
  assert.equal(await page.locator(".fuel-nav a").count(),3);
  const stats=page.locator('a[href="/overview"]').first();
  await stats.click();
  const link=page.getByRole("link",{name:/Prix par ville/i});
  await link.waitFor({state:"visible"});
  await link.click();
  const check=async (heading)=>{
   await page.getByRole("heading",{level:1,name:heading}).waitFor();
   assert.equal(await page.locator("h1").count(),1);
   const canonical=await page.locator('link[rel="canonical"]').getAttribute("href");
   assert.equal(canonical,page.url());
   const sizes=await page.evaluate(()=>({w:innerWidth,sw:document.documentElement.scrollWidth}));
   assert.ok(sizes.sw<=sizes.w,JSON.stringify({url:page.url(),sizes}));
  };
  await check(/Prix des carburants par ville/);
  await page.getByRole("link",{name:/Provence-Alpes-Côte d’Azur/}).first().click();
  await check(/Provence-Alpes-Côte d’Azur/);
  await page.getByRole("link",{name:/Bouches-du-Rhône/}).first().click();
  await check(/Bouches-du-Rhône/);
  await page.getByRole("link",{name:"Aix-en-Provence",exact:true}).click();
  await check(/Stations-service et carburants à Aix-en-Provence/);
  await page.getByRole("link",{name:/TotalEnergies/}).click();
  await check(/TotalEnergies.*Aix-en-Provence/);
  await page.getByRole("link",{name:/Carrefour/}).click();
  await check(/Carrefour.*Gardanne/);
  await context.close();
  console.log("Directory navigation without JavaScript passed",width,colorScheme);
 }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);});
