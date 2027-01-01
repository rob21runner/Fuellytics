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
