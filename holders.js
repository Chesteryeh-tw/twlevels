/* 大戶、散戶的張數門檻（首頁查詢卡與籌碼看板共用，2026-12-27）
 * 集保每週公布 15 個持股分級，所以門檻只能選分級的邊界；選擇記在這個瀏覽器，每檔分開記，沒選過的用 1,000 張／100 張。 */
var Holders=(function(){
  var UP=[1,5,10,15,20,30,40,50,100,200,400,600,800,1000];      // 分級 1～14 的上限（張）；分級 15＝1,000 張以上
  var BIG=[50,100,200,400,600,800,1000], SM=[1,5,10,20,50,100], KEY='twlvHolders';
  function all(){ try{ return JSON.parse(localStorage.getItem(KEY)||'{}')||{}; }catch(e){ return {}; } }
  var mem=all();
  function get(c){ var v=mem[c]||[], b=BIG.indexOf(v[0])>=0?v[0]:1000, s=SM.indexOf(v[1])>=0?v[1]:100; return [b,Math.min(s,b)]; }
  function set(c,side,n){ mem=Object.assign(all(),{}); var v=get(c); v[side==='big'?0:1]=+n; if(v[1]>v[0]) v[1]=v[0];
    if(v[0]===1000&&v[1]===100) delete mem[c]; else mem[c]=v; try{ localStorage.setItem(KEY,JSON.stringify(mem)); }catch(e){} }
  function sum(lv,a,b){ var t=0, ok=false; for(var i=a;i<b;i++) if(lv[i]!=null){ t+=lv[i]; ok=true; } return ok?Math.round(t*100)/100:null; }
  // r＝{big,small,lv}（big、small 是官方算法的 1,000 張以上、100 張以下）；沒有分級資料時只能用這兩個
  function big(r,n){ return n===1000?r.big:r.lv?sum(r.lv,UP.indexOf(n)+1,15):null; }
  function small(r,n){ return n===100?r.small:r.lv?sum(r.lv,0,UP.indexOf(n)+1):null; }
  function lv(p,k){ var a=p.slice(k,k+15).map(function(x){ return x===''||x==null?null:+x; }); return a.length===15&&a.some(function(x){ return x!=null; })?a:null; }
  function money(n,px){ if(!(px>0)) return ''; var w=n*px/10; return w>=10000?'約 '+(w/10000).toFixed(w>=100000?0:1)+' 億':'約 '+Math.round(w).toLocaleString('en-US')+' 萬'; }   // 1 張＝1,000 股
  function sel(c,side){ var v=get(c), B=side==='big', L=B?BIG:SM.filter(function(n){ return n<=v[0]; });
    return '<select class="hsel" data-hc="'+c+'" data-hs="'+side+'" aria-label="'+(B?'大戶':'散戶')+'的張數門檻" title="只改這一檔，會記住">'+L.slice().reverse().map(function(n){
      return '<option value="'+n+'"'+(n===v[B?0:1]?' selected':'')+'>'+n.toLocaleString('en-US')+' 張'+(B?'以上':'以下')+'</option>'; }).join('')+'</select>'; }
  function on(cb){ document.addEventListener('change',function(e){ var t=e.target; if(t&&t.classList&&t.classList.contains('hsel')){ set(t.dataset.hc,t.dataset.hs,t.value); cb(t.dataset.hc); } }); }
  return {get:get,set:set,big:big,small:small,lv:lv,money:money,sel:sel,on:on};
})();
