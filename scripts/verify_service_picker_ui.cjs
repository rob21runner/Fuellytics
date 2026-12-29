// Service selection in the actual map page, with deterministic mock map responses.
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const origin=process.argv[2];
(async()=>{
const browser=await chromium.launch({headless:true});
try{
  for(const viewport of [{width:1440,height:900},{width:402,height:874},{width:320,height:650}])for(const colorScheme of ['light','dark']){
    const mobile=viewport.width<500;
    const context=await browser.newContext({viewport,colorScheme,isMobile:mobile,hasTouch:mobile,deviceScaleFactor:mobile?3:1,reducedMotion:viewport.width===320?'reduce':'no-preference',permissions:['geolocation'],geolocation:{latitude:43.529,longitude:5.447,accuracy:8}});
    const page=await context.newPage(),errors=[],requests=[];
    page.on('pageerror',err=>errors.push(err.message));
    await page.route('**/*',route=>{
      const u=new URL(route.request().url());
      if(u.origin!==origin)return route.fulfill({status:204,body:''});
      if(u.pathname==='/map/zones')return route.fulfill({json:{zones:[],stale:false,updated_at:null}});
      if(u.pathname==='/stations'){requests.push(Object.fromEntries(u.searchParams));return route.fulfill({json:[]});}
      if(u.pathname==='/monetization/status')return route.fulfill({json:{ad_free:false,campaign:null}});
      if(u.pathname.startsWith('/track'))return route.fulfill({json:{}});
      return route.continue();
    });
    await page.goto(origin,{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>map.getZoom()>=11);
    await page.locator('#showFilters').click();
    const picker=page.getByRole('combobox',{name:'Service sur place'}),menu=page.locator('#stationServiceMenu');
    assert.equal(await picker.getAttribute('aria-expanded'),'false');
    assert.equal(await page.locator('#stationServiceValue').innerText(),'Tous les services');
    if(mobile)await picker.tap();else await picker.click();
    await menu.waitFor({state:'visible'});
    await page.waitForTimeout(200);
    const geometry=await page.evaluate(()=>{
      const trigger=document.querySelector('#stationServiceTrigger').getBoundingClientRect();
      const popup=document.querySelector('#stationServiceMenu').getBoundingClientRect(),dock=document.querySelector('.map-options').getBoundingClientRect();
      return {offset:Math.min(Math.abs(popup.top-trigger.bottom),Math.abs(trigger.top-popup.bottom)),left:Math.abs(popup.left-trigger.left),width:Math.abs(popup.width-trigger.width),inside:popup.top>=0&&popup.bottom<=innerHeight+1&&popup.left>=0&&popup.right<=innerWidth+1,rows:[...document.querySelectorAll('.service-option')].map(e=>e.getBoundingClientRect().height),dock:dock.width,settings:document.querySelector('#showSettings').getBoundingClientRect().width,scroll:document.documentElement.scrollWidth,viewport:innerWidth};
    });
    assert.ok(geometry.offset<=8&&geometry.left<=1&&geometry.width<=1&&geometry.inside,JSON.stringify(geometry));
    assert.ok(geometry.rows.every(h=>h>=44)&&geometry.scroll<=geometry.viewport&&geometry.settings>=44,JSON.stringify(geometry));
    assert.equal(await menu.getByRole('option',{selected:true}).innerText(),'Tous les services');
    if(process.argv[3])await page.screenshot({path:path.join(process.argv[3],`service-picker-${viewport.width}-${colorScheme}.png`)});
    // Escape closes only the custom list, not the dialog. Home/End + Enter
    // selects, updates the summary, then Apply sends the real filter request.
    await page.keyboard.press('Escape');
    assert.ok(await menu.isHidden());
    assert.ok(await page.locator('#stationFilters').isVisible());
    await picker.focus();await page.keyboard.press('ArrowDown');await page.keyboard.press('End');
    assert.equal(await picker.getAttribute('aria-activedescendant'),'station-service-option-6');
    await page.keyboard.press('Enter');
    assert.equal(await page.locator('#stationService').inputValue(),'douches');
    assert.ok(await page.locator('#stationServiceHint').isVisible());
    await picker.click();
    assert.equal(await menu.getByRole('option',{selected:true}).innerText(),'Douches');
    await page.locator('#openNow').click();
    assert.ok(await menu.isHidden());
    await picker.click();
    // A touch/mouse option can be selected even when the menu overlaps the
    // dialog's footer. Type-ahead is also supported.
    await page.keyboard.press('l');
    assert.equal(await picker.getAttribute('aria-activedescendant'),'station-service-option-1');
    const lavage=menu.getByRole('option',{name:'Lavage',exact:true});
    if(mobile)await lavage.tap();else await lavage.click();
    assert.equal(await page.locator('#stationServiceValue').innerText(),'Lavage');
    const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/stations'&&new URL(r.url()).searchParams.get('service')==='lavage');
    await page.getByRole('button',{name:'Appliquer',exact:true}).click();
    await response;
    assert.equal(requests.at(-1).service,'lavage');
    await page.locator('#showFilters').click();assert.equal(await page.locator('#stationServiceValue').innerText(),'Lavage');
    await page.getByRole('button',{name:/R.initialiser/}).click();
    await page.locator('#showFilters').click();assert.equal(await page.locator('#stationServiceValue').innerText(),'Tous les services');
    await page.getByRole('button',{name:'Fermer les filtres'}).click();
    assert.equal(await page.locator('#showSettings').getAttribute('href'),'/account');
    assert.ok(await page.locator('#showSettings').isVisible());
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({viewport,colorScheme,geometry,keyboard:true,persistedFilter:true,reset:true,settings:true}));
    await context.close();
  }
}finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
