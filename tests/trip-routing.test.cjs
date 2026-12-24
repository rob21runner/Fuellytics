const {test}=require('node:test'),assert=require('node:assert/strict');
const file=require.resolve('../static/js/trip-routing.js');
const fresh=()=>{delete require.cache[file];return require(file);};
const fixtures=require('./fixtures/trip-cost-cases.json');
const origin={lat:48.85,lon:2.35};
const options={stationId:8,radius:30,liters:40,consumption:6.5};
const station=(id,km,price,extra={})=>({id,lat:origin.lat,lon:origin.lon+km/73,price,available:true,is_sold:true,price_stale:false,brand:`Station ${id}`,...extra});
const rows=[station(1,.1,2.2),station(2,1,2),station(3,5,1.8),station(4,10,1.6),station(5,15,1.4),station(6,6,1.7),station(7,20,1.2),station(8,3,2.5)];
test('device economics match shared Python Decimal cases including half cents',()=>{
 const R=fresh();for(const c of fixtures)assert.deepEqual(R.calculateCost(...c.inputs),c.expected);
 assert.throws(()=>R.calculateCost(NaN,6,1.8,1.9,10));
});

test('explicit OSRM provider uses five real return-trip requests, one per second, with isolated cache',async(t)=>{
 const R=fresh(),calls=[];
 t.mock.method(global,'fetch',async(url,opts)=>{
  const u=new URL(url);calls.push({u,opts,time:Date.now()});
  assert.equal(u.origin,'https://routing.openstreetmap.de');
  assert.equal(opts.credentials,'omit');assert.equal(opts.referrerPolicy,'origin');
  assert.equal(u.searchParams.get('geometries'),'geojson');
  const coords=u.pathname.split('/').at(-1).split(';').map(p=>p.split(',').map(Number));
  assert.equal(coords.length,3);assert.deepEqual(coords[0],coords[2]);
  const a=coords[0],b=coords[1],km=2.8*R.directKm({lat:a[1],lon:a[0]},{lat:b[1],lon:b[0]});
  return {ok:true,json:async()=>({code:'Ok',routes:[{distance:km*1000,duration:km*90,legs:[{},{}],geometry:{type:'LineString',coordinates:coords}}]})};
 });
 const settings={...options,provider:'osrm'},selection=R.shortlist(rows,origin,settings);
 const result=await R.compare(selection,origin,settings);
 assert.equal(result.provider,'osrm');assert.equal(result.mode,'road');assert.equal(result.compared_count,5);
 assert.equal(calls.length,5);assert.ok(result.selected.duration_minutes>0);
 for(let i=1;i<calls.length;i++)assert.ok(calls[i].time-calls[i-1].time>=1000);
 await R.compare(selection,origin,{...settings,liters:80});assert.equal(calls.length,5);
 await assert.rejects(R.compare(selection,origin,{...settings,provider:'unknown'}),/non reconnu/);
 // A different provider cannot reuse OSRM distances or receive calls silently.
 t.mock.method(global,'fetch',async(url)=>{assert.equal(new URL(url).origin,'https://data.geopf.fr');return {ok:false,status:503,json:async()=>({})};});
 const ign=await R.compare(selection,origin,{...options,provider:'ign'});
 assert.equal(ign.provider,'ign');assert.equal(ign.mode,'straight_line');
});

