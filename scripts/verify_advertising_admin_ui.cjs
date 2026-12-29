const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const origin=process.argv[2];
(async()=>{
    const browser=await chromium.launch();
    try{
        for(const [width,height,theme] of [[1440,1000,'light'],[402,874,'dark'],[320,700,'light']]){
            const context=await browser.newContext({viewport:{width,height},colorScheme:theme,
                reducedMotion:'reduce',httpCredentials:{username:'ad-qa',password:'local-ad-qa-password'}});
            const page=await context.newPage(),errors=[];
            page.on('pageerror',e=>errors.push(e.message));
            await context.route('**/*',route=>{
                const u=route.request().url();
                return u.startsWith(origin)||u.startsWith('blob:')||u.startsWith('data:')?route.continue():route.abort();
            });
            await page.goto(origin+'/admin/advertising',{waitUntil:'domcontentloaded'});
            await page.locator('#adContent').waitFor();
            assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
            await page.locator('#adTitle').fill('Station partenaire');
            await page.locator('#adText').fill('Découvrez les offres de notre partenaire.');
            await page.locator('#adUrl').fill('https://sponsor.example/offre');
            await page.locator('#adEnabled').check();
            assert.equal(await page.locator('#previewTitle').textContent(),'Station partenaire');
            const fixture=await page.evaluate(()=>{
                const canvas=document.createElement('canvas');canvas.width=220;canvas.height=120;
                const c=canvas.getContext('2d');c.fillStyle='#135f69';c.fillRect(0,0,220,120);c.fillStyle='#fff';c.font='bold 26px sans-serif';c.fillText('SPONSOR',38,70);
                return canvas.toDataURL('image/png').split(',')[1];
            });
            await page.locator('#adFile').setInputFiles({name:'fixture.png',mimeType:'image/png',buffer:Buffer.from(fixture,'base64')});
            await page.waitForFunction(()=>document.getElementById('adStatus').textContent.includes('préparé'));
            await page.locator('#previewImage').waitFor();
            const saved=page.waitForResponse(r=>r.url()===origin+'/api/admin/advertising'&&r.request().method()==='PUT');
            await page.getByRole('button',{name:'Enregistrer la campagne'}).click();
            const result=await saved;
            assert.equal(result.status(),200,await result.text());
            await page.waitForFunction(()=>document.getElementById('adPublished').textContent==='Diffusée');
            const banner=await (await page.request.get(origin+'/ads/banner')).json();
            assert.equal(banner.title,'Station partenaire');
            assert.ok(banner.image.startsWith('/ads/creative/'));
            assert.equal((await page.request.get(origin+banner.image)).status(),200);
            await page.reload({waitUntil:'domcontentloaded'});
            await page.locator('#adContent').waitFor();
            assert.equal(await page.locator('#adTitle').inputValue(),'Station partenaire');
            assert.equal(await page.locator('#adEnabled').isChecked(),true);
            await page.locator('#previewImage').waitFor();
            assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
            await page.screenshot({path:'.private/admin-advertising-'+width+'-'+theme+'.png',fullPage:true});
            await page.locator('#adEnabled').uncheck();
            await page.getByRole('button',{name:'Enregistrer la campagne'}).click();
            await page.waitForFunction(()=>document.getElementById('adPublished').textContent==='Non diffusée');
            assert.equal((await page.request.get(origin+'/ads/banner')).status(),204);
            assert.equal((await page.request.get(origin+banner.image)).status(),404);
            assert.deepEqual(errors,[]);
            await context.close();
            console.log('Advertising admin passed '+width+'px '+theme);
        }
    }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
