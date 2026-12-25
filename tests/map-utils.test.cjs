const { test } = require('node:test');
const assert = require('node:assert/strict');
const u = require('../static/js/map-utils.js');
test('zoom architecture never requests stations below 11', () => {
  for (const z of [6,7]) assert.equal(u.level(z),'region');
  for (const z of [8,9,10]) assert.equal(u.level(z),'departement');
  assert.equal(u.level(11),'stations');
});
test('availability and freshness take precedence over price color', () => {
  assert.equal(u.markerState({available:false,rupture_type:'temporaire',comparison_class:'cheap'}),'rupture');
  assert.equal(u.markerState({available:true,freshness:'stale',comparison_class:'cheap'}),'cheap');
  assert.match(u.markerHTML({available:true,freshness:'stale',comparison_class:'cheap',price:1.8}),/cheap is-stale/);
  assert.equal(u.status({is_sold:false,rupture_type:'definitive'}),'Non distribué');
  assert.equal(u.status({is_sold:true,available:false,rupture_type:'temporaire'}),'Rupture temporaire');
  assert.equal(u.status({is_sold:true,available:true,data_stale:true}),'Disponible au dernier relevé');
});
test('markers escape source names and do not turn missing prices into zero', () => {
  const html=u.markerHTML({brand:'<img src=x onerror=alert(1)>',price:null,available:false});
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('unknown'));
  assert.ok(!html.includes('Rupture'));
  assert.equal(u.markerState({available:false,price:null}),'unknown');
  assert.equal(u.price(null),'—');
  assert.equal(u.price(1.799),'1,799');
});
test('refresh timestamps alone do not recreate identical marker icons', () => {
  const s={brand:'A',price:1.799,available:true,freshness:'fresh'};
  assert.equal(u.signature({...s,source_seen_at:'a'}),u.signature({...s,source_seen_at:'b'}));
  assert.notEqual(u.signature(s),u.signature({...s,available:false}));
});
test('sparkline handles one observation, flat prices, and absent data', () => {
  for (const values of [[{price:1.8}], [{price:1.8},{price:1.8}], [{price:null}]]) {
    assert.ok(!/NaN|Infinity/.test(u.sparkline(values)));
  }
  assert.equal(u.sparkline([]),'');
  assert.equal(u.normalize('Île-de-France'),'iledefrance');
  assert.ok(u.date('2025-05-07').includes('2025'));
  assert.ok(!u.date('2025-05-07').includes(':'));
});
test('zone labels stay inside polygons and outside their holes', () => {
  const outer=[[0,0],[4,0],[4,4],[0,4],[0,0]],hole=[[1,1],[2,1],[2,2],[1,2],[1,1]];
  assert.ok(u.inside([3,3],{type:'Polygon',coordinates:[outer,hole]}));
  assert.ok(!u.inside([1.5,1.5],{type:'Polygon',coordinates:[outer,hole]}));
  assert.ok(!u.inside([5,5],{type:'MultiPolygon',coordinates:[[outer]]}));
});
test('viewport clusters keep distant stations separate and account for every station',()=>{
  const points=[{id:1,x:0,y:0},{id:2,x:20,y:30},{id:3,x:250,y:10},{id:4,x:-15,y:5}];
  const groups=u.clusters(points);
  assert.deepEqual(groups.map(g=>g.length),[3,1]);
  assert.deepEqual(groups.flat().map(p=>p.id).sort(),[1,2,3,4]);
  assert.deepEqual(u.clusters([]),[]);
});
test('never-distributed fuels are hidden, existing ruptures and historical fuels stay visible',()=>{
  const detail={fuels:[{fuel:'E10',is_sold:true},{fuel:'SP95',is_sold:false},{fuel:'GAZOLE',is_sold:false}],history:{GAZOLE:[{price:1.8}]}};
  assert.deepEqual(u.offeredFuels(detail).map(f=>f.fuel),['E10','GAZOLE']);
});
test('service icons and local brand logos have safe fixed asset paths',()=>{
  assert.equal(u.serviceIcon('Station de gonflage'),'wind');
  assert.equal(u.serviceIcon('Lavage automatique'),'car');
  assert.equal(u.brandLogo('Carrefour Market'),'/static/img/brands/carrefour.svg');
  for (const [name,slug] of [['E. Leclerc','leclerc'],['Station Service Intermarché','intermarche'],['Total Energies','totalenergies'],['Total Access','total'],['Esso Express','esso'],['Avia','avia'],['Eni','eni']]) {
    assert.equal(u.brandLogo(name),`/static/img/brands/${slug}.svg`);
    assert.ok(require('node:fs').existsSync(require('node:path').join(__dirname,'../static/img/brands',slug+'.svg')));
  }
  assert.equal(u.brandLogo('<img src=x>'),null);
  assert.match(u.sparkline([{price:1.8}]),/^140\.0,/);
});
test('city map links validate fuel, coordinates and station ID', () => {
    const {sharedPriceView}=require('../static/js/map-utils.js');
    assert.deepEqual(sharedPriceView('#fuel=gazole&lat=43.53&lon=5.44&station=13122001'),
        {fuel:'GAZOLE',center:[43.53,5.44],station:13122001});
    assert.deepEqual(sharedPriceView('#fuel=constructor&lat=0&lon=0&station=9007199254740992'),
        {fuel:null,center:[0,0],station:null});
    for (const fragment of ['#lat=35&station=1','#lat= &lon=1','#lat=86&lon=1','#lat=NaN&lon=1']) {
        assert.deepEqual(sharedPriceView(fragment),{fuel:null,center:null,station:null});
    }
});

