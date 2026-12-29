/* Moderator UI acceptance against disposable local DB. */
const assert = require('node:assert/strict');
const {chromium} = require(require('node:path').resolve(__dirname, '../../RobCore/frontend/node_modules/playwright'));
const origin = process.argv[2];
(async () => {
    assert(origin && /^http:\/\/127\.0\.0\.1:\d+$/.test(origin) && !origin.endsWith(':8010'));
    const browser = await chromium.launch();
    try {
        for (const [width, height, theme] of [[1440,900,'light'], [390,844,'dark'], [320,740,'light']]) {
            const context = await browser.newContext({httpCredentials:{username:'qa-admin',password:'local-moderator-test-admin'},
                viewport:{width,height},colorScheme:theme,reducedMotion:'reduce'});
            await context.route('**/*', route => route.request().url().startsWith(origin) ? route.continue() : route.abort());
            const page = await context.newPage(), errors=[];
            page.on('pageerror', err => errors.push(err.message));
            await page.goto(origin+'/admin/moderators', {waitUntil:'domcontentloaded'});
            await page.locator('#teamList[aria-busy=false]').waitFor();
            const name = 'test.mod-'+width;
            await page.locator('#moderatorName').fill(name);
            assert.equal(await page.locator('#moderatorName').evaluate(e=>e.validity.valid),true);
            assert.deepEqual(errors,[]);
            const created = page.waitForResponse(r => r.url().endsWith('/api/admin/moderators') && r.request().method()==='POST');
            await page.locator('#teamForm button[type=submit]').click();
            assert.equal((await created).status(),201);
            await page.locator('#teamDialog[open]').waitFor();
            const password = await page.locator('#teamPassword').inputValue();
            assert(password.length>=40);
            const box = await page.locator('#teamDialog').boundingBox();
            assert(box.x>=0 && box.x+box.width<=width+1 && box.height<height);
            await page.getByRole('button',{name:'Fermer',exact:true}).click();
            assert.equal(await page.locator('#teamPassword').inputValue(),'');
            await page.locator('#teamList[aria-busy=false]').waitFor();
            const row = page.locator('.team-row').filter({hasText:name});
            await row.getByText(name,{exact:true}).waitFor();
            assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
            await page.screenshot({path:'.private/moderators-'+width+'.png',fullPage:true});
            const moderator = await browser.newContext({httpCredentials:{username:name,password}});
            await moderator.route('**/*', route => route.request().url().startsWith(origin) ? route.continue() : route.abort());
            const moderatorPage = await moderator.newPage();
            assert.equal((await moderatorPage.goto(origin+'/admin/reports')).status(),200);
            assert.equal(await moderatorPage.locator('.review-nav a[href="/admin"]').count(),0);
            assert.equal((await moderator.request.get(origin+'/api/admin/overview')).status(),401);
            await moderator.close();
            await row.getByRole('button',{name:'Renouveler le mot de passe'}).click();
            const renewed = page.waitForResponse(r => r.url().endsWith('/rotate'));
            await page.getByRole('button',{name:'Renouveler',exact:true}).click();
            assert.equal((await renewed).status(),200);
            await page.locator('#teamCredential').waitFor();
            assert.notEqual(await page.locator('#teamPassword').inputValue(),password);
            await page.getByRole('button',{name:'Fermer',exact:true}).click();
            await page.locator('#teamList[aria-busy=false]').waitFor();
            await row.getByRole('button',{name:'Révoquer',exact:true}).click();
            const revoked = page.waitForResponse(r => r.url().endsWith('/revoke'));
            await page.getByRole('button',{name:'Révoquer l’accès'}).click();
            assert.equal((await revoked).status(),200);
            await row.getByText('Révoqué',{exact:true}).waitFor();
            assert.equal(await row.getByRole('button').count(),0);
            assert.deepEqual(errors,[]);
            await context.close();
        }
        console.log('Moderator UI: desktop and phones, light/dark, complete role lifecycle.');
    } finally { await browser.close(); }
})().catch(err=>{console.error(err);process.exit(1);});
