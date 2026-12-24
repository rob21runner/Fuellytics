const {test}=require('node:test');
const assert=require('node:assert/strict');
const {normalize,createStore,KEY}=require('../static/js/favorites.js');
function storage(initial='[]') {
    let value=initial;
    return {getItem:()=>value,setItem:(key,next)=>{assert.equal(key,KEY);value=next;}};
}
test('only bounded, distinct positive safe IDs are retained',()=>{
    assert.deepEqual(normalize([1,1,'2',-3,0,null,1.5,2**53,2]),[1,2]);
    assert.deepEqual(normalize({id:1}),[]);
    assert.equal(normalize(Array.from({length:60},(_,i)=>i+1)).length,50);
});
test('reload persists IDs without storing prices or locations',()=>{
    const disk=storage();let events=0;const store=createStore(disk,()=>events++);
    assert.equal(store.toggle(42),true);
    assert.deepEqual(JSON.parse(disk.getItem()),[42]);
    assert.equal(createStore(disk).has(42),true);
    assert.equal(store.toggle(42),false);assert.equal(events,2);
    const ids=store.list();ids.push(9);assert.deepEqual(store.list(),[]);
});
test('malformed or blocked storage cannot crash loading or claim a successful save',()=>{
    assert.deepEqual(createStore(storage('{broken')).list(),[]);
    const store=createStore({getItem:()=>{throw Error();},setItem:()=>{throw Error();}});
    assert.throws(()=>store.toggle(1),/Enregistrement impossible/);assert.equal(store.has(1),false);
});
test('full list permits removal but rejects a new save',()=>{
    const store=createStore(storage(JSON.stringify(Array.from({length:50},(_,i)=>i+1))));
    assert.throws(()=>store.toggle(51),/50 favoris/);assert.equal(store.has(51),false);
    assert.equal(store.toggle(1),false);assert.equal(store.toggle(51),true);
});
test('mutations preserve another tab changes and reject invalid IDs',()=>{
    const disk=storage(),a=createStore(disk),b=createStore(disk);
    a.toggle(1);b.toggle(2);assert.deepEqual(a.reload(),[1,2]);
    for(const id of ['3',0,-1,NaN,2**53])assert.throws(()=>a.toggle(id),/invalide/);
});
