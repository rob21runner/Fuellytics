/* Repeatable client benchmark; routes are mocked, no GPS or external API calls. */
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const stage=process.argv[2]||'optimized';
const file=path.resolve(stage==='baseline'?'.private/trip-routing-before-pruning.cjs':'static/js/trip-routing.js');
const R=require(file),origin={lat:43.54,lon:5.28};
const rows=[{id:1,km:.2,price:2.359},{id:2,km:3.5,price:2.25},{id:3,km:7,price:2.25},{id:4,km:8,price:2.25},{id:5,km:9,price:2.25}].map(s=>({...s,lat:origin.lat+s.km/111.195,lon:origin.lon,is_sold:true,available:true,opening_state:'open',brand:'Station '+s.id}));
const calls=[];
global.fetch=async url=>{
 const u=new URL(url),coords=u.pathname.split('/').at(-1).split(';').map(p=>p.split(',').map(Number));
 const station=rows.reduce((a,b)=>Math.abs(a.lat-coords[1][1])<Math.abs(b.lat-coords[1][1])?a:b);
 calls.push({station_id:station.id,at:performance.now()});
 const km=station.id===1?1:station.id===2?10:station.km*2.5;
 return {ok:true,json:async()=>({code:'Ok',routes:[{distance:km*1000,duration:km*90,legs:[{},{}],geometry:{type:'LineString',coordinates:coords}}]})};
};
(async()=>{
 const options={radius:20,consumption:6.5,liters:40,stationId:1,provider:'osrm'};
 const start=performance.now(),selection=R.shortlist(rows,origin,options),result=await R.compare(selection,origin,options);
 const output='benchmarks/routing-pruning.json',report=fs.existsSync(output)?JSON.parse(fs.readFileSync(output,'utf8')):{};
 report[stage]={checked_at:new Date().toISOString(),mocked_routing:true,source_sha256:crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'),elapsed_ms:Math.round(performance.now()-start),route_calls:calls.length,station_ids:calls.map(c=>c.station_id),compared_count:result.compared_count,skipped_count:result.skipped_count||0,total_winner:result.rankings.total.id};
 fs.writeFileSync(output,JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report[stage]));
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
