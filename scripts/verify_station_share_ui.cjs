const {chromium} = require('../../RobCore/frontend/node_modules/playwright');
const assert = require('node:assert/strict');
const origin = process.argv[2] || 'http://127.0.0.1:8010';
const stationId = 13122001;
const path = `/station/${stationId}/e10`;

(async () => {
    const browser = await chromium.launch();
    try {
        for (const width of [1440,320]){
            const context = await browser.newContext({
                viewport:{width,height:844}, geolocation:{latitude:48.86,longitude:2.35}, permissions:['geolocation']
            });
            await context.addInitScript(native => {
                localStorage.setItem('preferredFuel','SP98');
                Object.defineProperty(navigator,'clipboard',{value:{writeText:async value => {
                    if (window.qaClipboardDenied) throw new DOMException('Denied','NotAllowedError');
                    window.qaCopied = value;
                }}});
                Object.defineProperty(navigator,'share',{value:native ? async data => {
                    if (window.qaCancelled) throw new DOMException('Cancelled','AbortError');
                    window.qaShared = data;
                } : undefined});
                Object.defineProperty(navigator,'canShare',{value:() => native});
            }, width === 320);
            const page = await context.newPage();
            const errors = [];
            page.on('pageerror',error => errors.push(error.message));
            const response = await page.request.get(origin + path,{maxRedirects:0});
            assert.equal(response.status(),307);
            await page.goto(origin + path,{waitUntil:'domcontentloaded'});
            const share = page.getByRole('button',{name:'Partager la station',exact:true});
            await share.click();
            const dialog = page.getByRole('dialog',{name:'Partager la station'});
            const field = dialog.getByLabel('Lien de la station',{exact:true});
            const newShare = origin + await page.evaluate(() => selectedDetail.seo_path) + '#e10';
            assert.equal(await field.inputValue(),newShare);
            assert.equal(await dialog.getByRole('link',{name:'Ouvrir la fiche web'}).getAttribute('href'),newShare);
            assert.equal(await page.evaluate(() => selectedDetail.id),stationId);
            assert.equal(await page.evaluate(() => fuelType),'E10');
            assert.equal(await page.evaluate(() => localStorage.getItem('preferredFuel')),'SP98');
            const coords = await page.evaluate(() => [
                map.getCenter().lat - selectedDetail.location.lat, map.getCenter().lng - selectedDetail.location.lon]);
            assert(coords.every(offset => Math.abs(offset)<.1),'GPS must not replace the station position');
            assert(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
            const copy = dialog.getByRole('button',{name:'Copier le lien',exact:true});
            await copy.click();
            await dialog.getByText('Lien copié',{exact:true}).waitFor();
            assert.equal(await page.evaluate(() => window.qaCopied),newShare);
            await page.evaluate(() => {window.qaClipboardDenied = true;});
            await copy.click();
            await dialog.getByText('Sélectionne et copie le lien.',{exact:true}).waitFor();
            assert(await field.evaluate(el => el.selectionStart === 0 && el.selectionEnd === el.value.length));
            if (width === 320) {
                const native = dialog.getByRole('button',{name:'Partager…',exact:true});
                await page.evaluate(() => {window.qaCancelled = true;});
                await native.click();
                assert(await dialog.isVisible());
                await page.evaluate(() => {window.qaCancelled = false;});
                await native.click();
                await dialog.waitFor({state:'hidden'});
                const shared = await page.evaluate(() => window.qaShared);
                assert.equal(shared.url,newShare);
                assert.match(shared.title,/E10/);
            } else {
                assert.equal(await dialog.getByRole('button',{name:'Partager…',exact:true}).count(),0);
                await page.keyboard.press('Escape');
                await dialog.waitFor({state:'hidden'});
            }
            assert(await page.locator('#historyBox').isVisible());
            if (width === 1440) {
                await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller));
                await context.setOffline(true);
                await page.goto(origin + path,{waitUntil:'domcontentloaded'});
                await page.getByRole('heading',{name:'Tu es hors connexion'}).waitFor();
                await context.setOffline(false);
                await page.getByRole('button',{name:'Réessayer'}).click();
                await page.locator('#shareStation').waitFor();
                assert.equal(await page.evaluate(() => selectedDetail.id),stationId);
            }
            assert.deepEqual(errors,[]);
            await context.close();
            console.log(`Station link, clipboard and share dialog passed at ${width}px`);
        }
    } finally {await browser.close();}
})().catch(error => {console.error(error);process.exit(1);});
