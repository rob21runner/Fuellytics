/* Dashboard contract/UI fixture: no production database, network or credentials. */
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const http=require('node:http');
const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||path.resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const root=path.resolve(__dirname,'..');
const now=new Date();
const overview={
    checked_at:now.toISOString(),
    stations:{total:9786,branded:8415,corrected_locations:2301,available:9110,interrupted:236},
    reports:{pending:7,verified:28,dismissed:3,pending_by_kind:{location:4,brand:2,price:1}},
    sync:{status:'success',last_success_at:now.toISOString(),age_seconds:180,stale:false,
        started_at:now.toISOString(),finished_at:now.toISOString(),duration_ms:9800,price_count:12400,error_count:0},
    enrichment:{status:'success',finished_at:now.toISOString(),applied_count:72}
};
const data=Array.from({length:7},(_,i)=>{
    const stamp=new Date(now.getTime()-i*86400000).toISOString();
    return Array.from({length:12+i*2},(_,j)=>({
        user_id:'fixture-'+j,type:j%3===0?'new_user':'pageview',page:j%2===0?'/':'/overview',
        data:j%2===0?{latitude:48.86,longitude:2.35}:{latitude:43.52,longitude:5.45},timestamp:stamp
    }));
}).flat().concat([{user_id:'fixture-1',type:'geolocUsed',timestamp:now.toISOString()},
    {user_id:'fixture-2',type:'geolocDenied',timestamp:now.toISOString()},
    {user_id:'fixture-2',type:'stationClick',timestamp:now.toISOString()}]);
const product={station_views:112,navigation_views:64,comparison_starts:42,
    comparison_results:{road:26,straight_line:11,error:5},fuel_selections:[{fuel:'SP95',count:55},{fuel:'Gazole',count:37}],
    city_searches:[{name:'Paris',department:'Paris',count:40},{name:'Aix-en-Provence',department:'Bouches-du-Rhône',count:20}],
    ad_impressions:{splash:0,station:14},checkout_starts:{live:3,test:2},paid_purchases:{live:1,test:1}};
const mime={'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.js':'text/javascript; charset=utf-8',
    '.geojson':'application/json','.svg':'image/svg+xml','.png':'image/png','.ico':'image/x-icon'};
