// End-to-end map checks with deterministic API states and real Leaflet geometry.
const { chromium } = require(require('node:path').resolve(__dirname,'../../RobCore/frontend/node_modules/playwright'));
const assert = require('node:assert/strict');
const fs = require('node:fs');
const origin = process.argv[2];
const now = new Date().toISOString();
const base = {fuel:'E10',price:1.799,is_sold:true,available:true,rupture_type:null,rupture_started_at:null,
  price_updated_at:now,source_seen_at:now,data_stale:false,price_stale:false,freshness:'fresh',
  comparison_class:'cheap',comparison_median:1.85,comparison_basis:'department_median'};
const records = [
  {...base,id:101,lat:43.529,lon:5.447,brand:'TotalEnergies',opening_state:'open',service:'lavage'},
  {...base,id:102,lat:43.5305,lon:5.4475,brand:'Station en rupture',price:null,available:false,rupture_type:'temporaire',rupture_started_at:now,opening_state:'closed',service:'lavage'},
  {...base,id:103,lat:43.5275,lon:5.446,brand:'Prix ancien',price:1.599,price_updated_at:'2025-05-07T12:00:00Z',price_stale:true,freshness:'stale',opening_state:'open'},
];

(async()=>{
  const browser = await chromium.launch({headless:true});
  const results=[];
  try {
    for (const viewport of [{width:1440,height:900},{width:1000,height:800},{width:390,height:844},{width:320,height:740}]) {
      const context=await browser.newContext({viewport,geolocation:{latitude:43.529,longitude:5.447}});
      await context.addInitScript(()=>localStorage.setItem('preferredFuel','E10'));
      const page=await context.newPage();
      const errors=[],stationRequests=[],zoneRequests=[],tracked=[],historyRequests=[];
      async function selectFuel(name) {
        await page.getByRole('combobox').click();
        await page.getByRole('option',{name,exact:true}).click();
      }
      async function clickStation(id) {
        const row=records.find(row=>row.id===id);
        await page.evaluate(({lat,lon})=>{map.setView([lat,lon],16,{animate:false});},row);
        await page.locator(`[data-station-id="${id}"]`).waitFor();
        await page.locator(`[data-station-id="${id}"]`).click();
      }
      let failMap=false,emptyMap=false,changeAvailability=false,delayedSync=false;
      page.on('pageerror',error=>errors.push(error.message));
      await page.route('**/*',async route=>{
        const request=route.request(),url=new URL(request.url()),pathname=url.pathname;
        const sync=delayedSync?{data_stale:true,freshness:'stale',source_seen_at:new Date(Date.now()-2*3600000).toISOString(),price_updated_at:new Date(Date.now()-2*86400000).toISOString()}:{};
        if(url.origin!==origin) {
          if(['unpkg.com','cdnjs.cloudflare.com'].includes(url.hostname)) return route.continue();
          return route.fulfill({status:204,body:''});
        }
        if(pathname==='/track') {try {tracked.push(request.postDataJSON());}catch{} return route.fulfill({json:{status:'ok'}});}
        if(pathname==='/map/zones') {
          const level=url.searchParams.get('zone_type');
          zoneRequests.push({level,fuel:url.searchParams.get('fuel')});
          return route.fulfill({json:{zone_type:level,fuel:url.searchParams.get('fuel'),stale:false,updated_at:now,reference_median:1.85,
            zones:[{name:level==='region'?"Provence-Alpes-Côte d'Azur":'Bouches-du-Rhône',avg_price:1.8,min_price:1.7,median_price:1.85,station_count:42,comparison_class:'cheap'}]}});
        }
        if(pathname.replace(/\/$/,'')==='/stations') {
          stationRequests.push(Object.fromEntries(url.searchParams));
          if(failMap) return route.fulfill({status:503,json:{detail:'unavailable'}});
          const fuel=url.searchParams.get('fuel');
          const rows=emptyMap||fuel==='E85'?[]:records.map(row=>({...row,...sync,fuel,...(row.id===101&&changeAvailability?{available:false,rupture_type:'temporaire'}:{})})).filter(row=>
            (url.searchParams.get('open_now')!=='true'||row.opening_state==='open')&&
            (!url.searchParams.get('service')||url.searchParams.get('service')===row.service)&&
            (url.searchParams.get('hide_ruptures')==='false'||row.available)&&row.lon>=Number(url.searchParams.get('x_min'))&&
            row.lon<=Number(url.searchParams.get('x_max'))&&row.lat>=Number(url.searchParams.get('y_min'))&&row.lat<=Number(url.searchParams.get('y_max')));
          return route.fulfill({headers:{'X-Results-Truncated':'false'},json:rows});
        }
        const match=pathname.match(/^\/stations\/(\d+)(\/history)?$/);
        if(match) {
          const row=records.find(row=>row.id===Number(match[1]));
          if(match[2]) {historyRequests.push(row.id);return route.fulfill({json:{station:{id:row.id},history:{E10:[{date:'2026-10-24',valeur:1.81},{date:'2026-10-25',valeur:1.799}]}}});}
          const selected={...row,...sync,...(row.id===101&&changeAvailability?{available:false,rupture_type:'temporaire'}:{})};
          return route.fulfill({json:{id:row.id,brand:row.brand,brand_source:'osm:node/1',address:'Rue de la Station',postal_code:'13100',city:'Aix-en-Provence',
            location:{lat:row.lat,lon:row.lon,official_lat:row.lat,official_lon:row.lon,source:'government'},
            fuels:[selected,{...base,...sync,fuel:'GAZOLE',price:1.899},{...base,fuel:'SP95',price:null,is_sold:false,available:false,rupture_type:'definitive'}],
            history:{E10:row.id===103?[{date:now,price:1.599}]:[{date:now,price:1.81},{date:now,price:1.799}]},services:{service:['Lavage','<img src=x onerror=alert(1)>']},
            opening_hours:{jour:[{'@nom':'Lundi','@ferme':'0',horaire:[{'@ouverture':'08:00','@fermeture':'19:00'}]}]},automate_24_24:true}});
        }
        return route.continue();
      });
      await page.goto(origin,{waitUntil:'domcontentloaded'});
      await page.locator('#splashScreen').waitFor({state:'hidden'});
      await page.waitForFunction(()=>activeZoneKey==='region:E10');
      assert.equal(stationRequests.length,0);
      await page.locator('#showFilters').click();
      await page.getByText('Zoomez sur une ville pour voir les stations filtrées.').waitFor();
      await page.getByLabel('Ouvertes maintenant',{exact:true}).check();
      await page.getByRole('button',{name:'Appliquer',exact:true}).click();
      assert.equal(stationRequests.length,0);
      await page.locator('#showFilters').click();
      await page.locator('#resetFilters').click();
      await page.getByRole('combobox').click();
      await page.screenshot({path:`.private/map-fuel-menu-${viewport.width}.png`});
      await page.keyboard.press('Home');
      await page.keyboard.press('ArrowDown');
      await page.keyboard.press('ArrowDown');
      await page.keyboard.press('Enter');
      assert.equal(await page.locator('#fuelValue').textContent(),'E10');
      assert.equal(await page.locator('#fuelTrigger').getAttribute('aria-expanded'),'false');
      await page.evaluate(()=>{
        zoneLayer.getLayers().find(layer=>FuelMap.normalize(layer.feature.properties.nom)==='provencealpescotedazur').fire('click');
      });
      await page.waitForFunction(()=>map.getZoom()===8&&activeZoneKey==='departement:E10');
      assert.equal(stationRequests.length,0);
      for(const zoom of [7,8,10]) {
        await page.evaluate(zoom=>{map.setView([46.5,2.5],zoom,{animate:false});},zoom);
        await page.waitForFunction(level=>activeZoneKey===`${level}:E10`,zoom>=8?'departement':'region');
        assert.equal(stationRequests.length,0);
      }
      // Fuel switching at low zoom requests only that fuel's aggregate data.
      await selectFuel('SP98');
      await page.waitForFunction(()=>activeZoneKey==='departement:SP98');
      assert.equal(stationRequests.length,0);
      assert.equal(zoneRequests.at(-1).fuel,'SP98');
      await selectFuel('E10');
      await page.waitForFunction(()=>activeZoneKey==='departement:E10');
      await page.screenshot({path:`.private/map-zones-${viewport.width}.png`});
      const firstStationLoad=page.waitForResponse(response=>new URL(response.url()).pathname==='/stations');
      await page.evaluate(()=>{
        zoneLayer.getLayers().find(layer=>FuelMap.normalize(layer.feature.properties.nom)==='bouchesdurhone').fire('click');
      });
      await firstStationLoad;
      assert.equal(await page.evaluate(()=>map.getZoom()),11);
      // The department's center may put Aix outside a narrow mobile viewport.
      await page.evaluate(()=>map.setView([43.529,5.447],13,{animate:false}));
      await page.locator('.station-cluster').first().waitFor();
      assert.equal(await page.locator('[data-station-id]').count(),0);
      await page.screenshot({path:`.private/map-clusters-${viewport.width}.png`});
      await page.locator('.station-cluster').first().click();
      await page.waitForFunction(()=>map.getZoom()>=14);
      await page.evaluate(()=>{map.setView([43.529,5.447],16,{animate:false});});
      await page.locator('[data-station-id="101"]').waitFor();
      assert.equal(await page.locator('[data-station-id="102"]').count(),0);
      assert.ok((await page.locator('[data-station-id="103"] .station-pin').getAttribute('class')).includes('stale'));
      const anchorError=await page.evaluate(()=>{
        const marker=stationsCache.get(101),dot=marker.getElement().querySelector('.station-location-point').getBoundingClientRect();
        const rect=document.getElementById('map').getBoundingClientRect(),point=map.latLngToContainerPoint(marker.getLatLng());
        return Math.hypot(dot.left+dot.width/2-rect.left-point.x,dot.top+dot.height/2-rect.top-point.y);
      });
      assert.ok(anchorError<=1.5,`Marker point must match map coordinates, error ${anchorError}px`);
      const fixedControls=await page.evaluate(()=>['.leaflet-control-zoom','.map-legend'].map(selector=>{
        const r=document.querySelector(selector).getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};
      }));
      await page.evaluate(()=>{globalThis.qaMarker=stationsCache.get(101);globalThis.qaMarkerElement=qaMarker.getElement();return fetchStations(true);});
      assert.ok(await page.evaluate(()=>qaMarker===stationsCache.get(101)&&qaMarkerElement===stationsCache.get(101).getElement()));
      await clickStation(101);
      await page.locator('#stationInfo .station-header h2').waitFor();
      assert.equal(await page.locator('#stationInfo .station-header h2').textContent(),'TotalEnergies');
      assert.equal(historyRequests.length,0);
      assert.equal(await page.locator('#retryMap').count(),0);
      assert.equal(await page.locator('.brandmark img').getAttribute('src'),'/static/img/fuellytics_name.svg');
      assert.equal(await page.locator('.fuel-row').count(),1);
      assert.equal(await page.getByRole('button',{name:/^E10 ·/}).count(),0,'Selected fuel is shown only in the main price block');
      assert.ok(await page.locator('[data-station-id="101"] .pin-brand img').evaluate(el=>el.getBoundingClientRect().width<=78.1&&el.getBoundingClientRect().height<=16.1),'Wordmark fits the compact brand row');
      assert.ok(await page.locator('#fuelTrigger').isVisible());
      assert.equal(await page.locator('#fuelChoices').count(),0);
      assert.ok(await page.locator('.chart-axis-label').count()>=4);
      assert.equal(await page.locator('#stationInfo .selected-price').textContent(),'1,799');
      await page.locator('.navigation-button').click();
      assert.ok((await page.getByRole('link',{name:'Google Maps',exact:true}).getAttribute('href')).startsWith('https://www.google.com/maps/dir/'));
      await page.locator('.navigation-button').click();
      assert.equal(await page.locator('#stationInfo .price-sparkline').count(),1);
      const layout=await page.evaluate(()=>({header:document.getElementById('mapHeader').getBoundingClientRect().bottom,
        message:document.querySelector('.map-message').getBoundingClientRect().top,width:document.documentElement.scrollWidth,viewport:innerWidth}));
      assert.ok(await page.locator('.map-message').isHidden(),'No routine status box below controls');
      assert.ok(layout.width<=layout.viewport,'No horizontal overflow');
      const openedControls=await page.evaluate(()=>['.leaflet-control-zoom','.map-legend'].map(selector=>{
        const r=document.querySelector(selector).getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};
      }));
      assert.deepEqual(openedControls,fixedControls,'Map controls never move when a station opens');
      if(viewport.width<=640)assert.ok(await page.locator('.map-options').isHidden(),'Station drawer replaces lower toolbar');
      assert.equal(await page.locator('#comparisonNote').count(),0);
      const search=await page.locator('#searchForm').boundingBox(),searchButton=await page.locator('#searchButton').boundingBox(),arrow=await page.locator('#searchButton svg').boundingBox();
      if(viewport.width<=640){ const header=await page.locator('#mapHeader').boundingBox(),fuel=await page.locator('#fuelPicker').boundingBox();assert.ok(fuel.x-search.x-search.width<=8&&header.x+header.width-fuel.x-fuel.width<=10,'Search and fuel fill the compact mobile row');assert.ok(await page.locator('#searchInput').evaluate(el=>parseFloat(getComputedStyle(el).fontSize)>=16),'No iOS focus zoom'); }else assert.ok(search.width<=240.1,'Compact desktop search width');
      assert.ok(search.height>=44,'Search field has a comfortable height');
      assert.ok(Math.abs(arrow.x+arrow.width/2-searchButton.x-searchButton.width/2)<1,'Arrow centered horizontally');
      assert.ok(Math.abs(arrow.y+arrow.height/2-searchButton.y-searchButton.height/2)<1,'Arrow centered vertically');
      assert.equal(await page.locator('.short-history').getAttribute('open'),null,'History initially collapsed');
      await page.screenshot({path:`.private/map-station-compact-${viewport.width}.png`});
      const drawer=await page.locator('#historyBox').boundingBox(),action=await page.locator('.navigation-button').boundingBox();
      assert.ok(action.y>=0&&action.y+action.height<=viewport.height,'Navigation remains visible');
      if(viewport.width>640) assert.ok(drawer.x>viewport.width/2,'Desktop drawer is on the right');
      await page.getByRole('button',{name:/^Gazole ·/}).click();
      await page.waitForFunction(()=>fuelType==='GAZOLE'&&document.querySelector('.selected-price')?.textContent==='1,899');
      assert.equal(await page.locator('#fuelValue').textContent(),'Gazole');
      assert.equal(await page.getByRole('button',{name:/^Gazole ·/}).count(),0,'Switching fuels removes the new selected fuel duplicate');
      await page.getByRole('button',{name:/^E10 ·/}).click();
      await page.waitForFunction(()=>fuelType==='E10'&&document.querySelector('.selected-price')?.textContent==='1,799');
      assert.equal(await page.locator('.freshness-warning').count(),0);
      assert.equal(await page.locator('.fuel-row .fuel-unavailable,.fuel-row .fuel-available').count(),0,'Available rows need no repeated availability text');
      delayedSync=true;
      await page.evaluate(()=>fetchHistory(101,true));
      assert.equal(await page.locator('.sync-note').count(),1,'One station-level observation date');
      assert.equal(await page.locator('.freshness-warning').count(),0,'Two-day price is not an old price');
      assert.equal(await page.locator('.availability.known').count(),1);
      assert.ok(!(await page.locator('#stationInfo').textContent()).includes('Disponibilité à vérifier'));
      assert.ok(!(await page.locator('#stationInfo').textContent()).includes('Information ancienne'));
      await page.screenshot({path:`.private/map-sync-note-${viewport.width}.png`});
      delayedSync=false;
      await page.evaluate(()=>fetchHistory(101,true));
      if(viewport.width<640) {
        await page.click('#panelHandle');
        assert.equal(await page.locator('#panelHandle').getAttribute('aria-expanded'),'true');
      }
      await page.locator('summary').filter({hasText:'Services et horaires'}).click();
      assert.equal(await page.locator('.service-list img').count(),0);
      assert.equal(await page.locator('.service-list i').count(),2);
      assert.equal(await page.locator('.opening-day').count(),0);
      assert.match(await page.locator('.opening-note').textContent(),/24h/);
      assert.ok((await page.locator('.service-list').textContent()).includes('<img'));
      await page.locator('.short-history > summary').click();
      await page.locator('summary').filter({hasText:'Voir l’historique détaillé'}).click();
      await page.locator('.history-values li').first().waitFor();
      assert.equal(historyRequests.length,1);
      await page.screenshot({path:`.private/map-station-${viewport.width}.png`});
      await page.keyboard.press('Escape');
      assert.ok(await page.locator('#historyBox').evaluate(el=>el.hidden));
      await page.locator('#showFilters').click();
      await page.getByLabel('Ouvertes maintenant',{exact:true}).check();
      await page.getByRole('combobox',{name:'Service sur place'}).click();
      await page.getByRole('option',{name:'Lavage',exact:true}).click();
      assert.equal(await page.locator('#stationServiceHint').isVisible(),true);
      assert.ok(await page.locator('#stationFilters').evaluate(dialog=>dialog.scrollWidth<=dialog.clientWidth+1));
      await page.screenshot({path:`.private/map-filters-${viewport.width}.png`});
      await page.getByRole('button',{name:'Appliquer',exact:true}).click();
      await page.locator('[data-station-id="101"]').waitFor();
      assert.equal(await page.locator('.price-marker').count(),1);
      assert.equal(stationRequests.at(-1).open_now,'true');
      assert.equal(stationRequests.at(-1).service,'lavage');
      await page.locator('#showFilters').click();
      await page.locator('#resetFilters').click();
      await page.locator('#showFilters').click();
      await page.uncheck('#hideRuptures');
      await page.getByRole('button',{name:'Appliquer',exact:true}).click();
      await page.locator('[data-station-id="102"]').waitFor();
      assert.ok((await page.locator('[data-station-id="102"]').textContent()).includes('Rupture'));
      await clickStation(102);
      await page.waitForFunction(()=>document.querySelector('.selected-price')?.textContent==='Rupture');
      assert.equal(await page.locator('.navigation-button').getAttribute('aria-disabled'),'true');
      assert.ok((await page.locator('.selected-fuel').textContent()).includes('Rupture temporaire'));
      await page.screenshot({path:`.private/map-rupture-${viewport.width}.png`});
      await page.click('#closeStation');
      await clickStation(103);
      await page.waitForFunction(()=>document.querySelector('.station-header h2')?.textContent==='Prix ancien');
      assert.ok((await page.locator('.selected-fuel').textContent()).includes('Prix ancien'));
      assert.match(await page.locator('.chart-caption').textContent(),/Un seul relevé/);
      assert.equal(await page.locator('.price-sparkline circle').getAttribute('cx'),'229');
      await page.click('#closeStation');
      // Selected card is refreshed when a station becomes unavailable.
      await clickStation(101);
      await page.waitForFunction(()=>document.querySelector('.station-header h2')?.textContent==='TotalEnergies');
      changeAvailability=true;
      await page.evaluate(()=>fetchStations(true));
      await page.waitForFunction(()=>document.querySelector('.selected-price')?.textContent==='Rupture');
      assert.equal(await page.locator('.navigation-button').getAttribute('aria-disabled'),'true');
      await page.click('#closeStation');
      failMap=true;
      await page.evaluate(()=>fetchStations(true));
      assert.ok((await page.locator('#mapStatus').textContent()).includes('Dernières données conservées'));
      assert.ok(await page.locator('[data-station-id="103"]').count());
      failMap=false;emptyMap=true;
      await page.evaluate(()=>fetchStations(true));
      assert.equal(await page.locator('.price-marker').count(),0);
      assert.ok((await page.locator('#mapStatus').textContent()).includes('Aucune station'));
      emptyMap=false;changeAvailability=false;
      // Deliberately let a detached old response arrive after a fuel change:
      // the request version check must reject it even if abort was too late.
      await page.evaluate(()=>{
        globalThis.qaOriginalFetch=fetch;
        globalThis.qaDelayedStarted=false;globalThis.qaDelayedFinished=false;
        globalThis.fetch=async (url,options)=>{
          const response=await qaOriginalFetch(url,options);
          if(String(url).includes('/stations?')&&new URL(url,location.href).searchParams.get('fuel')==='SP98') {
            const body=await response.text();qaDelayedStarted=true;
            await new Promise(resolve=>setTimeout(resolve,450));qaDelayedFinished=true;
            return new Response(body,{status:response.status,headers:response.headers});
          }
          return response;
        };
      });
      await selectFuel('SP98');
      await page.waitForFunction(()=>qaDelayedStarted);
      await selectFuel('E85');
      await page.waitForFunction(()=>qaDelayedFinished);
      assert.equal(await page.evaluate(()=>fuelType),'E85');
      assert.equal(await page.locator('.price-marker').count(),0);
      await page.evaluate(()=>{globalThis.fetch=qaOriginalFetch;});
      await selectFuel('E10');
      await page.locator('[data-station-id="101"]').waitFor();
      const locationZoom=await page.evaluate(()=>Math.max(13,Math.round(map.getZoom())));
      await context.grantPermissions(['geolocation']);
      await page.click('#locateMe');
      await page.waitForFunction(zoom=>map.getZoom()===zoom&&!!document.querySelector('.user-location-dot')&&Math.abs(map.getCenter().lng-5.447)<.001,locationZoom);
      await page.waitForFunction(()=>stationsCache.has(101));
      await page.evaluate(()=>Object.defineProperty(navigator,'geolocation',{configurable:true,value:{getCurrentPosition:(success,error)=>error({code:1})}}));
      await page.click('#locateMe');
      await page.waitForFunction(()=>document.getElementById('mapStatus').textContent.includes('Localisation refusée'));
      assert.ok(!/latitude|longitude/.test(JSON.stringify(tracked)),'No precise location in analytics');
      assert.ok(stationRequests.every(q=>Number(q.x_max)-Number(q.x_min)<=6&&Number(q.y_max)-Number(q.y_min)<=6));
      assert.deepEqual(errors,[]);
      results.push({viewport,regions_and_departments_only_below_11:true,marker_objects_and_icons_reused:true,
        rupture_and_stale_states:true,selected_card_updates:true,history_on_demand:true,location_allowed_and_denied:true,
        safe_source_labels:true,zone_clicks_zoom:true,viewport_clusters:true,never_distributed_fuels_hidden:true,
        service_icons:true,always_open_without_daily_hours:true,single_observation_chart:true,two_part_header:true,
        styled_dropdown:true,dropdown_keyboard:true,no_routine_status_box:true,marker_anchor_error_px:Math.round(anchorError*100)/100,
        weekend_price_not_old:true,one_sync_note:true,no_repeated_availability_warning:true,
        right_drawer_desktop:true,persistent_navigation:true,fuel_cards_switch_selection:true,
        fixed_map_controls:true,mobile_search_and_fuel_fill_row:true,centered_search_arrow:true,history_collapsed_by_default:true,
        taller_search:true,selected_fuel_without_duplicate:true,
        opening_and_service_filters:true,late_responses_discarded:true,no_horizontal_overflow:true,no_precise_analytics:true,page_errors:errors});
      await context.close();
    }
    fs.writeFileSync('benchmarks/map-ui.json',JSON.stringify(results,null,2)+'\n');
    console.log(JSON.stringify(results));
  } finally {await browser.close();}
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
