const {test}=require('node:test'),assert=require('node:assert/strict');
const file=require.resolve('../static/js/trip-routing.js');
const fresh=()=>{delete require.cache[file];return require(file);};
const origin={lat:43.54,lon:5.28},options={radius:20,consumption:6.5,liters:40,stationId:1,provider:'osrm'};
const station=(id,km,price,extra={})=>({id,lat:origin.lat+km/111.195,lon:origin.lon,price,is_sold:true,available:true,opening_state:'open',brand:'Station '+id,...extra});

test('dominance uses measured return trips, with snapping margin, opening and price reliability',()=>{
 const R=fresh(),known={id:1,price:2.25,opening_state:'open'},trips=new Map([[1,{round_trip_km:10}]]);
 const candidate={id:2,price:2.25,direct_km:7,opening_state:'open'};
 assert.equal(R.dominatedBy(candidate,[known],trips)?.id,1);
 assert.equal(R.dominatedBy({...candidate,price:2.249},[known],trips),undefined);
 assert.equal(R.dominatedBy({...candidate,price:2.359,direct_km:4},[known],trips),undefined);
 assert.equal(R.dominatedBy({...candidate,direct_km:5.4},[known],trips),undefined);
 assert.equal(R.dominatedBy(candidate,[{...known,opening_state:'unknown'}],trips),undefined);
 assert.equal(R.dominatedBy(candidate,[{...known,comparison_price_is_old:true}],trips),undefined);
 assert.equal(R.dominatedBy(candidate,[known],new Map()),undefined);
});

function mockOSRM(t,calls){
 t.mock.method(global,'fetch',async url=>{
  const u=new URL(url),coords=u.pathname.split('/').at(-1).split(';').map(p=>p.split(',').map(Number));
  calls.push(coords[1]);
  const direct=Math.abs(coords[1][1]-origin.lat)*111.195;
  const distance=(direct<1?1:direct<4?10:direct*2.5)*1000;
  return {ok:true,json:async()=>({code:'Ok',routes:[{distance,duration:distance/10,legs:[{},{}],geometry:{type:'LineString',coordinates:coords}}]})};
 });
}

test('the 2.359/2.250 example routes only two stations and preserves the best cost',async t=>{
 const R=fresh(),calls=[];mockOSRM(t,calls);
 const rows=[station(1,.2,2.359),station(2,3.5,2.25),station(3,7,2.25),station(4,8,2.25),station(5,9,2.25)];
 const selection=R.shortlist(rows,origin,options),result=await R.compare(selection,origin,options);
 assert.equal(calls.length,2);assert.equal(result.skipped_count,3);
 assert.equal(result.rankings.total.id,2);assert.equal(result.selected.id,1);
 assert.equal(result.failed_count,0);assert.equal(result.compared_count,2);
});

test('a closed selected station is replaced and an open alternative is not pruned by unknown hours',async t=>{
 const R=fresh(),calls=[];mockOSRM(t,calls);
 const closed=station(1,.1,1.5,{opening_state:'closed'});
 const rows=[closed,station(2,.2,2.2,{opening_state:'unknown'}),station(3,7,2.25)];
 const selection=R.shortlist(rows,origin,options);
 assert.equal(selection.closed_stations[0].id,1);assert.ok(selection.stations.every(s=>s.id!==1));
 const result=await R.compare(selection,origin,options);
 assert.equal(calls.length,2);assert.equal(result.selected,null);assert.equal(result.closed_count,1);
 assert.ok(result.stations.some(s=>s.id===3&&s.opening_state==='open'));
 const closedOnly=await R.compare(R.shortlist([closed],origin,options),origin,options);
 assert.equal(closedOnly.stations.length,0);assert.equal(closedOnly.closed_reference.id,1);
 assert.equal(closedOnly.requested_count,0);assert.equal(calls.length,2);
});

test('straight-line Pareto dominance alone never removes a potentially shorter road route',()=>{
 const R=fresh(),a={id:1,price:2.25,opening_state:'open'};
 assert.equal(R.dominatedBy({id:2,price:2.25,direct_km:2},[a],new Map([[1,{round_trip_km:20}]])),undefined);
});

test('a measured worse selected station is retained for its cost but removed from recommendations',async t=>{
 const R=fresh(),calls=[];
 const rows=[station(1,.2,2.359),station(2,.1,2.25),station(3,.05,1.5,{opening_state:'closed'})];
 t.mock.method(global,'fetch',async url=>{
  const coords=new URL(url).pathname.split('/').at(-1).split(';').map(p=>p.split(',').map(Number));
  const id=coords[1][1]>origin.lat+.15/111.195?1:2;calls.push(id);
  const distance=id===1?10000:1000;
  return {ok:true,json:async()=>({code:'Ok',routes:[{distance,duration:distance/10,legs:[{},{}],geometry:{type:'LineString',coordinates:coords}}]})};
 });
 const result=await R.compare(R.shortlist(rows,origin,options),origin,options);
 assert.deepEqual(calls,[1,2]);assert.equal(result.compared_count,2);
 assert.deepEqual(result.stations.map(s=>s.id),[2]);assert.equal(result.hidden_dominated_count,1);
 assert.equal(result.selected.id,1);assert.equal(result.selected_dominated_by.id,2);
 assert.equal(result.closed_reference.id,3);assert.equal(result.rankings.total.id,2);
});

test('the lowest-price closed reference uses the nearest air-distance tie-break',()=>{
 const R=fresh(),rows=[station(1,3,1.5,{opening_state:'closed'}),station(2,1,1.5,{opening_state:'closed'}),station(3,4,2.2)];
 const selected=R.shortlist(rows,origin,options);
 assert.equal(selected.closed_reference.id,2);
 const availableCheaper=R.shortlist([...rows,station(4,.5,1.4)],origin,options);
 assert.equal(availableCheaper.closed_reference,null);
});
