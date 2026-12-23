const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const vm=require('node:vm');
const source=readFileSync(resolve(__dirname,'../../invite.js'),'utf8');
const link='https://appgallery.huawei.com/link/invite-test-wap?taskId=test&invitationCode=test';
const future=Date.now()+86400000;
const invitation={versionCode:1012065,link,expiresAt:future};
const quota={remaining:39,total:50,expiresAt:future,updatedAt:Date.now()};
async function page(data,receive=false){
  const el={};
  const calls=[];
  const timers=[];
  const redirects=[];
  const html=readFileSync(resolve(__dirname,'../../',receive?'receive/index.html':'index.html'),'utf8');
  for(const [,tag,id] of html.matchAll(/<([^<>]*?id="([^"]+)"[^<>]*)>/g)){
    el[id]={hidden:tag.includes('hidden'),removeAttribute(key){delete this[key]}};
  }
  const location={pathname:receive?'/receive/':'/',replace:url=>redirects.push(url)};
  const document={hidden:false,getElementById:id=>el[id]};
  const ctx={document,location,history:{replaceState:(...args)=>calls.push(args)},
    setTimeout:(cb,delay)=>timers.push([delay,cb]),
    fetch:async url=>{calls.push(url);return {ok:true,json:async()=>({schema:1,bundle:'com.zhike.repose.anime',...data})}}};
  await vm.runInNewContext(source,ctx);
  return {el,redirects,timers,calls};
}
test('剩余数和总数使用同一邀请码的名额，原版目录没有名额时仍可用',async()=>{
  const {el}=await page({invitation,quota});
  assert.equal(el.remaining.textContent,'39');
  assert.equal(el.total.textContent,'共 50 个');
  assert.equal(el.places.value,39);
  assert.equal(el.places.max,50);
  assert.equal(el.quota.hidden,false);
  assert.equal(el.join.href,link);
  const old=await page({invitation});
  assert.equal(old.el.quota.hidden,true);
  assert.equal(old.el.join.href,link);
  const noTotal=await page({invitation,quota:{...quota,total:undefined}});
  assert.equal(noTotal.el.places.hidden,true);
  assert.equal(noTotal.el.remaining.textContent,'39');
});
test('满员、过期或无邀请时，禁止跳转并保留已安装入口',async()=>{
  for(const item of [null,invitation]){
    const {el,timers}=await page({invitation:item,quota:{...quota,remaining:0}},true);
    assert.equal(el.remaining.textContent,'0');
    assert.match(el.status.textContent,/已满/);
    assert.equal(el.join.href,undefined);
    assert.equal(el.join.hidden,true);
    assert.equal(el.open.hidden,false);
    assert.equal(timers.some(([t])=>t===1800),false);
  }
  for(const value of [null,{...invitation,expiresAt:Date.now()-1000}]){
    const {el}=await page({invitation:value,quota});
    assert.equal(el.quota.hidden,true);
    assert.equal(el.join.href,undefined);
  }
});
test('接收页清除片段，只跳转到校验过的华为链接，点击打开应用则取消跳转',async()=>{
  for(const cancel of [true,false]){
    const {el,calls,redirects,timers}=await page({invitation,quota},true);
    assert.deepEqual(calls,[[null,'','/receive/'],'../invitation.json']);
    if(cancel)el.open.onclick();
    timers.find(([t])=>t===1800)[1]();
    assert.deepEqual(redirects,cancel?[]:[link]);
  }
  const invalid=await page({invitation:{...invitation,link:'https://invalid.example.com'},quota},true);
  assert.equal(invalid.el.join.href,undefined);
  assert.equal(invalid.timers.length,0);
});
