const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

function worker(clientList) {
    const handlers={},notices=[],windows=[];
    vm.runInNewContext(fs.readFileSync(require.resolve('../static/js/price-notification-worker.js'),'utf8'),{
        URL,
        self:{
            location:{origin:'https://fuel.example'},
            addEventListener:(type,handler)=>{handlers[type]=handler;},
            registration:{showNotification:async(title,options)=>notices.push({title,options})},
            clients:{matchAll:async()=>clientList,openWindow:async url=>windows.push(url)}
        }
    });
    async function trigger(type, event) {
        let task;
        handlers[type]({...event,waitUntil:promise=>{task=promise;}});
        await task;
    }
    return {trigger,notices,windows};
}

test('push displays a price notification and opens favorites when clicked',async()=>{
    const {trigger,notices,windows}=worker([]);
    await trigger('push',{data:{json:()=>({body:'Prix sous le seuil',url:'/#favoris'})}});
    assert.equal(notices[0].title,'Fuellytics');
    assert.equal(notices[0].options.body,'Prix sous le seuil');
    assert.equal(notices[0].options.tag,'fuellytics-prices');
    let closed=0;
    await trigger('notificationclick',{notification:{close:()=>closed++,data:{url:'https://untrusted.example'}}});
    assert.equal(closed,1);
    assert.deepEqual(windows,['https://fuel.example/#favoris']);
});

test('notification opens favorites in an existing map tab',async()=>{
    let focused=0,message;
    const {trigger,windows}=worker([{url:'https://fuel.example/#lat=48&lon=2',
        focus:async()=>{focused++;},postMessage:value=>{message=value.type;}}]);
    await trigger('notificationclick',{notification:{close(){}}});
    assert.equal(focused,1);
    assert.equal(message,'fuellytics:open-favorites');
    assert.deepEqual(windows,[]);
});
