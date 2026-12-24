const {chromium}=require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert=require('node:assert/strict');
const origin=process.argv[2]||'http://127.0.0.1:8010';

(async()=>{
    const browser=await chromium.launch();
    try {
        for(const width of [1440,390,320]){
            const context=await browser.newContext({
                viewport:{width,height:844},geolocation:{latitude:48.85,longitude:2.35},
                permissions:['geolocation']
            });
            const errors=[],trendRequests=[],page=await context.newPage();
            page.on('pageerror',error=>errors.push(error.message));
            page.on('request',request=>{
                if(new URL(request.url()).pathname.endsWith('/tendance')) trendRequests.push(request.url());
            });
            await context.addInitScript(()=>localStorage.setItem('preferredFuel','SP98'));
            await page.goto(origin+'/prix-carburant',{waitUntil:'domcontentloaded'});
            await page.getByLabel('Ville ou code postal').fill('13100');
            await page.getByRole('button',{name:'Rechercher'}).click();
            await page.waitForURL('**/prix-carburant/aix-en-provence/e10');
            assert.match(await page.getByRole('heading',{level:1}).textContent(),/E10 à Aix-en-Provence/);
            assert((await page.locator('.city-station').count())>0);
            assert.match(await page.locator('link[rel=canonical]').getAttribute('href'),/\/prix-carburant\/aix-en-provence\/e10$/);
            const dimensions=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);
            assert(dimensions[0]<=dimensions[1]);
            await page.getByRole('link',{name:'Gazole',exact:true}).click();
            await page.waitForURL('**/prix-carburant/aix-en-provence/gazole');
            assert.match(await page.getByRole('heading',{level:1}).textContent(),/Gazole à Aix-en-Provence/);
            assert.equal(trendRequests.length,0);
            const trend=page.locator('.city-trend > summary');
            const trendResponse=page.waitForResponse(response=>response.url().endsWith('/gazole/tendance'));
            await trend.click();
            const response=await trendResponse;
            assert(response.ok());
            const data=await response.json();
            await page.getByText('Sur 24 heures',{exact:true}).waitFor();
            await page.getByText('Sur 7 jours',{exact:true}).waitFor();
            if(data.daily.length){
                assert.equal(await page.locator('.city-trend-chart svg circle').count(),7);
                await page.getByText('Voir les prix par jour',{exact:true}).click();
                assert.equal(await page.locator('.city-trend-values tbody tr:visible').count(),7);
            } else {
                await page.getByText('Pas assez de relevés comparables pour tracer la courbe.').waitFor();
            }
            assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
            await page.screenshot({path:`.private/city-prices-${width}.png`});
            await trend.click();
            await trend.click();
            assert.equal(trendRequests.length,1);
            await page.getByRole('link',{name:'Voir sur la carte',exact:true}).click();
            await page.waitForFunction(()=>typeof map!=='undefined'&&typeof map.getZoom==='function'&&
                map.getZoom()===13&&typeof fuelType!=='undefined'&&fuelType==='GAZOLE');
            assert(Math.abs(await page.evaluate(()=>map.getCenter().lat)-43.53)<.15);
            assert.equal(await page.evaluate(()=>localStorage.getItem('preferredFuel')),'SP98');
            await page.goBack();
            const station=page.locator('.city-station a').first();
            const id=new URL(await station.getAttribute('href'),origin).hash.match(/station=(\d+)$/)[1];
            await station.click();
            await page.locator('#stationInfo .station-header h2').waitFor();
            assert.equal(await page.evaluate(()=>String(selectedDetail.id)),id);
            assert.equal(await page.evaluate(()=>fuelType),'GAZOLE');
            assert.deepEqual(errors,[]);
            await context.close();
            console.log(`City prices passed at ${width}px`);
        }
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
