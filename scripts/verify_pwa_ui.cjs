const {chromium} = require('../../RobCore/frontend/node_modules/playwright');
const assert = require('node:assert/strict');
const origin = process.argv[2] || 'http://127.0.0.1:8010';

async function desktop(browser) {
    const context = await browser.newContext({viewport:{width:1440,height:900}});
    try {
        const page = await context.newPage();
        await page.goto(origin + '/#favoris', {waitUntil:'domcontentloaded'});
        await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller));
        const cdp = await context.newCDPSession(page);
        const {installabilityErrors} = await cdp.send('Page.getInstallabilityErrors');
        assert.deepEqual(installabilityErrors, []);
        const manifest = await page.evaluate(async () => (await fetch(document.querySelector('[rel=manifest]').href)).json());
        assert.equal(manifest.id, '/?source=pwa');
        assert.equal(manifest.display, 'standalone');
        assert(manifest.shortcuts.some(shortcut => shortcut.url === '/#favoris'));
        const cached = await page.evaluate(async () => (await (await caches.open('fuellytics-offline-v1')).keys())
            .map(request => new URL(request.url).pathname));
        assert.deepEqual(cached, ['/static/pwa-offline.html']);
        await page.getByRole('dialog',{name:'Mes favoris'}).waitFor();
        await page.getByRole('button',{name:'Fermer les favoris'}).click();

        assert.equal(await page.evaluate(() => {
            const event = new Event('beforeinstallprompt', {cancelable:true});
            window.qaPromptCalls = 0;
            event.prompt = async () => {
                window.qaPromptCalls++;
                return {outcome:'accepted'};
            };
            window.dispatchEvent(event);
            return event.defaultPrevented;
        }), true);
        await page.locator('#installFuellytics').click();
        assert.equal(await page.evaluate(() => window.qaPromptCalls), 1);
        await page.locator('#installFuellytics').waitFor({state:'hidden'});

        await context.setOffline(true);
        await page.reload({waitUntil:'domcontentloaded'});
        await page.getByRole('heading',{name:'Tu es hors connexion'}).waitFor();
        assert.equal(await page.locator('#map').count(), 0);
        await context.setOffline(false);
        await page.getByRole('button',{name:'Réessayer'}).click();
        await page.getByRole('dialog',{name:'Mes favoris'}).waitFor();
        console.log('Chrome installability, one-shot prompt, favorite shortcut and offline recovery passed.');
    } finally {await context.close();}
}

async function iphoneInstructions(browser) {
    const context = await browser.newContext({
        viewport:{width:320,height:740}, isMobile:true, hasTouch:true,
        userAgent:'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 Version/26.0 Mobile/15E148 Safari/604.1'
    });
    try {
        await context.addInitScript(() => window.addEventListener('beforeinstallprompt', event => {
            if (event.isTrusted) event.stopImmediatePropagation();
        }));
        const page = await context.newPage();
        await page.goto(origin, {waitUntil:'domcontentloaded'});
        await page.locator('#installFuellytics').click();
        const dialog = page.getByRole('dialog',{name:'Installer Fuellytics'});
        await dialog.getByText(/Partager.*Sur l’écran d’accueil/).waitFor();
        assert(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
        await page.screenshot({path:'.private/pwa-install-320.png'});
        await dialog.getByRole('button',{name:'Fermer l’installation'}).click();
        assert(await page.locator('#installFuellytics').isVisible());
        console.log('Manual iPhone install instructions passed at 320px.');
    } finally {await context.close();}
}

async function installedApp(browser) {
    const context = await browser.newContext();
    try {
        await context.addInitScript(() => Object.defineProperty(navigator,'standalone',{value:true}));
        const page = await context.newPage();
        await page.goto(origin, {waitUntil:'domcontentloaded'});
        await page.waitForFunction(() => window.FuelPWA && document.getElementById('installFuellytics').hidden);
        console.log('Install link is hidden in an installed app window.');
    } finally {await context.close();}
}

(async () => {
    const browser = await chromium.launch();
    try {
        await desktop(browser);
        await iphoneInstructions(browser);
        await installedApp(browser);
    } finally {await browser.close();}
})().catch(error => {console.error(error);process.exit(1);});
