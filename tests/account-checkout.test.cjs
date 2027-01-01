const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../static/js/account.js'),'utf8');
async function setup(paymentResponse){
    const nodes=new Map();const get=id=>{if(!nodes.has(id))nodes.set(id,{dataset:{},replaceChildren(){}});return nodes.get(id);};
    let target;
    const state={ad_free:false,checkout_ready:true,recovery_ready:true,payment_mode:'test',account:null};
    const requests=[];
    const sandbox={URL,URLSearchParams,crypto:{randomUUID:()=> 'test-id'},history:{replaceState(){}},
        location:{search:'',hash:'',assign:url=>{target=url;}},document:{getElementById:get},
        sessionStorage:{getItem:()=>null,setItem(){},removeItem(){}},navigator:{},window:{},setTimeout,
        fetch:async(url,options)=>{requests.push({url,options});return url==='/monetization/status'?Response.json(state):paymentResponse;}};
    vm.runInNewContext(source,sandbox);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(get('buyAdFree').disabled,true);
    get('acceptSalesTerms').checked=true;get('acceptSalesTerms').onchange();
    assert.equal(get('buyAdFree').disabled,false);
    await get('buyAdFree').onclick();
    return {get,requests,target};
}
const fallback='Le paiement est momentan\u00e9ment indisponible. R\u00e9essayez.';
test('HTML 502 from a proxy displays a recoverable French error',async()=>{
    const {get,target}=await setup(new Response('<!DOCTYPE html><html>Bad Gateway</html>',{status:502,headers:{'Content-Type':'text/html'}}));
    assert.equal(get('purchaseStatus').textContent,fallback);
    assert.equal(get('buyAdFree').disabled,false);assert.equal(target,undefined);
});
test('malformed JSON displays the same recovery message',async()=>{
    const {get,target}=await setup(new Response('{',{status:502,headers:{'Content-Type':'application/json'}}));
    assert.equal(get('purchaseStatus').textContent,fallback);assert.equal(target,undefined);
});
test('valid API error stays visible',async()=>{
    const {get,target}=await setup(Response.json({detail:'Session expir\u00e9e.'},{status:409}));
    assert.equal(get('purchaseStatus').textContent,'Session expir\u00e9e.');assert.equal(target,undefined);
});
test('valid Stripe checkout redirects safely and keeps idempotency',async()=>{
    const url='https://checkout.stripe.com/c/pay/cs_test_fixture';
    const {requests,target}=await setup(Response.json({url}));
    assert.equal(target,url);assert.equal(requests[1].options.headers['Idempotency-Key'],'test-id');
});

test('email recovery sends address, reveals only the verified token choices and transfers explicitly',async()=>{
    const nodes=new Map();
    function node(){return {dataset:{},children:[],append(...children){this.children.push(...children);},
        replaceChildren(){this.children=[];},querySelectorAll(){return this.children.flatMap(n=>n.children||[]).filter(n=>n.type==='button');}};}
    const get=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
    const requests=[];let restored=false;
    const token='x'.repeat(43), id='11111111-1111-4111-8111-111111111111';
    const sandbox={URL,URLSearchParams,crypto:{randomUUID:()=> 'test-id'},history:{replaceState(){}},
        location:{search:'',hash:'#magic='+token,assign(){}},document:{getElementById:get,createElement:()=>node()},
        sessionStorage:{getItem:()=>null,setItem(){},removeItem(){}},navigator:{},window:{},setTimeout,
        fetch:async(url,options)=>{
            requests.push({url,body:options.body&&JSON.parse(options.body)});
            if(url==='/monetization/status')return Response.json({ad_free:restored,checkout_ready:true,recovery_ready:true,automatic_recovery_ready:true,payment_mode:'test',account:null});
            if(url==='/account/recovery')return Response.json({message:'Vérifiez votre boîte e-mail.'});
            if(url==='/account/recovery/options')return Response.json({purchases:[{id,device:'Safari · iPhone',paid_at:'2027-01-01T10:00:00Z'},{id:'22222222-2222-4222-8222-222222222222',device:'Chrome · Windows',paid_at:'2027-01-01T10:10:00Z'}],legacy:false});
            if(url==='/account/activate'){restored=true;return Response.json({ad_free:true});}
            throw new Error('Unexpected request '+url);
        }};
    vm.runInNewContext(source,sandbox);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(get('sendEmailRecovery').disabled,false);
    get('autoRecoveryEmail').value=' alice@example.com ';
    await get('emailRecoveryForm').onsubmit({preventDefault(){}});
    assert.equal(requests[1].url,'/account/recovery');
    assert.equal(requests[1].body.email,'alice@example.com');
    assert.equal(get('emailRecoveryStatus').textContent,'Vérifiez votre boîte e-mail.');
    await get('activateMagic').onclick();
    assert.equal(requests[2].url,'/account/recovery/options');
    assert.equal(requests[2].body.token,token);
    assert.equal(get('replaceDevices').children.length,2);
    assert.equal(restored,false);
    await get('replaceDevices').children[0].children[1].onclick();
    // onclick returns the activation promise. Click only the chosen purchase.
    assert.equal(requests[3].url,'/account/activate');
    assert.equal(requests[3].body.purchase_id,id);
    assert.equal(get('magicActivation').hidden,true);
    assert.equal(get('accessBadge').textContent,'Sans Pub actif');
});
