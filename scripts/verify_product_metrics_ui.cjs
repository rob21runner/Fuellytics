/* Browser flow uses the isolated SQLite fixture server. */
const {chromium}=require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert=require('node:assert/strict');
const origin=process.argv[2];

(async()=>{
    assert(origin&&/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)&&!origin.endsWith(':8010'));
    const browser=await chromium.launch();
    try {
        const visitor=await browser.newContext({viewport:{width:390,height:844}});
        const page=await visitor.newPage();
        const events=[],errors=[];
        page.on('pageerror',error=>errors.push(error.message));
        function capture(req) {
            if(new URL(req.url()).pathname==='/track/')try{events.push(req.postDataJSON());}catch{}
        }
        page.on('request',capture);
        await visitor.route('https://www.google.com/maps/**',route=>route.fulfill({body:'Navigation'}));
        await visitor.route('https://routing.openstreetmap.de/**',route=>{
            const coords=new URL(route.request().url()).pathname.split('/').at(-1).split(';').map(p=>p.split(',').map(Number));
            return route.fulfill({json:{code:'Ok',routes:[{distance:1200,duration:150,legs:[{},{}],
                geometry:{type:'LineString',coordinates:coords}}]}});
        });
        await page.goto(origin+'/#fuel=SP95&lat=48.85&lon=2.35&station=1',{waitUntil:'domcontentloaded'});
        await page.locator('#stationInfo .station-header h2').waitFor();
        await page.locator('#stationActions .navigation-button').click();
        assert.equal(events.length,0);
        assert.equal(await page.evaluate(()=>localStorage.getItem('userId')),null);
        await page.locator('#stationActions .navigation-button').click();
        await page.locator('#stationInfo [data-privacy-settings]').click();
        const impression=page.waitForResponse(r=>new URL(r.url()).pathname==='/track/'&&r.ok()&&
            r.request().postDataJSON().type==='adImpression',{timeout:8000});
        await page.getByRole('button',{name:'Autoriser la mesure',exact:true}).click();
        await page.locator('#privacyDialog').waitFor({state:'detached'});
        await page.locator('#panelHandle').click();
        await page.locator('[data-ad-placement=station]').scrollIntoViewIfNeeded();
        try {await impression;} catch(error) {
            const debug=await page.locator('[data-ad-placement=station]').evaluate(el=>({
                consent:analyticsAllowed(), scope:el.dataset.adScope,
                box:el.getBoundingClientRect().toJSON(), panel:document.getElementById('stationInfo').getBoundingClientRect().toJSON()
            }));
            console.error(JSON.stringify({debug,eventTypes:events.map(event=>event?.type),errors}));
            throw error;
        }
        assert.equal(events.filter(e=>e.type==='adImpression'&&e.data.placement==='splash').length,0);
        await page.locator('#stationActions .navigation-button').click();
        assert.equal(events.filter(e=>e.type==='navigationLaunch').length,0);
        for(let i=0;i<2;i++){
            if((await page.locator('.gps-choice').getAttribute('open'))===null)await page.locator('#stationActions .navigation-button').click();
            const ready=page.waitForResponse(r=>new URL(r.url()).pathname==='/track/'&&r.ok()&&
                r.request().postDataJSON().type==='navigationLaunch');
            await page.getByRole('link',{name:'Google Maps',exact:true}).click();
            await ready;
        }
        await page.locator('#stationActions .navigation-button').click();
        await page.locator('.trip-open').click();
        await page.getByRole('combobox',{name:'Point de départ'}).click();await page.getByRole('option',{name:'Centre de la carte',exact:true}).click();
        const comparison=page.waitForResponse(r=>new URL(r.url()).pathname==='/track/'&&r.ok()&&
            r.request().postDataJSON().type==='comparisonResult');
        await page.locator('.trip-submit').click();
        await comparison;
        const view=events.find(e=>e.type==='stationOpen').data.viewId;
        assert.equal(events.filter(e=>e.type==='stationOpen').length,1);
        assert(events.filter(e=>e.type==='navigationLaunch').every(e=>e.data.viewId===view));
        assert(events.filter(e=>e.type==='comparisonResult').every(e=>Object.keys(e.data).length===1));
        const cityPage=await visitor.newPage();
        cityPage.on('request',capture);
        cityPage.on('pageerror',error=>errors.push(error.message));
        await cityPage.goto(origin+'/prix-carburant',{waitUntil:'domcontentloaded'});
        await cityPage.getByLabel('Ville ou code postal').fill('75001');
        const city=cityPage.waitForResponse(r=>new URL(r.url()).pathname==='/track/'&&r.ok()&&r.request().postDataJSON().type==='citySearch');
        await cityPage.getByRole('button',{name:'Rechercher'}).click();
        assert.deepEqual((await city).request().postDataJSON().data,{city:'paris'});
        assert.equal(new URL(cityPage.url()).hash,'');
        await cityPage.locator('[data-privacy-settings]').click();
        await cityPage.getByRole('button',{name:'Refuser la mesure',exact:true}).click();
        await cityPage.locator('#privacyDialog').waitFor({state:'detached'});
        assert.equal(await page.evaluate(()=>analyticsAllowed()),false);
        const count=events.length;
        await page.evaluate(()=>trackEvent('comparisonStart'));
        assert.equal(events.length,count);
        assert.deepEqual(errors,[]);
        await visitor.close();

        const staff=await browser.newContext({
            httpCredentials:{username:'qa-moderator',password:'local-report-qa'},
            viewport:{width:390,height:844},
            extraHTTPHeaders:{Referer:origin+'/admin'}
        });
        const admin=await staff.newPage();
        await admin.goto(origin+'/admin',{waitUntil:'domcontentloaded'});
        const product=admin.locator('#productStats');
        await product.getByText('Fiches et navigation').waitFor();
        assert.match(await product.textContent(),/Fiches ouvertes1Fiches suivies d’un lancement GPS1/);
        assert.match(await product.textContent(),/Calculs lancés1/);
        assert.match(await product.textContent(),/Villes recherchéesParis1/);
        assert.match(await product.textContent(),/Dans les fiches1/);
        const requests=[];
        admin.on('request',request=>{if(new URL(request.url()).pathname==='/api/admin/product')requests.push(new URL(request.url()));});
        const nextPeriod=admin.waitForResponse(response=>new URL(response.url()).pathname==='/api/admin/product');
        await admin.getByRole('button',{name:'30 jours',exact:true}).click();
        await nextPeriod;
        await product.getByText('Fiches et navigation').waitFor();
        assert.equal(await admin.getByRole('button',{name:'30 jours'}).getAttribute('aria-pressed'),'true');
        assert.equal((Date.parse(requests[0].searchParams.get('to'))-Date.parse(requests[0].searchParams.get('from')))/86400000,29);
        await admin.locator('.product-box').screenshot({path:'.private/product-metrics-390.png'});
        console.log('Consent, station funnel, comparison, impressions, city search and admin period passed.');
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
