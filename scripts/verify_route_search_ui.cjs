const {chromium}=require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert=require('node:assert/strict');
const origin=process.argv[2]||'http://127.0.0.1:8010';
const live=process.argv.includes('--live');

async function mockJourney(page, requests) {
    const start=[5.44,43.53],end=[5.8,43.53];
    const stations=[
        {id:101,brand:'Station vérifiée',address:'Rue du Test',city:'Aix-en-Provence',lat:43.532,lon:5.5,price:1.75},
        {id:102,brand:'Détour trop long',lat:43.533,lon:5.51,price:1.69},
        {id:103,brand:'Hors du corridor',lat:43.65,lon:5.5,price:1.55}
    ].map(row=>({...row,opening_state:'open',fuel:'E10',available:true,is_sold:true,freshness:'fresh'}));
    const town=(nom,coordinates,codeDepartement)=>({nom,centre:{coordinates},codeDepartement});
    await page.route('https://geo.api.gouv.fr/communes?*',route=>{
        const query=new URL(route.request().url()).searchParams;
        return route.fulfill({json:query.get('nom')==='Aix'?
            [town('Aix-en-Provence',start,'13'),town('Aix-les-Bains',[5.91,45.68],'73')]:
            [town('Destination',end,'83')]});
    });
    await page.route('https://routing.openstreetmap.de/routed-car/route/**',route=>{
        const url=new URL(route.request().url());
        const points=url.pathname.split('/').at(-1).split(';').map(value=>value.split(',').map(Number));
        requests.road.push(points);
        const distance=points.length===2?31000:points[1][0]===5.5?33400:38000;
        return route.fulfill({json:{code:'Ok',waypoints:points.map(location=>({location})),routes:[{
            distance,duration:distance/15,legs:points.slice(1).map(()=>({})),
            ...(points.length===2?{geometry:{type:'LineString',coordinates:[start,end]}}:{})
        }]}});
    });
    await page.route('**/trips/corridor',route=>{
        requests.cells.push(route.request().postDataJSON());
        return route.fulfill({json:{stations,truncated:false}});
    });
    await page.route('**/stations?*',route=>route.fulfill({json:stations}));
    await page.route('**/stations/101',route=>{
        const [row]=stations;
        return route.fulfill({json:{...row,location:{lat:row.lat,lon:row.lon},fuels:[row],history:{},services:[]}});
    });
}

(async()=>{
    const browser=await chromium.launch();
    try {
        for(const width of live?[390]:[1440,390,320]){
            const page=await browser.newPage({viewport:{width,height:844}});
            const errors=[],requests={road:[],cells:[]};
            page.on('pageerror',error=>errors.push(error.message));
            await page.addInitScript(()=>localStorage.setItem('preferredFuel','E10'));
            if(!live)await mockJourney(page,requests);
            await page.goto(origin,{waitUntil:'domcontentloaded'});
            await page.locator('#splashScreen').waitFor({state:'hidden'});
            await page.getByRole('button',{name:'Stations sur mon trajet',exact:true}).click();
            await page.getByLabel('Départ',{exact:true}).fill(live?'13100':'Aix');
            await page.getByLabel('Destination',{exact:true}).fill(live?'Pertuis':'Destination');
            const submit=page.locator('#routeSubmit');
            await submit.click();
            if(!live){
                await page.getByText('Choisissez les communes, puis relancez la recherche.').waitFor();
                assert.equal(requests.road.length,0);
                await page.getByRole('combobox',{name:'Commune de départ'}).click();
                await page.getByRole('option',{name:'Aix-en-Provence (13)',exact:true}).click();
                await submit.click();
                const result=page.getByRole('button',{name:/Station vérifiée/});
                await result.waitFor();
                assert.match(await result.innerText(),/\+2,4 km/);
                assert.equal(await page.locator('.route-result').count(),1);
                assert.equal(requests.road.length,3);
                assert.equal(requests.cells.length,1);
                const payload=requests.cells[0];
                assert.deepEqual(Object.keys(payload).sort(),['cells','fuel']);
                assert(payload.cells.every(cell=>cell.length===2&&cell.every(Number.isInteger)));
                const fits=await page.locator('#routeSearch').evaluate(el=>el.scrollWidth<=el.clientWidth+1);
                assert(fits);
                await page.screenshot({path:`.private/route-search-${width}.png`});
                await result.click();
                await page.locator('.station-header h2').getByText('Station vérifiée').waitFor();
                assert.equal(await page.evaluate(()=>Boolean(itineraryLayer)),true);
                await page.locator('#closeStation').click();
                await page.locator('#showRoute').click();
                await page.locator('#routeClear').click();
                assert.equal(await page.evaluate(()=>Boolean(itineraryLayer)),false);
            }else{
                await page.waitForFunction(()=>!document.getElementById('routeSubmit').disabled ||
                    ['Departure','Destination'].every(id=>document.getElementById('route'+id+'Choice').options.length===2));
                for(const [id,prefix] of [['Departure','Aix-en-Provence'],['Destination','Pertuis']]){
                    await page.locator('#route'+id+'Choice').evaluate((select,prefix)=>{
                        if(select.hidden)return;
                        const option=[...select.options].find(item=>item.text.startsWith(prefix));
                        if(option){select.value=option.value;select.dispatchEvent(new Event('change'));}
                    },prefix);
                }
                if(await page.locator('#routeStatus').textContent()==='')await submit.click();
                await page.waitForFunction(()=>!document.getElementById('routeSubmit').disabled,{},{timeout:42000});
                const status=await page.locator('#routeStatus').textContent();
                console.log('Live journey:',status);
                assert.match(status,/Aix-en-Provence.*Pertuis.*km\./);
                assert.equal(await page.evaluate(()=>Boolean(itineraryLayer)),true);
            }
            assert.deepEqual(errors,[]);
            console.log(`Route search passed at ${width}px`);
            await page.close();
        }
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
