/* Real Leaflet and app UI, deterministic station responses; no customer writes. */
const {chromium}=require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert=require('node:assert/strict');
const fs=require('node:fs');
const origin=process.argv[2]||'http://127.0.0.1:8010';
const report=[];
(async()=>{
    const browser=await chromium.launch({headless:true});
    try {
        for(const viewport of [{width:1440,height:900},{width:390,height:844},{width:320,height:740}]) {
            const context=await browser.newContext({viewport});
            const page=await context.newPage(),errors=[],queries=[],external=[];
            let fail=false,eligible=true;
            const row={id:101,brand:'TotalEnergies',lat:43.529,lon:5.447,address:'Rue de la Station',city:'Aix-en-Provence',
                fuel:'E10',price:1.799,is_sold:true,available:true,rupture_type:null,freshness:'fresh',price_alert_eligible:true,
                price_updated_at:new Date().toISOString(),opening_label:'Automate 24h/24',opening_state:'open'};
            page.on('pageerror',error=>errors.push(error.message));
            page.on('request',req=>{if(/googlesyndication|\/track(?:\?|$)/.test(req.url()))external.push(req.url());});
            await page.route('**/stations/saved?*',async route=>{
                const url=new URL(route.request().url());queries.push(Object.fromEntries(url.searchParams));
                if(fail)return route.fulfill({status:503,json:{detail:'unavailable'}});
                return route.fulfill({json:[{...row,fuel:url.searchParams.get('fuel'),price_alert_eligible:eligible,
                    ...(url.searchParams.get('fuel')==='GAZOLE'?{price:null,available:false,rupture_type:'temporaire',price_alert_eligible:false}:{})}]});
            });
            await page.route('**/stations?*',route=>route.fulfill({json:[row]}));
            await page.route('**/stations/101',route=>route.fulfill({json:{...row,location:{lat:row.lat,lon:row.lon},
                fuels:[row],history:{E10:[{date:row.price_updated_at,price:row.price}]},services:[],automate_24_24:true}}));
            await page.goto(origin,{waitUntil:'domcontentloaded'});
            await page.locator('#splashScreen').waitFor({state:'hidden'});
            await page.locator('#showFavorites').click();
            await page.getByText('Ouvrez une station et touchez l’étoile pour la retrouver ici.').waitFor();
            assert.equal(queries.length,0);
            await page.getByRole('button',{name:'Fermer les favoris',exact:true}).click();
            await page.evaluate(()=>fetchHistory(101));
            await page.getByRole('button',{name:'Ajouter aux favoris',exact:true}).click();
            assert.equal(await page.getByRole('button',{name:'Retirer des favoris',exact:true}).getAttribute('aria-pressed'),'true');
            await page.locator('#closeStation').click();
            await page.reload({waitUntil:'domcontentloaded'});
            await page.locator('#splashScreen').waitFor({state:'hidden'});
            assert.match(await page.locator('#showFavorites').textContent(),/\(1\)/);
            await page.locator('#showFavorites').click();
            await page.locator('.favorite-open').waitFor();
            assert.match(await page.locator('.favorites-list').textContent(),/1,799/);
            assert.deepEqual(queries.at(-1),{fuel:'E10',ids:'101'});
            await page.locator('.price-alert-editor summary').click();
            const threshold=page.getByLabel('M’avertir sous (€/L) · E10',{exact:true});
            await threshold.fill('1,799');
            const beforeSave=queries.length;
            await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
            assert.equal(queries.length,beforeSave); // Saving a local threshold makes no API call.
            assert.equal(await page.locator('.price-alert-hit').isVisible(),false); // Equal is not below.
            await threshold.fill('1,800');await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
            await page.getByText('Seuil atteint · 1,799 €/L',{exact:true}).waitFor();
            const box=await page.locator('.favorites-dialog').boundingBox();
            assert(box.x>=0&&box.x+box.width<=viewport.width+1&&box.height<=viewport.height);
            await page.screenshot({path:`.private/favorites-${viewport.width}.png`});
            await page.keyboard.press('Escape');
            await page.reload({waitUntil:'domcontentloaded'});
            await page.locator('#splashScreen').waitFor({state:'hidden'});
            await page.locator('#showFavorites').click();
            await page.getByText('Seuil atteint · 1,799 €/L',{exact:true}).waitFor();
            // A stale/unavailable server observation never triggers a cheap-price alert.
            await page.keyboard.press('Escape');eligible=false;
            await page.locator('#showFavorites').click();await page.locator('.favorite-open').waitFor();
            assert.equal(await page.locator('.price-alert-hit').isVisible(),false);
            await page.locator('.price-alert-editor summary').click();
            await page.getByText('Alerte enregistrée · en attente d’un prix disponible et récent.',{exact:true}).waitFor();
            await page.keyboard.press('Escape');eligible=true;
            await page.locator('#showFavorites').click();
            await page.getByText('Seuil atteint · 1,799 €/L',{exact:true}).waitFor();
            await page.locator('.favorite-open').click();
            await page.locator('[data-favorite-id="101"]').waitFor();
            assert.equal(await page.evaluate(()=>map.getZoom()),16);
            assert.equal(await page.locator('#historyBox').getAttribute('hidden'),null);
            await page.locator('#closeStation').click();
            await page.getByRole('combobox').click();
            await page.getByRole('option',{name:'Gazole',exact:true}).click();
            await page.locator('#showFavorites').click();
            await page.getByText('Rupture temporaire',{exact:true}).waitFor();
            assert.equal(queries.at(-1).fuel,'GAZOLE');
            await page.locator('.price-alert-editor summary').click();
            const diesel=page.getByLabel('M’avertir sous (€/L) · Gazole',{exact:true});
            assert.equal(await diesel.inputValue(),'');
            await diesel.fill('2,000');await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
            assert.equal(await page.locator('.price-alert-hit').isVisible(),false);
            assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('fuellytics.priceAlerts.v1'))),[
                {stationId:101,fuel:'E10',threshold:1800},{stationId:101,fuel:'GAZOLE',threshold:2000}]);
            await page.getByRole('button',{name:'Supprimer',exact:true}).click();
            assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('fuellytics.priceAlerts.v1'))),[
                {stationId:101,fuel:'E10',threshold:1800}]);
            await page.keyboard.press('Escape');
            fail=true;await page.locator('#showFavorites').click();
            await page.getByText('Prix momentanément indisponibles. Vos favoris sont conservés.').waitFor();
            assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('fuellytics.favorites.v1'))),[101]);
            fail=false;await page.getByRole('button',{name:'Réessayer',exact:true}).click();
            await page.locator('.favorite-remove').click();
            await page.getByText('Ouvrez une station et touchez l’étoile pour la retrouver ici.').waitFor();
            assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('fuellytics.favorites.v1'))),[]);
            assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('fuellytics.priceAlerts.v1'))),[]);
            assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
            report.push({width:viewport.width,persistence:true,live_status:true,open_on_map:true,retry:true,remove:true,
                price_alerts:{exact_threshold:true,persistent:true,per_fuel:true,unavailable_suppressed:true,local_save_no_request:true,remove:true},errors});
            await context.close();
        }
        fs.writeFileSync('benchmarks/favorites-ui.json',JSON.stringify(report,null,2)+'\n');
        console.log(JSON.stringify(report));
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
