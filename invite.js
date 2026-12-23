'use strict';
const receive=!!document.getElementById('receive');
const title=document.getElementById('status');
const detail=document.getElementById('detail');
const join=document.getElementById('join');
const openApp=document.getElementById('open');
const quota=document.getElementById('quota');
const meter=document.getElementById('places');
let redirect=true;
if(receive){
  history.replaceState(null,'',location.pathname);
  openApp.href='zhikeanimedrive://receive/ready';
  openApp.hidden=false;
  openApp.onclick=()=>{redirect=false;};
}

function dateText(ms){
  return new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'numeric',
    day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(ms);
}

function showQuota(q){
  if(!quota)return;
  const known=Number.isSafeInteger(q.total)&&q.total>0&&q.total>=q.remaining;
  document.getElementById('remaining').textContent=String(q.remaining);
  document.getElementById('total').textContent=known?'共 '+q.total+' 个':'';
  meter.hidden=!known;
  if(known){
    meter.max=q.total;
    meter.value=q.remaining;
  }
  document.getElementById('updated').textContent='更新于 '+dateText(q.updatedAt)+'（北京时间）';
  quota.hidden=false;
}

function closed(full=false){
  join.hidden=true;
  join.removeAttribute('href');
  if(quota&&!full)quota.hidden=true;
  title.textContent=full?'本轮测试名额已满':'暂无可用的测试邀请';
  detail.textContent=receive?'已安装时请先打开动漫驱动，再碰一次。未安装时请等新名额开放。':
    full?'有新名额时，可再次扫码查看。已加入的用户可在华为应用市场查看测试版本。':'新一轮测试开放后，可以在这里领取邀请。';
}

function watchExpiry(until){
  const expire=()=>{
    const delay=until-Date.now();
    if(delay<=0)closed();
    else setTimeout(expire,Math.min(delay,2147483647));
  };
  expire();
}

async function refresh(){
  const response=await fetch(receive?'../invitation.json':'./invitation.json',
    {cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer'});
  if(!response.ok)throw Error();
  const data=await response.json();
  if(data.schema!==1||data.bundle!=='com.zhike.repose.anime')throw Error();
  const item=data.invitation;
  const q=data.quota;
  const hasQuota=q&&Number.isSafeInteger(q.remaining)&&q.remaining>=0&&q.remaining<=2147483647&&
    Number.isSafeInteger(q.expiresAt)&&q.expiresAt<=8640000000000000&&q.expiresAt>Date.now()&&
    Number.isSafeInteger(q.updatedAt)&&q.updatedAt>0&&q.updatedAt<q.expiresAt;
  if(hasQuota&&q.remaining===0){
    showQuota(q);
    closed(true);
    return watchExpiry(q.expiresAt);
  }
  if(item===null||item.expiresAt<=Date.now()||item.versionCode<1012064)return closed();
  const v=item.versionCode;
  if(!Number.isSafeInteger(v)||v>2147483647||!Number.isSafeInteger(item.expiresAt)||item.expiresAt>8640000000000000||
      typeof item.link!=='string'||!/^https:\/\/appgallery\.huawei\.com\/(?:link\/invite-test-wap|app\/test)\?taskId=[A-Za-z0-9_-]{1,128}&invitationCode=[A-Za-z0-9_-]{1,64}$/.test(item.link))throw Error();
  const version=[Math.floor(v/1000000),Math.floor(v/1000)%1000,v%1000].join('.');
  title.textContent=receive?'正在前往华为应用尝鲜…':'加入 '+version+' 测试';
  if(hasQuota&&q.expiresAt===item.expiresAt)showQuota(q);
  detail.textContent=receive?'加入测试并安装 '+version+' 后，请再次碰一碰接收形象。没有跳转时可点下方按钮。':
    '邀请有效期至 '+dateText(item.expiresAt)+'（北京时间）。实际名额以华为应用市场为准。';
  join.href=item.link;
  join.hidden=false;
  join.onclick=e=>{redirect=false;if(Date.now()>=item.expiresAt){e.preventDefault();closed();}};
  watchExpiry(item.expiresAt);
  if(receive)setTimeout(()=>{
    if(!redirect||document.hidden)return;
    if(Date.now()>=item.expiresAt)return closed();
    location.replace(item.link);
  },1800);
}
refresh().catch(()=>{
  title.textContent='暂时无法查询测试版本';
  detail.textContent='请检查网络后刷新。已安装动漫驱动时也可以直接打开应用，再碰一次。';
});
