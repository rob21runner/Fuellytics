const {chromium}=require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert=require('node:assert/strict');
const origin=process.argv[2];

(async()=>{
    assert(origin&&/^http:\/\/127\.0\.0\.1:\d+$/.test(origin)&&!origin.endsWith(':8010')&&process.env.QA_PUSH_KEY);
    const browser=await chromium.launch();
    try {
        for(const width of [1440,390]){
            const context=await browser.newContext({viewport:{width,height:844},permissions:['notifications']});
            await context.addInitScript(key=>{
                Object.defineProperty(Notification,'permission',{value:'granted'});
                Notification.requestPermission=async()=>'granted';
                let subscription=null;
                PushManager.prototype.getSubscription=async()=>subscription;
                PushManager.prototype.subscribe=async options=>{
                    if(!options.userVisibleOnly||options.applicationServerKey.length!==65)throw new Error('Bad VAPID options');
                    subscription={
                        toJSON:()=>({endpoint:'https://fcm.googleapis.com/fcm/send/qa-'+crypto.randomUUID(),
                            keys:{p256dh:key,auth:'MDAwMDAwMDAwMDAwMDAwMA'}}),
                        unsubscribe:async()=>{subscription=null;return true;}
                    };
                    // A real subscription always has a stable endpoint.
                    const data=subscription.toJSON();
                    subscription.toJSON=()=>data;
                    return subscription;
                };
            },process.env.QA_PUSH_KEY);
            const page=await context.newPage(), requests=[], errors=[];
            page.on('pageerror',error=>errors.push(error.message));
            page.on('request',req=>{
                if(req.url().endsWith('/price-notifications/device'))requests.push(req.method());
            });
            await page.goto(origin+'/#fuel=SP95&lat=48.85&lon=2.35&station=1',{waitUntil:'domcontentloaded'});
            await page.getByRole('button',{name:'Ajouter aux favoris',exact:true}).click();
            await page.locator('#closeStation').click();
            await page.locator('#showFavorites').click();
            await page.locator('.price-alert-editor summary').click();
            const threshold=page.getByLabel('M’avertir sous (€/L) · SP95',{exact:true});
            await threshold.fill('1,800');
            await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
            assert.deepEqual(requests,[]);
            const activated=page.waitForResponse(r=>r.url().endsWith('/price-notifications/device')&&r.ok());
            await page.getByRole('button',{name:'Activer les notifications',exact:true}).click();
            assert.deepEqual((await activated).request().postDataJSON().rules,[{stationId:1,fuel:'SP95',threshold:1800}]);
            await page.getByText('Notifications actives sur cet appareil.',{exact:true}).waitFor();
            assert.equal(await page.evaluate(async()=>(await navigator.serviceWorker.ready).active.scriptURL),
                origin+'/price-notification-worker.js');
            const changed=page.waitForResponse(r=>r.url().endsWith('/price-notifications/device')&&r.ok());
            await threshold.fill('1,750');
            await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
            const update=await changed;
            assert.equal(update.request().method(),'PUT',await page.evaluate(async()=>JSON.stringify({
                permission:Notification.permission,subscribed:!!await (await navigator.serviceWorker.ready).pushManager.getSubscription()
            })));
            assert.equal(update.request().postDataJSON().rules[0].threshold,1750);
            const deleted=page.waitForResponse(r=>r.url().endsWith('/price-notifications/device')&&r.status()===204);
            await page.getByRole('button',{name:'Désactiver les notifications',exact:true}).click();
            await deleted;
            await page.getByRole('button',{name:'Activer les notifications',exact:true}).waitFor();
            assert.deepEqual(requests,['PUT','PUT','DELETE']);
            assert.deepEqual(errors,[]);
            await context.close();
            console.log(`Push preferences and opt-in passed at ${width}px`);
        }
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