let rejectOverview=false,rejectAudience=false,rejectProduct=false;
const periods=[];
const server=http.createServer(async(req,res)=>{
    const url=new URL(req.url,'http://127.0.0.1');
    const json=(status,value)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(value));};
    if(url.pathname==='/api/admin/page-deliveries')return json(200,{enabled:true,available_since:'2026-12-29',total:11,pages:{map:8,overview:1,about:1,city:1},daily:[{day:now.toISOString().slice(0,10),count:11}]});
    if(url.pathname==='/api/admin/overview'){await new Promise(r=>setTimeout(r,150));return json(rejectOverview?503:200,overview);}
    if(url.pathname==='/api/admin/station-regions')return json(200,{source:'consented_station_clicks',total:6,unmapped:1,regions:[{code:'93',name:'Provence-Alpes-Côte d’Azur',count:3},{code:'11',name:'Île-de-France',count:2}]});
    if(url.pathname==='/api/admin/data'){periods.push(url.searchParams.toString());return json(rejectAudience?503:200,data);}
    if(url.pathname==='/api/admin/product')return json(rejectProduct?503:200,product);
    const file=url.pathname==='/admin'?path.join(root,'templates','admin.html'):
        url.pathname==='/favicon.ico'?path.join(root,'favicon.ico'):path.resolve(root,'.'+url.pathname);
    if(url.pathname!=='/admin'&&url.pathname!=='/favicon.ico'&&!file.startsWith(path.join(root,'static')+path.sep)){
        res.writeHead(404);res.end();return;
    }
    try {const contents=await fs.readFile(file);res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream'});res.end(contents);}
    catch {res.writeHead(404);res.end();}
});
(async()=>{
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    const origin='http://127.0.0.1:'+server.address().port;
    const browser=await chromium.launch(process.env.PLAYWRIGHT_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_EXECUTABLE}:{});
    try{
       for(const [width,height,theme] of [[1920,944,'dark'],[1440,1000,'light'],[768,1024,'dark'],[402,874,'light'],[320,700,'dark']]){
            const context=await browser.newContext({viewport:{width,height},colorScheme:theme,reducedMotion:'reduce'});
            const page=await context.newPage();const errors=[];
            page.on('pageerror',err=>errors.push(err.message));
            await context.route('**/*',route=>route.request().url().startsWith(origin)?route.continue():route.abort());
            await page.goto(origin+'/admin',{waitUntil:'domcontentloaded'});
            await page.locator('#operationsBody[aria-busy=false]').waitFor();
            await page.locator('#audienceBody[aria-busy=false]').waitFor();
            await page.locator('#productStats[aria-busy=false]').waitFor();
            await page.locator('#deliveryCard[aria-busy=false]').waitFor();
            assert.equal(await page.locator('#deliveryTotal').textContent(),'11');
            assert.equal((await page.locator('.admin-sidebar').boundingBox()).x,0);
            await page.locator('#visitMap.leaflet-container').waitFor();
            assert.equal(await page.locator('#regionTotal').textContent(),'6');
            assert.equal(await page.locator('#regionResults .region-row').count(),2);
            assert.match(await page.locator('#mapStatus').textContent(),/1 consultation/);

            await page.locator('#visitMap path.leaflet-interactive').first().waitFor();
            assert(await page.locator('#visitMap .leaflet-overlay-pane svg').first().evaluate(s=>s.getBoundingClientRect().width>100));
            await page.locator('#regionResults .region-row').first().click();
            assert(await page.locator('#visitMap path.leaflet-interactive:visible').count()>0);
            assert.match(await page.locator('#opsTotal').textContent(),/9.786/);
            assert.equal(await page.locator('#pendingCount').textContent(),'7');
            assert.equal(await page.locator('#syncChip').textContent(),'Données à jour');
            assert.equal(await page.locator('#navPending').textContent(),'7');
            assert.equal(await page.getByText('Ouvrir la file de modération').getAttribute('href'),'/admin/reports');
            assert.match(await page.locator('#productStats').textContent(),/Fiches ouvertes112/);
            assert.equal(await page.locator('#chartUsers svg').count(),1);
            assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
            await page.getByRole('button',{name:'30 jours',exact:true}).click();
            await page.locator('#productStats[aria-busy=false]').waitFor();
            assert.equal(await page.locator('[data-range="30"]').getAttribute('aria-pressed'),'true');
            assert.equal(await page.locator('#nextPeriod').isDisabled(),true);
            await page.locator('#prevPeriod').click();
            await page.locator('#audienceBody[aria-busy=false]').waitFor();
            assert.equal(await page.locator('#nextPeriod').isDisabled(),false);
            await page.locator('#nextPeriod').click();
            await page.locator('#audienceBody[aria-busy=false]').waitFor();
            await page.locator('#chartUsersBox details summary').click();
            assert(await page.locator('#chartData tbody tr').count()===30);
            await page.locator('#chartUsersBox details summary').click();
            if(width===1440){
                await page.getByRole('button',{name:'7 jours',exact:true}).click();
                await page.locator('#audienceBody[aria-busy=false]').waitFor();
                await page.evaluate(()=>window.scrollTo(0,0)); await page.screenshot({path:'.private/admin-dashboard-1440.png',fullPage:true});
                rejectOverview=rejectAudience=rejectProduct=true;
                await page.getByRole('button',{name:'Actualiser',exact:true}).click();
                await page.locator('#operationsError').waitFor();
                await page.locator('#audienceError').waitFor();
                await page.locator('#productRetry').waitFor();
                assert.equal(await page.locator('#opsTotal').textContent(),'—');
                rejectOverview=rejectAudience=rejectProduct=false;
                await page.locator('#operationsRetry').click();
                await page.locator('#audienceRetry').click();
                await page.locator('#operationsBody[aria-busy=false]').waitFor();
                await page.locator('#audienceBody[aria-busy=false]').waitFor();
                await page.locator('#productStats[aria-busy=false]').waitFor();
                assert.equal(await page.locator('#pendingCount').textContent(),'7');
            }
            if(width===402){await page.evaluate(()=>window.scrollTo(0,0));await page.screenshot({path:'.private/admin-dashboard-402.png',fullPage:true});}
            assert.deepEqual(errors,[]);
            await context.close();
            console.log('Admin dashboard passed '+width+'px '+theme);
       }
       assert(periods.some(p=>{const x=new URLSearchParams(p);return (Date.parse(x.get('to'))-Date.parse(x.get('from')))/86400000===29;}));
    }finally{await browser.close();server.close();}
})().catch(error=>{console.error(error);server.close();process.exitCode=1;});
