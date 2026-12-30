// Browser regression for the real homepage with all third-party traffic intercepted.
const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const origin=process.argv[2]||'http://127.0.0.1:8634';
const tile='<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#e6eddf"/></svg>';
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  for(const [name,width,height,reduced,mobile,skip,fail,js] of [
    ['desktop',1440,900,false,false,false,false,true],
    ['iphone',402,874,false,true,false,false,true],
    ['reduced',390,844,true,true,false,false,true],
    ['skip-by-pointer',320,740,false,true,true,false,true],
    ['map-script-failed',402,874,false,true,false,true,true],
    ['css-only',402,874,false,true,false,false,false]
  ]){
    const context=await browser.newContext({viewport:{width,height}, isMobile:mobile, hasTouch:mobile, reducedMotion:reduced?'reduce':'no-preference',javaScriptEnabled:js});
    const page=await context.newPage();
    let mapRequests=0,adRequests=0,externalPending=0;
    await page.addInitScript(()=>{
        navigator.geolocation.getCurrentPosition=success=>{window.mockGpsRequested=true;success({coords:{latitude:43.53,longitude:5.3,accuracy:8}});};
    });
    let unblock; const external=new Promise(resolve=>unblock=resolve);
    await page.route('**/*',async route=>{
        const url=new URL(route.request().url());
        if(url.origin===origin){
            if(fail&&url.pathname==='/static/js/map.js')return route.abort();
            if(url.pathname==='/map/zones'){mapRequests++;return route.fulfill({json:{zones:[],stale:false,updated_at:null}});}
            if(url.pathname==='/stations'){mapRequests++;return route.fulfill({json:{stations:[]}});}
            if(url.pathname.startsWith('/ads/')&&url.pathname.includes('adsense')){adRequests++;}
            return route.continue();
        }
        if(url.hostname==='pagead2.googlesyndication.com'||url.hostname.includes('doubleclick'))adRequests++;
        if(route.request().resourceType()==='image')return route.fulfill({contentType:'image/svg+xml',body:tile});
        // Don't release fonts/styles until after intro is hidden: it cannot
        // depend on external resources or the browser load event.
        externalPending++;await external;return route.fulfill({status:204,body:''});
    });
    try {
        await page.goto(origin,{waitUntil:'domcontentloaded'});
        const splash=page.locator('#splashScreen');
        const timing=await splash.evaluate(el=>({now:performance.now(),elapsed:el.getAnimations().find(a=>a.animationName==='fuelIntroExit')?.currentTime||0}));
        if(!reduced){
            assert.equal(await splash.isVisible(),true,name+' visible V1 intro');
            const state=await splash.evaluate(el=>({animation:getComputedStyle(el).animationName,delay:getComputedStyle(el).animationDelay,logo:getComputedStyle(el.querySelector('#splashContent')).animationName,backdrop:getComputedStyle(el).backdropFilter}));
            assert.equal(state.animation,'fuelIntroExit');
            assert.equal(state.delay,'2s');
            assert.match(state.logo,/splashFadeIn/);assert.match(state.logo,/splashZoom/);
            assert.equal(state.backdrop,'none');
        }
        if(js&&!fail) {
            await page.waitForFunction(()=>typeof map!=='undefined'&&window.mockGpsRequested===true);
            assert.equal(await page.locator('#map').count(),1);
            assert.ok(mapRequests>0,name+' map started before intro completes');
            if(!reduced)assert.equal(await splash.isVisible(),true,name+' map started under intro');
            const dot=page.locator('.user-location-dot');
            await dot.waitFor({state:'attached'});
            assert.equal(await dot.evaluate(el=>el.getBoundingClientRect().width),20);
            assert.equal(await dot.evaluate(el=>getComputedStyle(el).filter),'none');
        }
        assert.equal(await page.locator('#splashScreen .ad-slot,[data-ad-placement=splash],#splashScreen ins.adsbygoogle').count(),0);
        if(skip)await splash.click();
        await splash.waitFor({state:'hidden',timeout:4200});
        const elapsed=Math.round(timing.elapsed+(await page.evaluate(()=>performance.now()))-timing.now);
        if(skip||reduced)assert.ok(elapsed<2800,name+' skips intro promptly: '+elapsed);
        else assert.ok(elapsed>=1750&&elapsed<4000,name+' bounded intro: '+elapsed);
        assert.equal(adRequests,0);
        assert.ok(externalPending>0,'External styles intentionally delayed');
        if(js&&!fail&&!reduced&&!skip){
            const measured=await page.locator('.user-location-dot').evaluate(el=>({width:el.getBoundingClientRect().width,filter:getComputedStyle(el).filter}));
            assert.deepEqual(measured,{width:20,filter:'none'});
        }
        console.log(JSON.stringify({name,elapsed,adRequests,mapRequests,externalPending,cssOnly:!js}));
    }finally{unblock();await context.close();}
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
