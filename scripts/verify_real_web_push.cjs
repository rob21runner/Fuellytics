/* Only an isolated loopback app and an ephemeral browser profile can be used here. */
const path = require('node:path');
const {chromium} = require(path.resolve(__dirname, '../../RobCore/frontend/node_modules/playwright'));
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const assert = require('node:assert/strict');
const origin = process.argv[2];
const directory = process.env.FUELLYTICS_QA_DIR;
const restart = process.env.FUELLYTICS_QA_RESTART_PUSH === '1';

function openTestBrowser() {
    return chromium.launchPersistentContext(path.join(directory, 'chrome-profile'), {
        channel: 'chrome', headless: true,
        args: ['--disable-background-mode'],
        ignoreDefaultArgs: ['--disable-background-networking']
    });
}

function findWorker(context) {
    return context.serviceWorkers().find(entry => entry.url() === origin + '/price-notification-worker.js');
}

async function findNotice(readNotifications, attempts = 30) {
    for (let attempt = 0; attempt < attempts; attempt++) {
        const notices = await readNotifications();
        const notice = notices.find(item => item.body.includes('1,799 €/L') && item.url === '/#favoris');
        if (notice) return notice;
        await new Promise(resolve => setTimeout(resolve, 500));
    }
    return null;
}

async function notificationsOn(worker) {
    return worker.evaluate(async () =>
        (await self.registration.getNotifications({tag:'fuellytics-prices'})).map(notification =>
            ({body:notification.body, url:notification.data.url})));
}

async function main() {
    assert(process.env.FUELLYTICS_QA_REAL_PUSH === '1' && directory);
    assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin) && !origin.endsWith(':8010'));
    let context = await openTestBrowser();
    try {
        await context.grantPermissions(['notifications'], {origin});
        const page = context.pages()[0];
        await page.goto(origin + '/#fuel=SP95&lat=48.85&lon=2.35&station=1', {waitUntil:'domcontentloaded'});
        await page.getByRole('button', {name:'Ajouter aux favoris',exact:true}).click();
        await page.locator('#closeStation').click();
        await page.locator('#showFavorites').click();
        await page.locator('.price-alert-editor summary').click();
        await page.getByLabel('M’avertir sous (€/L) · SP95', {exact:true}).fill('1,800');
        await page.getByRole('button', {name:'Enregistrer',exact:true}).click();
        await page.getByRole('button', {name:'Activer les notifications',exact:true}).click();
        try {
            await page.getByText('Notifications actives sur cet appareil.', {exact:true}).waitFor({timeout:15000});
        } catch {
            const reason = await page.locator('.favorite-notifications [role=status]').textContent();
            console.log('Native enrollment failed:', reason?.slice(0,200));
            const permission = await page.evaluate(() => Notification.permission);
            console.log('Native notification permission:', permission);
            return 2;
        }
        const worker = findWorker(context);
        assert(worker);
        const provider = await page.evaluate(async () =>
            new URL((await (await navigator.serviceWorker.ready).pushManager.getSubscription()).endpoint).hostname);
        console.log('Isolated browser subscribed through', provider);
        let blank = await context.newPage();
        await page.close();
        assert(context.pages().every(tab => !tab.url().startsWith(origin)));
        if (restart) {
            // This persistent browser belongs only to the test. close() waits for
            // its process to exit and background mode is explicitly disabled.
            await context.close();
            context = null;
            console.log('The isolated Chrome process stopped before the push was sent.');
        }
        try {
            const {stdout} = await promisify(execFile)(process.env.FUELLYTICS_QA_PYTHON,
                [path.join(__dirname, 'verify_station_reports_ui.py'), '--dispatch-test-notification'], {timeout:15000});
            console.log('Dispatch status:', stdout.trim());
        } catch (error) {
            console.log('Dispatch failed:', (error.stdout || '').trim(), 'exit', error.code);
            return 2;
        }
        let notification;
        if (restart) {
            context = await openTestBrowser();
            await context.grantPermissions(['notifications'], {origin});
            assert(context.pages().every(tab => !tab.url().startsWith(origin)));
            let resumed = findWorker(context);
            if (!resumed) {
                resumed = await context.waitForEvent('serviceworker', {
                    predicate: entry => entry.url() === origin + '/price-notification-worker.js', timeout: 20000
                }).catch(() => null);
            }
            if (resumed) notification = await findNotice(() => notificationsOn(resumed));
            assert(notification, 'Chrome restarted, but background delivery was not observed without reopening Fuellytics.');
            console.log('Chrome displayed the queued notification after restart, before any Fuellytics page reopened.');
            blank = context.pages()[0] || await context.newPage();
        } else {
            notification = await findNotice(() => notificationsOn(worker));
            assert(notification, 'The push gateway accepted the request, but the browser did not display the notification.');
            console.log('An encrypted price push was displayed by Chrome after the Fuellytics tab closed.');
        }
        await blank.goto(origin + notification.url, {waitUntil:'domcontentloaded'});
        await blank.getByRole('dialog', {name:'Mes favoris'}).waitFor();
        console.log('The received notification destination opens the favorites dialog.');
        return 0;
    } finally {
        try {
            context ||= await openTestBrowser();
            await context.grantPermissions(['notifications'], {origin});
            const cleanup = context.pages()[0] || await context.newPage();
            if (!cleanup.url().startsWith(origin)) await cleanup.goto(origin + '/about', {waitUntil:'domcontentloaded'});
            await cleanup.evaluate(async () => {
                const registration = await navigator.serviceWorker.getRegistration('/');
                const subscription = await registration?.pushManager.getSubscription();
                await subscription?.unsubscribe();
            });
        } finally { await context.close(); }
    }
}

main().then(code => {process.exitCode = code;}).catch(error => {
    console.error(error.message);
    process.exitCode = 1;
});
