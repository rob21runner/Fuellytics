/* Browser flow against the isolated database created by verify_station_reports_ui.py. */
const {chromium}=require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert=require('node:assert/strict');
const origin=process.argv[2];
const credentials={username:'qa-moderator',password:'local-report-qa'};

(async()=>{
    assert(origin&&/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)&&!origin.endsWith(':8010'));
    const browser=await chromium.launch();
    try {
        const audiences=[
            {width:1440,kind:'price',decision:'Marquer vérifié',archive:'verified'},
            {width:390,kind:'location',decision:'Comparer et valider',archive:'verified'}
        ];
        for(const {width,kind,decision,archive} of audiences){
            const visitor=await browser.newContext({viewport:{width,height:844}});
            const page=await visitor.newPage();
            const errors=[];
            page.on('pageerror',error=>errors.push(error.message));
            await page.goto(origin+'/#fuel=SP95&lat=48.85&lon=2.35&station=1',{waitUntil:'domcontentloaded'});
            const reportLink=page.getByRole('button',{name:kind==='location'?'Proposer une correction de position':'Signaler une erreur',exact:true});
            await reportLink.click();
            const dialog=page.getByRole('dialog',{name:'Signaler une erreur'});
            await dialog.waitFor();
            const box=await dialog.boundingBox();
            assert(box.x>=0&&box.x+box.width<=width+1&&box.height<844);
            await dialog.getByRole('combobox',{name:'Information à vérifier'}).click();
            await dialog.getByRole('option',{name:kind==='location'?'Station mal placée':'Prix incorrect',exact:true}).click();
            if(kind==='price'){
                assert.equal(await dialog.locator('#reportFuel').inputValue(),'SP95');
                await dialog.getByLabel('Prix constaté (€/L)').fill('1,789');
            }else{
                assert.equal(await dialog.locator('#reportFuelTrigger').isVisible(),false);
                await dialog.locator('#reportLocationMap .leaflet-marker-icon').waitFor();
                const mapBox=await dialog.locator('#reportLocationMap').boundingBox();
                await dialog.locator('#reportLocationMap').click({position:{x:mapBox.width*.65,y:mapBox.height*.62}});
                await dialog.getByText(/Déplacement proposé/).waitFor();
                await dialog.getByLabel('Adresse ou emplacement correct').fill('<img src=x onerror=alert(1)> Entrée côté rue');
            }
            await page.screenshot({path:`.private/station-report-${width}.png`});
            const submitted=page.waitForResponse(response=>response.url().endsWith('/stations/1/reports'));
            await dialog.getByRole('button',{name:'Envoyer',exact:true}).click();
            const response = await submitted;
            assert.equal(response.status(),201);
            const payload = response.request().postDataJSON();
            await dialog.getByText('Signalement envoyé. Merci !').waitFor();
            await dialog.getByRole('button',{name:'Fermer le signalement'}).click();
            assert.deepEqual(errors,[]);
            await visitor.close();

            const staff=await browser.newContext({httpCredentials:credentials,viewport:{width,height:844}});
            const admin=await staff.newPage();
            admin.on('pageerror',error=>errors.push(error.message));
            await admin.goto(origin+'/admin/reports');
            const card=admin.locator('.review-entry');
            await card.waitFor();
            if(kind==='price'){
                await card.getByText('Prix signalé · 1,789 €/L',{exact:true}).waitFor();
                assert.match(await card.textContent(),/Source officielle.*1,799 €/);
            }else{
                assert.match(await card.locator('.review-details').textContent(),/<img src=x/);
                assert.equal(await card.locator('img').count(),0);
            }
            await admin.screenshot({path:`.private/station-review-${width}.png`});
            await card.getByRole('button',{name:decision,exact:true}).click();
            if(kind==='location'){
                const comparison=admin.getByRole('dialog',{name:'Comparer les positions'});
                await comparison.waitFor();
                await comparison.evaluate(dialog=>Promise.all(dialog.getAnimations().map(animation=>animation.finished)));
                const street = comparison.getByRole('link',{name:/Street View/});
                const href = new URL(await street.getAttribute('href'));
                assert.equal(href.origin,'https://www.google.com');
                assert.equal(href.pathname,'/maps/@');
                assert.equal(href.searchParams.get('api'),'1');
                assert.equal(href.searchParams.get('map_action'),'pano');
                assert.equal(href.searchParams.get('viewpoint'),[payload.proposed_latitude,payload.proposed_longitude].join(','));
                assert.equal(await street.getAttribute('target'),'_blank');
                assert.match(await street.getAttribute('rel'),/noopener/);
                assert.match(await street.getAttribute('rel'),/noreferrer/);
                const cross= comparison.getByRole('button',{name:'Fermer',exact:true});
                for(const size of [390,1440]){
                    await admin.setViewportSize({width:size,height:844});
                    await admin.emulateMedia({colorScheme:'dark'});
                    const b=await cross.boundingBox(), icon=await cross.locator('svg').boundingBox();
                    assert(Math.abs(b.x+b.width/2-icon.x-icon.width/2)<1 && Math.abs(b.y+b.height/2-icon.y-icon.height/2)<1);
                    assert(b.width>=44&&b.height>=44);
                    const linkBox=await street.boundingBox();
                    assert(linkBox.x>=0&&linkBox.x+linkBox.width<=size+1&&linkBox.height>=44);
                    await admin.screenshot({path:` .private/station-review-street-view-dark-${size}.png`.trim()});
                }
                await admin.setViewportSize({width,height:844});
                await admin.emulateMedia({colorScheme:'light'});
                await admin.screenshot({path:'.private/station-review-comparison-390.png'});
                assert.equal(await comparison.getByRole('button',{name:'Appliquer la correction'}).isEnabled(),false);
                await comparison.getByRole('checkbox').check();
                await comparison.getByRole('button',{name:'Appliquer la correction'}).click();
                await admin.getByText(/Correction de position appliquée/).waitFor();
                await comparison.waitFor({state:'hidden'});
            }
            await admin.getByText(/Aucun signalement dans cette liste/).waitFor();
            await admin.locator('[data-review-kind='+kind+']').click();
            await admin.locator('[data-review-state='+archive+']').click();
            await admin.locator('.review-entry').getByText(/qa-moderator/).waitFor();
            assert.equal(await card.getByRole('button',{name:decision,exact:true}).count(),0);
            assert.deepEqual(errors,[]);
            await staff.close();
            console.log(`Station report and moderation passed at ${width}px`);
        }
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