test('OSRM failure has no automatic cross-provider request or invented driving duration',async(t)=>{
 const R=fresh();let calls=0;
 t.mock.method(global,'fetch',async url=>{assert.equal(new URL(url).origin,'https://routing.openstreetmap.de');calls++;return {ok:false,status:503,json:async()=>({})};});
 const result=await R.compare(R.shortlist(rows,origin,options),origin,{...options,provider:'osrm'});
 assert.equal(calls,1);assert.equal(result.mode,'straight_line');assert.equal(result.failed_count,5);
 assert.ok(result.stations.every(s=>s.duration_minutes===null));assert.match(R.warningText(result),/OSRM/);
});
test('five distinct stations retain selected, nearest, cheapest; liters change economic choices',()=>{
 const R=fresh(),a=R.shortlist(rows,origin,{...options,liters:5}),b=R.shortlist(rows,origin,{...options,liters:150});
 for(const selection of [a,b]){assert.equal(selection.stations.length,5);assert.equal(new Set(selection.stations.map(s=>s.id)).size,5);for(const id of [1,7,8])assert.ok(selection.stations.some(s=>s.id===id));}
 assert.notDeepEqual(a.stations.map(s=>s.id),b.stations.map(s=>s.id));
 assert.deepEqual(a.stations.map(s=>s.id),R.shortlist([...rows].reverse(),origin,{...options,liters:5}).stations.map(s=>s.id));
});
test('ruptures, old prices, invalid coordinates and outside-radius stations are excluded',()=>{
 const R=fresh(),input=[...rows,station(9,1,1,{available:false}),station(10,1,1,{price_stale:true}),station(11,1,1,{rupture_type:'definitive'}),station(12,1,1,{lat:NaN}),station(13,40,1)];
 assert.equal(R.shortlist(input,origin,options).candidate_count,8);
 assert.throws(()=>R.shortlist(input,origin,{...options,stationId:9}));
 assert.throws(()=>R.shortlist(input,origin,{...options,consumption:0}));
 assert.equal(R.shortlist(rows.slice(0,2),origin,{...options,stationId:1}).stations.length,2);
});

test('an unpriced selected station can open a nearby comparison without entering the ranking',()=>{
 const R=fresh(),missing=station(99,1,1,{available:false,price:null,price_stale:true});
 const settings={...options,stationId:99,allowMissingSelected:true};
 const selection=R.shortlist([...rows,missing],origin,settings);
 assert.equal(selection.stations.length,5);assert.equal(selection.candidate_count,rows.length);
 assert.ok(selection.stations.every(s=>s.id!==99&&s.available&&s.price>0));
 assert.ok(selection.stations.some(s=>s.id===1));assert.ok(selection.stations.some(s=>s.id===7));
 assert.throws(()=>R.shortlist([missing],origin,settings),/Aucune station/);
 assert.throws(()=>R.shortlist([...rows,missing],origin,{...settings,allowMissingSelected:false}));
});

