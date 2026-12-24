const {test}=require('node:test');
const assert=require('node:assert/strict');
const {corridorIndex, shortlist, checkDetours}=require('../static/js/route-search.js');

test('uses actual bends and limits cheapest/nearest shortlist to five', () => {
    const cells=corridorIndex([[2,48],[2,48.5],[2.5,48.5]], 4);
    const candidates=Array.from({length:10}, (_, i) => ({
        id: i+1, lat: 48.48+i*.001, lon: 2.2, price: 1.5+i*.02
    }));
    candidates.push({id: 20, lat: 48.24, lon: 2.24, price: 1}); // On the endpoint diagonal only.
    const rows=shortlist(candidates, cells, 4);
    assert.equal(rows.length,5);
    assert.equal(new Set(rows.map(s=>s.id)).size,5);
    assert(rows.some(s=>s.id===1));
    assert(rows.some(s=>s.id===10));
    assert(!rows.some(s=>s.id===20));
    assert.throws(()=>corridorIndex([[-80,20],[80,50]],4),/trop étendu/);
});

test('checks route via each candidate and rejects an over-budget road detour', async () => {
    const base={distanceKm:100,durationMinutes:60};
    const start={lat:48,lon:2}, end={lat:49,lon:2.5};
    const stations=[{id:1,price:1.6},{id:2,price:1.7},{id:3,price:1.5},{id:4,price:1.4}];
    const distances=[0,104.1,105,106,99];
    const result=await checkDetours(base,stations,start,end,5,async points=>{
        assert.equal(points[0],start);
        assert.equal(points[2],end);
        return {distanceKm:distances[points[1].id],durationMinutes:65};
    },new AbortController().signal,()=>{});
    assert.deepEqual(result.results.map(s=>s.id),[4,1,2]);
    assert.equal(result.results[0].extraKm,0);
    assert.equal(result.results[2].extraKm,5);
    assert.equal(result.partial,false);
});

test('stops on provider quota and preserves verified results, supports cancellation', async () => {
    const controller=new AbortController();
    const base={distanceKm:100,durationMinutes:60}, candidates=[{id:1,price:1.5},{id:2,price:1.7},{id:3,price:1.8}];
    let attempts=0;
    const route=async()=>{
        if(++attempts>1)throw Object.assign(new Error('quota'),{code:'quota'});
        return {distanceKm:101,durationMinutes:61};
    };
    const result=await checkDetours(base,candidates,{}, {},5,route,controller.signal,()=>{});
    assert.equal(attempts,2);
    assert.equal(result.results.length,1);
    assert.equal(result.partial,true);
    controller.abort();
    await assert.rejects(checkDetours(base,candidates,{}, {},5,route,controller.signal,()=>{}),{name:'AbortError'});
});
