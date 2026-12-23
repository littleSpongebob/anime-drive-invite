'use strict';
const receive=!!document.getElementById('receive');
const title=document.getElementById('status');
const detail=document.getElementById('detail');
const join=document.getElementById('join');
const openApp=document.getElementById('open');
let redirect=true;
if(receive){
  // 临时凭据只保存在内存里。先从历史记录移除，再读取无参数的公开目录。
  const token=location.hash.slice(1);
  history.replaceState(null,'',location.pathname);
  const match=/^v1\/([0-9]{13})\/([1-9][0-9]{0,7})\/([1-9][0-9]{4})\/([0-9a-f]{140})$/.exec(token);
  if(match && Number(match[2])<=33554432 && Number(match[3])>=49152 && Number(match[3])<=65535){
    const remaining=Number(match[1])+90000-Date.now();
    if(remaining>0 && remaining<=120000){
      openApp.hidden=false;
      openApp.onclick=event=>{
        event.preventDefault();
        redirect=false;
        if(Date.now()-Number(match[1])<90000) location.href='zhikeanimedrive://receive/'+token;
        else closed();
      };
      setTimeout(()=>{openApp.hidden=true;openApp.onclick=null;},remaining);
    }
  }
}
function closed(){
  join.hidden=true;
  join.removeAttribute('href');
  title.textContent='暂无可用的测试邀请';
  detail.textContent=receive?'已安装时请先打开动漫驱动，再碰一次。未安装时请等新一轮测试开放。':'新一轮测试开放后，可以在这里领取邀请。';
}
async function refresh(){
  const response=await fetch(receive?'../invitation.json':'./invitation.json',
    {cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer'});
  if(!response.ok) throw Error();
  const data=await response.json();
  if(data.schema!==1 || data.bundle!=='com.zhike.repose.anime') throw Error();
  const item=data.invitation;
  if(item===null || item.expiresAt<=Date.now() || item.versionCode<1012061)return closed();
  const v=item.versionCode;
  if(!Number.isSafeInteger(v) || v>2147483647 || !Number.isSafeInteger(item.expiresAt) ||
      typeof item.link!=='string' || !/^https:\/\/appgallery\.huawei\.com\/(?:link\/invite-test-wap|app\/test)\?taskId=[A-Za-z0-9_-]{1,128}&invitationCode=[A-Za-z0-9_-]{1,64}$/.test(item.link))throw Error();
  const version=[Math.floor(v/1000000),Math.floor(v/1000)%1000,v%1000].join('.');
  title.textContent=receive?'正在前往华为应用尝鲜…':'加入 '+version+' 测试';
  detail.textContent=receive?'加入测试并安装 '+version+' 后，请再次碰一碰接收形象。没有跳转时可点下方按钮。':
    '邀请有效期至 '+new Date(item.expiresAt).toLocaleString('zh-CN')+'。剩余名额及设备要求以华为应用市场显示为准。';
  join.href=item.link;
  join.hidden=false;
  join.onclick=e=>{redirect=false;if(Date.now()>=item.expiresAt){e.preventDefault();closed();}};
  if(receive)setTimeout(()=>{
    if(!redirect || document.hidden)return;
    if(Date.now()>=item.expiresAt)return closed();
    location.replace(item.link);
  },openApp.hidden?0:1800);
}
refresh().catch(()=>{
  title.textContent='暂时无法查询测试版本';
  detail.textContent='请检查网络后刷新。已安装动漫驱动时也可以直接打开应用，再碰一次。';
});
