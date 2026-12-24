// Optional local smoke test; reuse RobCore's existing Playwright installation.
const path = require('node:path');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const { chromium } = require(path.resolve(__dirname, '../../RobCore/frontend/node_modules/playwright'));

(async () => {
  const origin = process.argv[2];
  const stationId = Number(process.argv[3] || 13090017);
  const browser = await chromium.launch({ headless: true });
  const results = [];
  try {
    for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
      const context = await browser.newContext({ viewport });
      await context.addInitScript(() => localStorage.setItem('preferredFuel', 'E10'));
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.origin === origin) {
          if (url.pathname === '/track') return route.fulfill({ status: 200, json: { status: 'ok' } });
          return route.continue();
        }
        // Load only the application's existing map/chart dependencies. Do not
        // send analytics, advertising, geocoding or tile requests during QA.
        if (['unpkg.com', 'cdnjs.cloudflare.com'].includes(url.hostname)) return route.continue();
        return route.fulfill({ status: 204, body: '' });
      });
      await page.goto(origin, { waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => typeof L !== 'undefined' && typeof FuelMap !== 'undefined');
      await page.locator('#splashScreen').waitFor({ state: 'hidden' });
      await page.waitForFunction(()=>activeZoneKey?.startsWith('region:'));
      await page.screenshot({path:`.private/map-real-regions-${viewport.width}.png`});
      await page.evaluate(()=>{map.setZoom(9,{animate:false});});
      await page.waitForFunction(()=>activeZoneKey?.startsWith('departement:'));
      await page.screenshot({path:`.private/map-real-departments-${viewport.width}.png`});
      const detail = await (await page.request.get(origin + '/stations/' + stationId)).json();
      assert.ok(detail.brand && detail.brand_source?.startsWith('osm:'));
      const availableFuel = detail.fuels.find(f => f.available && f.price !== null)?.fuel;
      assert.ok(availableFuel);
      await page.evaluate(fuel => {
        const select = document.getElementById('fuelSelect');
        select.value = [...select.options].find(option => option.value.toUpperCase() === fuel).value;
        select.dispatchEvent(new Event('change'));
      }, availableFuel);
      await page.evaluate(({ lat, lon }) => { map.setView([lat, lon], 14); }, detail.location);
      await page.waitForFunction(id => stationsCache.has(id), stationId);
      await page.evaluate(id => stationsCache.get(id).getElement().dataset.qaStationId = String(id), stationId);
      await page.locator(`[data-qa-station-id="${stationId}"]`).click();
      const heading = page.locator('#stationInfo .station-header h2');
      await heading.waitFor({ state: 'visible' });
      assert.equal(await heading.textContent(), detail.brand);
      await page.waitForFunction(() => {
        const title = document.querySelector('#stationInfo .station-header h2');
        if (!title || getComputedStyle(document.getElementById('historyBox')).opacity !== '1') return false;
        const rect = title.getBoundingClientRect();
        return rect.top >= 0 && rect.bottom <= innerHeight && title.contains(
          document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2));
      });
      const credit = page.locator('#stationInfo a[href="https://www.openstreetmap.org/copyright"]');
      assert.equal(await credit.count(), 1);
      const expectedCredit = detail.location.source === 'osm' || detail.location.source?.startsWith('manual:osm:') ? 'Enseigne et position :' : 'Enseigne :';
      assert.ok((await credit.textContent()).startsWith(expectedCredit));
      const marker = await page.evaluate(id => {
        const point = stationsCache.get(id).getLatLng();
        return { lat: point.lat, lon: point.lng };
      }, stationId);
      assert.equal(marker.lat, detail.location.lat);
      assert.equal(marker.lon, detail.location.lon);
      const prefix = stationId === 13090017 ? 'enrichment' : `enrichment-${stationId}`;
      await page.screenshot({ path: `.private/${prefix}-${viewport.width}.png` });
      const chart=page.locator('.short-history .history-chart').first();
      await page.locator('.short-history > summary').click();
      await chart.scrollIntoViewIfNeeded();
      assert.equal(await chart.locator('circle').count(),detail.history[availableFuel].length);
      assert.ok(await chart.locator('.chart-axis-label').count()>=4);
      assert.ok((await chart.boundingBox()).height>100);
      await chart.screenshot({path:`.private/map-real-chart-${viewport.width}.png`});
      const style=await page.locator('#historyBox').evaluate(el=>getComputedStyle(el).backgroundColor);
      assert.ok(!style.startsWith('rgba'),'Panel must be opaque');
      assert.deepEqual(errors, []);
      results.push({ viewport, brand: detail.brand, location_source: detail.location.source,
        marker_uses_display_coordinates: true, attribution: true, page_errors: errors });
      await context.close();
    }
    const report = stationId === 13090017 ? 'enrichment-ui' : `enrichment-ui-${stationId}`;
    fs.writeFileSync(`benchmarks/${report}.json`, JSON.stringify(results, null, 2) + '\n');
    console.log(JSON.stringify(results));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
