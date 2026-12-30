const {chromium}=require('../../RobCore/frontend/node_modules/playwright');
const assert=require('node:assert/strict');
const origin=process.argv[2];
const path='/station-service/13122001/totalenergies-aix-en-provence-13100';
(async()=>{
  const browser=await chromium.launch();
  try{
    for(const [width,height,colorScheme] of [[1440,900,'light'],[402,874,'dark'],[320,700,'light']]){
      const context=await browser.newContext({viewport:{width,height},colorScheme,deviceScaleFactor:1});
      await context.route('**/*',route=>route.request().url().startsWith(origin)?route.continue():route.abort());
      const page=await context.newPage(),errors=[];
      const requests=[];page.on('pageerror',err=>errors.push(err.message));
      page.on('request',req=>requests.push(req.url()));
      const response=await page.goto(origin+path+'#e10');
      assert.equal(response.status(),200);
      assert.match(await page.getByRole('heading',{level:1}).textContent(),/TotalEnergies.*Aix-en-Provence/);
      assert.equal(await page.locator('link[rel=canonical]').getAttribute('href'),origin+path);
      await page.getByText('1,599 €/L',{exact:true}).waitFor();
      await page.getByText('Rupture signalée',{exact:true}).waitFor();
      assert.equal(await page.locator('h1').count(),1);
      const ld=JSON.parse(await page.locator('script[type="application/ld+json"]').textContent());
      assert.equal(ld['@graph'][0]['@type'],'GasStation');
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      assert((await page.locator('#e10').boundingBox()).width<=width);
      assert((await page.locator('#e10 a').boundingBox()).height>=44);
      assert(!requests.some(url=>url.includes('maplibre')||url.includes('leaflet')||url.includes('/stations/13122001')));
      await page.getByRole('button',{name:'Tout refuser',exact:true}).click();
      await page.locator('#audienceChoice').waitFor({state:'detached'});
      await page.screenshot({path:'.private/station-seo-'+width+'-'+colorScheme+'.png',fullPage:true});
      await page.goto(origin+'/prix-carburant/aix-en-provence/e10');
      const detail=page.locator('.station-detail-link').first();
      assert.equal(await detail.getAttribute('href'),path+'#e10');
      await detail.click();
      await page.waitForURL('**'+path+'#e10');
      assert.match(await page.getByRole('heading',{level:1}).textContent(),/TotalEnergies/);
      // Map link preserves station ID and selected fuel, without changing user preference.
      const hash=await page.locator('#e10 a').getAttribute('href');
      assert.match(hash,/^\/#fuel=E10&lat=43\.530000&lon=5\.430000&station=13122001$/);
      await page.goto(origin+'/station/13122001/e10',{waitUntil:'domcontentloaded'});
      await page.getByRole('button',{name:'Partager la station',exact:true}).click();
      const share=page.getByRole('dialog',{name:'Partager la station'});
      assert.equal(await share.getByLabel('Lien de la station').inputValue(),origin+path+'#e10');
      await share.getByRole('link',{name:'Ouvrir la fiche web'}).click();
      await page.waitForURL('**'+path+'#e10');
      await page.getByText('1,599 €/L',{exact:true}).waitFor();
      assert.equal(errors.length,0);
      await context.close();
      console.log(width,colorScheme,'station SSR, no map bundle, share context and city link passed');
    }
    const noJS=await browser.newContext({javaScriptEnabled:false,viewport:{width:402,height:874}});
    await noJS.route('**/*',r=>r.request().url().startsWith(origin)?r.continue():r.abort());
    const page=await noJS.newPage();
    await page.goto(origin+'/station-service/13122001');
    assert.match(page.url(),new RegExp(path+'$'));
    await page.getByText('1,599 €/L',{exact:true}).waitFor();
    assert.equal(await page.getByRole('heading',{level:1}).count(),1);
    await noJS.close();
    console.log('JS-disabled canonical redirect and price content passed');
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exit(1);})
