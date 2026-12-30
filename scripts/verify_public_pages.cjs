const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');const path=require('node:path');
const origin=process.argv[2]||'http://127.0.0.1:8128';
const dates=['2026-12-19','2026-12-20','2026-12-21','2026-12-22','2026-12-23','2026-12-24','2026-12-25'];
const history=Object.fromEntries(dates.map((date,i)=>[date,{min:{adresse:'10 rue de la Gare',ville:'Aix-en-Provence',prix:1.55+i/100,services:'{"service":["Automate CB 24/24"]}'},max:{adresse:'12 avenue de la Liberté',ville:'Marseille',prix:2.05+i/100,services:'{"service":["Lavage automatique"]}'}}]));
const tile='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#e6eddf"/><path d="M0 128H256M128 0V256M0 0L256 256" stroke="#b3c5a5" stroke-width="1"/></svg>';
(async()=>{const browser=await chromium.launch({headless:true});try{
 for(const [width,height] of [[320,740],[390,844],[402,874],[430,932],[1440,1000]])for(const scheme of ['light','dark']){
  const context=await browser.newContext({viewport:{width,height},isMobile:width<500,hasTouch:width<500,deviceScaleFactor:width<500?2:1,colorScheme:scheme});
  const page=await context.newPage();let failure=false;let lastRecap,lastZone;const errors=[];page.on('pageerror',err=>errors.push(err.message));
  await page.route('**/*',route=>{const u=new URL(route.request().url());if(u.origin===origin){
   if(u.pathname==='/recap'){lastRecap=Object.fromEntries(u.searchParams);return failure?route.fulfill({status:503,body:'unavailable'}):route.fulfill({json:{station_count:12345,avg_price:dates.map((_,i)=>1.72+i/100),min_price:dates.map((_,i)=>1.55+i/100),max_price:dates.map((_,i)=>2.05+i/100),date:dates,history,cheapest_ville:'Aix-en-Provence'}})}
   if(u.pathname==='/recap/price'){lastZone=Object.fromEntries(u.searchParams);return route.fulfill({json:[{nom:'Provence-Alpes-Côte d’Azur',valeur:1.6},{nom:'Bretagne',valeur:1.75},{nom:'Île-de-France',valeur:2.1},{nom:'Bouches-du-Rhône',valeur:1.72}]})}
   if(u.pathname==='/monetization/status')return route.fulfill({json:{ad_free:false,campaign:null}});if(u.pathname.startsWith('/track'))return route.fulfill({json:{}});return route.continue();}
   if(['unpkg.com','cdnjs.cloudflare.com','fonts.googleapis.com','fonts.gstatic.com','cdn.plot.ly'].includes(u.hostname))return route.continue();if(route.request().resourceType()==='image')return route.fulfill({contentType:'image/svg+xml',body:tile});return route.fulfill({status:204,body:''});});
  await page.goto(origin+'/overview',{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>document.querySelector('#summaryBox').getAttribute('aria-busy')==='false'&&document.querySelector('#pricePlot').data?.length===3&&document.querySelector('#zoneSelect').options.length>1);
  assert.equal(await page.locator('#stat-stations').innerText(),'12 345');
  await page.locator('#historyDateTrigger').click();await page.locator('#historyDateMenu .fuel-picker-option').first().click();assert.match(await page.locator('#moins .extreme-price').innerText(),/1,550/);
  await page.locator('#departementButton').click();await page.waitForFunction(()=>document.querySelector('#summaryBox').getAttribute('aria-busy')==='false'&&document.querySelector('#zoneSelect').options.length>20);assert.equal(lastZone.zone_type,'departement');
  const zone=await page.locator('#zoneSelect option').nth(1).getAttribute('value');await page.locator('#zoneSelectTrigger').click();await page.locator('#zoneSelectMenu').getByRole('option',{name:zone,exact:true}).click();await page.waitForFunction(zone=>document.querySelector('#selectedZoneTitle').textContent===zone,zone);assert.equal(lastRecap.zone,zone);
  await page.locator('#fuelSelectTrigger').click();await page.locator('#fuelSelectMenu').getByRole('option',{name:'SP98',exact:true}).click();await page.waitForFunction(()=>document.querySelector('#summaryBox').getAttribute('aria-busy')==='false');assert.equal(lastRecap.fuel,'SP98');
  if(width===402&&scheme==='light'){failure=true;await page.locator('#fuelSelectTrigger').click();await page.locator('#fuelSelectMenu').getByRole('option',{name:'E10',exact:true}).click();await page.locator('#overviewRetry').waitFor({state:'visible'});failure=false;await page.locator('#overviewRetry').click();await page.waitForFunction(()=>document.querySelector('#summaryBox').getAttribute('aria-busy')==='false'&&document.querySelector('#overviewRetry').hidden);}
  const measure=()=>page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,nav:document.querySelector('.public-nav').getBoundingClientRect().width,theme:getComputedStyle(document.body).backgroundColor,heading:document.querySelector('h1').innerText,broken:[...document.querySelectorAll('main .surface')].filter(el=>el.getBoundingClientRect().right>innerWidth+1).length}));
  const stats=await measure();assert.ok(stats.scroll<=width&&stats.broken===0,JSON.stringify(stats));
  if(process.argv[3]&&[402,1440].includes(width))await page.screenshot({path:path.join(process.argv[3],`fuel-stats-${width}-${scheme}.png`),fullPage:true});
  await page.locator('.public-nav a[href="/about"]').click();await page.waitForLoadState('domcontentloaded');
  const about=await measure();assert.ok(about.scroll<=width&&about.broken===0,JSON.stringify(about));
  for(const id of ['sources','methode','projet','installation','privacy','routing']){assert.equal(await page.locator('#'+id).count(),1);await page.locator(`.about-contents a[href="#${id}"]`).click();await page.waitForFunction(id=>location.hash==='#'+id,id);}
  await page.locator('[data-privacy-settings]').click();await page.locator('#privacyDialog').waitFor({state:'visible'});await page.locator('#privacyDialog button').last().click();
  await page.evaluate(()=>window.scrollTo(0,0));if(process.argv[3]&&[402,1440].includes(width))await page.screenshot({path:path.join(process.argv[3],`fuel-about-${width}-${scheme}.png`),fullPage:true});
  assert.deepEqual(errors,[]);console.log(JSON.stringify({width,scheme,stats,about,interactions:'ok'}));await context.close();
 }
}finally{await browser.close()}})().catch(err=>{console.error(err);process.exitCode=1});