test('unknown brand marker is price-only with compact anchor; known labels remain',()=>{
  for (const brand of [null,undefined,'','Station-service','STATION SERVICE','  Enseigne inconnue ']) {
    const station={brand,available:true,price:1.910};
    assert.ok(!u.markerHTML(station).includes('pin-brand'));
    assert.match(u.markerHTML(station),/1,910/);
    assert.deepEqual(u.markerGeometry(station),{size:[76,44],anchor:[38,44],compact:true});
  }
  const station={brand:'TotalEnergies',available:true,price:1.910};
  assert.match(u.markerHTML(station),/pin-brand/);
  assert.match(u.markerHTML(station),/totalenergies.svg/);
  assert.deepEqual(u.markerGeometry(station),{size:[94,54],anchor:[47,54],compact:false});
});


test('wordmarks can be read without duplicate brand text; distinct variants remain named',()=>{
  const exact=u.markerHTML({brand:'TotalEnergies',available:true,price:1.789});
  assert.match(exact,/pin-wordmark/);assert.match(exact,/alt="TotalEnergies"/);assert.doesNotMatch(exact,/brand-label/);
  const variant=u.markerHTML({brand:'Total Access',available:true,price:1.789});
  assert.match(variant,/brand-label">Total Access</);assert.doesNotMatch(variant,/total\.svg/);
  const symbol=u.markerHTML({brand:'Shell',available:true,price:1.789});assert.match(symbol,/shell\.svg/);assert.match(symbol,/brand-label">Shell</);
  assert.match(u.markerHTML({available:false,rupture_type:'temporaire'}),/Rupture/);
  assert.match(u.markerHTML({available:false}),/Prix n\.c\./);
  assert.match(u.markerHTML({available:true,freshness:'stale',price:1.9}),/pin-status/);
});
test('cluster capsule preserves minimum and all availability categories without false zero',()=>{
  const presentation=u.clusterPresentation([{available:true,price:1.7,comparison_class:'cheap'},{available:true,price:1.8,freshness:'stale'},{available:false,rupture_type:'temporaire'},{available:false}]);
  assert.deepEqual(presentation.size,[92,60]);assert.deepEqual(presentation.anchor,[46,60]);assert.match(presentation.label,/4 stations dès 1,700/);assert.match(presentation.label,/anciens/);
  for(const name of ['cheap','normal','rupture','unknown'])assert.match(presentation.html,new RegExp('class="'+name+'"'));
  assert.doesNotMatch(presentation.html,/flex:0/);
  assert.match(u.clusterPresentation([{available:false}]).html,/Prix n\.c\./);
});
