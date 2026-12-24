const {test}=require('node:test');
const assert=require('node:assert/strict');
const A=require('../static/js/price-alerts.js');
function disk(){let data='[]';return {getItem:()=>data,setItem:(key,value)=>{assert.equal(key,A.KEY);data=value;}};}
test('French and decimal thresholds are exact thousandths, never truncated',()=>{
    for(const [text,expected] of [['1,8',1800],['1.799',1799],[' 2 ',2000],['0,001',1],['9.999',9999]])
        assert.equal(A.parseThreshold(text),expected);
    for(const text of ['',null,'0','1.7999','-1','1e0','1,2.3','10','NaN','Infinity'])
        assert.equal(A.parseThreshold(text),null);
    assert.equal(A.format(1799),'1,799');
});
test('strictly below, only server eligible current fuel prices',()=>{
    const row={price:1.799,price_alert_eligible:true};
    assert.equal(A.reached(row,1800),true);
    assert.equal(A.reached(row,1799),false);assert.equal(A.reached(row,1798),false);
    for(const price of [null,undefined,NaN,Infinity,-1,0,'1.2'])assert.equal(A.reached({...row,price},1800),false);
    assert.equal(A.reached({...row,price_alert_eligible:false},1800),false);
    assert.equal(A.reached({price:1.2},1800),false);
    assert.equal(A.reached(row,null),false);
});
test('thresholds persist separately for each station and fuel, and removal prunes all fuels',()=>{
    const storage=disk(),a=A.createStore(storage),b=A.createStore(storage);
    a.set(1,'E10',1800);b.set(1,'GAZOLE',1900);a.set(2,'E10',1700);
    assert.equal(b.get(1,'E10'),1800);assert.equal(a.get(1,'GAZOLE'),1900);
    a.set(1,'E10',1850);assert.equal(a.list().length,3);
    b.remove(1,'E10');assert.equal(a.get(1,'E10'),null);assert.equal(a.get(1,'GAZOLE'),1900);
    a.prune([2]);assert.deepEqual(a.list(),[{stationId:2,fuel:'E10',threshold:1700}]);
});
test('malformed preferences and invalid fuel or threshold cannot become alerts',()=>{
    assert.deepEqual(A.normalize([{stationId:1,fuel:'E10',threshold:1800},{stationId:1,fuel:'E10',threshold:1900},
        {stationId:-1,fuel:'E10',threshold:1800},{stationId:2,fuel:'diesel',threshold:1800},
        {stationId:2,fuel:'E10',threshold:'1800'}]),[{stationId:1,fuel:'E10',threshold:1900}]);
    const store=A.createStore(disk());
    for(const args of [[0,'E10',1800],[1,'gazole',1800],[1,'E10',0],[1,'E10',1.8],[1,'E10',10000]])
        assert.throws(()=>store.set(...args));
    assert.deepEqual(store.list(),[]);
    assert.deepEqual(A.createStore({getItem:()=>'{broken'}).list(),[]);
});
test('blocked storage produces an explicit failure and never a successful setting',()=>{
    const store=A.createStore({getItem:()=>null,setItem:()=>{throw Error();}});
    assert.throws(()=>store.set(1,'E10',1800),/Impossible/);assert.equal(store.get(1,'E10'),null);
});