test('old and last-known prices are explicitly usable without changing availability or the source row',()=>{
 const R=fresh(),old=station(99,1,null,{available:false,price_stale:true,last_known_price:1.99,last_known_price_updated_at:'2025-05-01T10:00:00Z'});
 const before=JSON.stringify(old),settings={...options,stationId:99,allowStalePrices:true};
 const selection=R.shortlist([...rows,old],origin,settings);
 const selected=selection.stations.find(s=>s.id===99);
 assert.ok(selected);assert.equal(selected.price,1.99);assert.equal(selected.available,false);
 assert.equal(selected.comparison_price_is_old,true);assert.equal(selected.comparison_price_updated_at,'2025-05-01T10:00:00Z');
 assert.equal(JSON.stringify(old),before);assert.equal(R.priceForComparison(old),null);
 assert.equal(R.priceForComparison({...old,rupture_type:'temporaire'},{allowStalePrices:true}),null);
 assert.equal(R.priceForComparison({...old,is_sold:false},{allowStalePrices:true}),null);
 assert.equal(R.priceForComparison({...old,last_known_price:null},{allowStalePrices:true}),null);
 const stale=R.priceForComparison(station(100,2,1.8,{price_stale:true}),{allowStalePrices:true});
 assert.equal(stale.price,1.8);assert.equal(stale.comparison_price_is_old,true);
});
function mockFetch(R,calls,failId=null){
 return async(url,opts)=>{
  const u=new URL(url);calls.push({u,opts,time:Date.now()});
  assert.equal(u.origin,'https://data.geopf.fr');assert.equal(opts.credentials,'omit');assert.equal(opts.referrerPolicy,'no-referrer');
  if(u.pathname.endsWith('getcapabilities'))return {ok:true,json:async()=>({resources:[{id:'bdtopo-valhalla',availableOperations:[{id:'route'}]}]})};
  const point=v=>v.split(',').map(Number),a=point(u.searchParams.get('start')),b=point(u.searchParams.get('intermediates'));
  assert.equal(u.searchParams.get('end'),u.searchParams.get('start'));assert.equal(u.searchParams.get('distanceUnit'),'meter');assert.equal(u.searchParams.get('timeUnit'),'second');
  if(failId&&Math.abs(b[0]-rows.find(s=>s.id===failId).lon)<.00001)return {ok:false,status:404,json:async()=>({error:{message:' No path found '}})};
  const km=2.6*R.directKm({lat:a[1],lon:a[0]},{lat:b[1],lon:b[0]});
  return {ok:true,json:async()=>({distance:km*1000,duration:km*90,portions:[{},{}],geometry:{type:'LineString',coordinates:[a,b,a]}})};
 };
}
test('IGN requests stay on device, at most five routes, paced and reused after settings change',async(t)=>{
 const R=fresh(),calls=[];t.mock.method(global,'fetch',mockFetch(R,calls));
 const selection=R.shortlist(rows,origin,options),result=await R.compare(selection,origin,options);
 assert.equal(result.mode,'road');assert.equal(result.compared_count,5);assert.equal(calls.filter(c=>c.u.pathname.endsWith('itineraire')).length,5);
 for(let i=1;i<calls.length;i++)assert.ok(calls[i].time-calls[i-1].time>=300);
 const changed=await R.compare(selection,origin,{...options,liters:80,consumption:7});assert.equal(calls.length,6);assert.notEqual(changed.selected.pump_cost,result.selected.pump_cost);
});
test('failed selected route is excluded; valid road routes are never mixed with aerial estimates',async(t)=>{
 const R=fresh(),calls=[];t.mock.method(global,'fetch',mockFetch(R,calls,8));
 const result=await R.compare(R.shortlist(rows,origin,options),origin,options);
 assert.equal(result.mode,'road');assert.equal(result.failed_count,1);assert.equal(result.selected,null);assert.equal(result.stations.length,4);assert.ok(result.stations.every(s=>s.duration_minutes!==null));
 assert.equal(result.warning_code,'station_unreachable');assert.equal(result.failures[0].station_id,8);assert.match(R.warningText(result),/1 station/);
});
test('provider failure has explicit aerial fallback and aborted batches send no requests',async(t)=>{
 const R=fresh();let calls=0;t.mock.method(global,'fetch',async()=>{calls++;return {ok:false,status:404};});
 const selection=R.shortlist(rows,origin,options),result=await R.compare(selection,origin,options);
 assert.equal(result.mode,'straight_line');assert.equal(result.warning,'routing_unavailable');assert.equal(result.failed_count,5);assert.ok(result.stations.every(s=>s.duration_minutes===null));
 const abort=new AbortController();abort.abort();await assert.rejects(R.compare(selection,origin,options,abort.signal),{name:'AbortError'});assert.equal(calls,1);
 await assert.rejects(R.compare({stations:rows,candidate_count:8},origin,options),/cinq stations/);
});
test('incorrect units, missing return legs and far-away snaps cannot produce a valid road price',()=>{
 const R=fresh(),target=rows[0],a=[origin.lon,origin.lat],b=[target.lon,target.lat];
 const data={distance:1000,duration:120,geometry:{type:'LineString',coordinates:[a,b,a]},portions:[{},{}]};
 assert.equal(R.decodeRoute(data,origin,target).round_trip_km,1);
 assert.throws(()=>R.decodeRoute({...data,distanceUnit:'kilometer'},origin,target));
 assert.throws(()=>R.decodeRoute({...data,portions:[{}]},origin,target));
 assert.throws(()=>R.decodeRoute({...data,portions:undefined},origin,target));
 assert.throws(()=>R.decodeRoute({...data,distance:0,duration:0},origin,target));
 assert.throws(()=>R.decodeRoute({...data,geometry:{type:'LineString',coordinates:[[5,43],[5.1,43],[5,43]]}},origin,target));
});
test('a long IGN Retry-After is respected without retrying or sending the remaining routes',async(t)=>{
 const R=fresh(),calls=[];const normal=mockFetch(R,calls);
 t.mock.method(global,'fetch',async(url,opts)=>{
  if(new URL(url).pathname.endsWith('getcapabilities'))return normal(url,opts);
  calls.push({url});return {ok:false,status:429,headers:{get:()=> '60'}};
 });
 const result=await R.compare(R.shortlist(rows,origin,options),origin,options);
 assert.equal(result.mode,'straight_line');assert.equal(calls.length,2);
 await R.compare(R.shortlist(rows,origin,options),origin,options);assert.equal(calls.length,2);
});
test('an unmatched IGN endpoint stops queued calls, reports its cause, and permits explicit retry',async(t)=>{
 const R=fresh(),calls=[],normal=mockFetch(R,calls);let broken=true;
 t.mock.method(global,'fetch',async(url,opts)=>{
  if(new URL(url).pathname.endsWith('getcapabilities')||!broken)return normal(url,opts);
  calls.push({url});return {ok:false,status:404,json:async()=>({error:'Not found'})};
 });
 const selection=R.shortlist(rows,origin,options),failed=await R.compare(selection,origin,options);
 assert.equal(calls.length,2);assert.equal(failed.warning_code,'endpoint_unavailable');assert.equal(failed.failed_count,5);assert.match(R.warningText(failed),/404/);
 assert.ok(failed.failures.every(f=>f.code==='endpoint_unavailable'&&f.status===404));
 broken=false;const recovered=await R.compare(selection,origin,options);
 assert.equal(recovered.mode,'road');assert.equal(recovered.warning_code,null);assert.equal(recovered.compared_count,5);assert.equal(calls.length,8);
});
test('a provider 503 stops remaining requests without masking it as a station-specific failure',async(t)=>{
 const R=fresh(),calls=[],normal=mockFetch(R,calls);
 t.mock.method(global,'fetch',async(url,opts)=>{
  if(new URL(url).pathname.endsWith('getcapabilities'))return normal(url,opts);
  calls.push({url});return {ok:false,status:503,json:async()=>({message:'unavailable'})};
 });
 const result=await R.compare(R.shortlist(rows,origin,options),origin,options);
 assert.equal(calls.length,2);assert.equal(result.warning_code,'provider_unavailable');assert.equal(result.mode,'straight_line');
});
test('a network failure has no invented HTTP diagnosis',async(t)=>{
 const R=fresh();t.mock.method(global,'fetch',async()=>{throw new TypeError('Failed to fetch');});
 const result=await R.compare(R.shortlist(rows,origin,options),origin,options);
 assert.equal(result.warning_code,'network');assert.ok(result.failures.every(f=>f.status===null));assert.match(R.warningText(result),/Connexion/);
});
test('the batch deadline prevents starting further requests after an expired calculation',async(t)=>{
 const R=fresh(),calls=[],normal=mockFetch(R,calls),realNow=Date.now.bind(Date);let offset=0;
 t.mock.method(Date,'now',()=>realNow()+offset);
 t.mock.method(global,'fetch',async(url,opts)=>{
  const response=await normal(url,opts);
  if(new URL(url).pathname.endsWith('itineraire'))offset+=21000;
  return response;
 });
 const result=await R.compare(R.shortlist(rows,origin,options),origin,options);
 assert.equal(calls.length,2);assert.equal(result.warning_code,'timeout');assert.equal(result.compared_count,1);assert.equal(result.mode,'road');
});
test('cancelling an in-flight calculation aborts direct IGN calls without producing failure results',async(t)=>{
 const R=fresh(),abort=new AbortController(),calls=[],normal=mockFetch(R,calls);
 t.mock.method(global,'fetch',async(url,opts)=>{
  if(new URL(url).pathname.endsWith('getcapabilities'))return normal(url,opts);
  calls.push({url});
  return new Promise((resolve,reject)=>{
   opts.signal.addEventListener('abort',()=>reject(new DOMException('cancelled','AbortError')),{once:true});
   queueMicrotask(()=>abort.abort());
  });
 });
 await assert.rejects(R.compare(R.shortlist(rows,origin,options),origin,options,abort.signal),{name:'AbortError'});assert.equal(calls.length,2);
});
