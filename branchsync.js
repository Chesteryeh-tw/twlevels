/* 分點資料夾自動讀取（2026-12-22）。籌碼看板、四季頁共用。
   使用者連結一次資料夾（例 D:\BrokerDB\券商分點資訊），之後開頁就檢查有沒有新檔，只讀新的或變大的那幾天。
   資料只從使用者電腦讀進這個瀏覽器的 IndexedDB（twlvBroker），不上傳。需要電腦版 Chrome 或 Edge（File System Access API）。
   只認 GPT 整理包：資料夾名 BranchClean…_起日_迄日_vN 裡的 branch_clean_日期.csv、stock_status_日期.csv、broker_class.csv；其他檔不讀。
   存的格式跟 chips.html 手動匯入完全一樣：stk[代號]={bk:{日期:[列]},st:{日期:狀態}}、kv.meta；另存 kv.bsdir（資料夾）、kv.bsfiles（檔名→大小）。
   用法：<span id="bsync"></span>，BranchSync.start('bsync', 有新資料時的函式) */
var BranchSync=(function(){
  var KEEP=['side','rank','broker','buy_lots','sell_lots','net_lots','avg_price','history_mode','broker_class'];
  var STK=['branch_status_qc','branch_missing_reason','branch_history_mode','buy_count','sell_count','raw_volume_lots','branch_numeric_blank_fields'];
  var box=null, onNew=function(){}, busy=false, DB=null;
  function idb(){ return new Promise(function(res,rej){ if(DB) return res(DB);
    var q=indexedDB.open('twlvBroker',2);
    q.onupgradeneeded=function(){ ['kv','stk'].forEach(function(s){ if(!q.result.objectStoreNames.contains(s)) q.result.createObjectStore(s); }); };
    q.onsuccess=function(){ DB=q.result; res(DB); }; q.onerror=function(){ rej(q.error); }; }); }
  function get(k){ return idb().then(function(d){ return new Promise(function(res,rej){ var r=d.transaction('kv').objectStore('kv').get(k); r.onsuccess=function(){ res(r.result||null); }; r.onerror=function(){ rej(r.error); }; }); }); }
  function put(o){ return idb().then(function(d){ return new Promise(function(res,rej){ var t=d.transaction('kv','readwrite'), s=t.objectStore('kv');
    Object.keys(o).forEach(function(k){ s.put(o[k],k); }); t.oncomplete=function(){ res(); }; t.onerror=t.onabort=function(){ rej(t.error); }; }); }); }
  function merge(B,T){ return idb().then(function(d){ return new Promise(function(res,rej){
    var t=d.transaction('stk','readwrite'), s=t.objectStore('stk'), codes={};
    Object.keys(B).forEach(function(c){ codes[c]=1; }); Object.keys(T).forEach(function(c){ codes[c]=1; });
    Object.keys(codes).forEach(function(c){ var g=s.get(c); g.onsuccess=function(){ var r=g.result||{}; r.bk=r.bk||{}; r.st=r.st||{};
      Object.keys(B[c]||{}).forEach(function(x){ r.bk[x]=B[c][x]; }); Object.keys(T[c]||{}).forEach(function(x){ r.st[x]=T[c][x]; }); s.put(r,c); }; });
    t.oncomplete=function(){ res(); }; t.onerror=t.onabort=function(){ rej(t.error); }; }); }); }
  function csv(text,row){                                   // 沒有引號的行直接切，快很多
    var L=text.replace(/^\uFEFF/,'').split(/\r?\n/), H=L[0].split(','), ix={}; H.forEach(function(h,i){ ix[h]=i; });
    for(var i=1;i<L.length;i++){ if(!L[i]) continue; var p;
      if(L[i].indexOf('"')<0) p=L[i].split(',');
      else { p=[]; var f='',q=false,s=L[i]; for(var j=0;j<s.length;j++){ var c=s[j]; if(q){ if(c==='"'){ if(s[j+1]==='"'){ f+='"'; j++; } else q=false; } else f+=c; } else if(c==='"') q=true; else if(c===','){ p.push(f); f=''; } else f+=c; } p.push(f); }
      row(p,ix,H); } }
  function say(html){ if(box) box.innerHTML=html;
    var b=document.getElementById('impBtn'), m=/讀取新分點 (\d+／\d+)/.exec(html); if(b) b.textContent=m?'讀取中 '+m[1]:'更新分點'; }   // 籌碼看板右上角的按鈕
  function btn(t){ return '<button type="button" class="btn" data-bs>'+t+'</button>'; }
  function dash(d){ return d?d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6):''; }
  // 找整理包：連結的資料夾本身，或往下兩層。資料夾名稱對不上的都不進去看
  async function packs(dir,depth){
    var out=[], m=/^BranchClean.*_(\d{8})_(\d{8})_v(\d+)$/.exec(dir.name); if(m) return [{h:dir,from:m[1],to:m[2],v:+m[3]}];
    if(depth>2) return out;
    for await(var e of dir.values()){ if(e.kind!=='directory') continue;
      if(/^BranchClean/.test(e.name)||depth===0) out=out.concat(await packs(e,depth+1)); }
    return out; }
  async function scan(root){
    var P=await packs(root,0), files={};
    P.sort(function(a,b){ return a.to<b.to?-1:a.to>b.to?1:a.v-b.v||(a.from<b.from?1:-1); });   // 後面的蓋前面的：迄日新、版次新、範圍大
    for(var i=0;i<P.length;i++){
      for await(var e of P[i].h.values()){
        if(e.kind==='file'&&/^(branch_clean_\d{8}|broker_class)\.csv$/.test(e.name)) files[e.name]=e;
        else if(e.kind==='file'&&/^stock_status_\d{8}\.csv$/.test(e.name)) files[e.name]=e;
        else if(e.kind==='directory'&&e.name==='stock_status') for await(var s of e.values()) if(/^stock_status_\d{8}\.csv$/.test(s.name)) files[s.name]=s; } }
    return {n:P.length,files:files}; }
  async function sync(dir){
    if(busy) return; busy=true;
    try{
      say('檢查分點資料夾…');
      var S=await scan(dir), names=Object.keys(S.files), done=(await get('bsfiles'))||{}, todo=[], small=[];
      if(!names.length){ say('<span class="bad">這個資料夾裡找不到 BranchClean 整理包。</span> '+btn('重新選資料夾')); box.dataset.pick='1'; return; }
      for(var i=0;i<names.length;i++){ var f=await S.files[names[i]].getFile(), o=done[names[i]];
        if(o===f.size) continue;
        if(o&&f.size<o*0.8){ small.push(names[i]); continue; }                       // 比較不完整的版本不蓋掉完整的
        todo.push([names[i],S.files[names[i]],f.size]); }
      var key=function(n){ return (/(\d{8})/.exec(n)||[,'99999999'])[1]; };
      todo.sort(function(a,b){ return key(a[0])<key(b[0])?1:-1; });                    // 新的日子先讀
      var meta=(await get('meta'))||{cls:{},mpRows:0,sum:null}, sum=meta.sum||{codes:0,dates:[],rows:0,codeList:[]};
      sum.dayRows=sum.dayRows||{}; meta.sum=sum; meta.cls=meta.cls||{};
      var CS={}, DS={}, B={}, T={}, pend=0, fin=[];
      (sum.codeList||[]).forEach(function(c){ CS[c]=1; }); (sum.dates||[]).forEach(function(d){ DS[d]=1; });
      async function flush(){ if(!fin.length) return; await merge(B,T); B={}; T={}; pend=0;
        fin.forEach(function(x){ done[x[0]]=x[1]; }); fin=[];
        sum.codeList=Object.keys(CS); sum.codes=sum.codeList.length; sum.dates=Object.keys(DS).sort();
        sum.rows=Object.keys(sum.dayRows).reduce(function(a,d){ return a+sum.dayRows[d]; },0);
        await put({meta:meta,bsfiles:done}); }
      for(var k=0;k<todo.length;k++){
        var nm=todo[k][0], day=key(nm);
        say('讀取新分點 '+(k+1)+'／'+todo.length+'（'+dash(day==='99999999'?'':day)+'），請先不要關掉這一頁');
        var tx=await (await todo[k][1].getFile()).text();
        if(nm.indexOf('branch_clean_')===0){ var cnt=0;
          csv(tx,function(p,ix){ var c=p[ix.stock_code], d=(p[ix.trade_date]||'').replace(/-/g,''); if(!c||d.length!==8) return;
            var b=B[c]=B[c]||{}; (b[d]=b[d]||[]).push(KEEP.map(function(x){ return p[ix[x]]; })); CS[c]=1; DS[d]=1; cnt++; });
          if(cnt) sum.dayRows[day]=cnt; pend+=cnt; }
        else if(nm.indexOf('stock_status_')===0){
          csv(tx,function(p,ix){ var c=p[ix.stock_code], d=(p[ix.trade_date]||'').replace(/-/g,''); if(!c||d.length!==8) return;
            var o={}; STK.forEach(function(x){ var v=p[ix[x]]; if(v!==undefined&&v!=='') o[x]=v; }); (T[c]=T[c]||{})[d]=o; pend++; }); }
        else csv(tx,function(p,ix,H){ var o={}; H.forEach(function(h,i){ o[h]=p[i]==null?'':p[i]; }); meta.cls[o.broker]=o; });
        fin.push([nm,todo[k][2]]); if(pend>=1200000) await flush();
        await new Promise(function(r){ setTimeout(r,0); }); }
      await flush();
      say('<span class="ok">分點已是最新</span>，到 '+dash((sum.dates||[]).slice(-1)[0])+(todo.length?'（剛讀了 '+todo.length+' 個檔）':'')+(small.length?'；'+small.length+' 個檔比原本小很多、沒有取代':''));
      if(todo.length) onNew();
    }catch(e){ say('<span class="bad">讀取失敗：'+String(e&&e.name||e)+(e&&e.name==='QuotaExceededError'?'（瀏覽器空間不足）':e&&e.name==='NotFoundError'?'（資料夾被移動或刪除）':'')+'</span> '+btn('重新選資料夾')); box.dataset.pick='1'; }
    finally{ busy=false; } }
  async function click(){
    try{
      var dir=box.dataset.pick?null:await get('bsdir');
      if(!dir){ dir=await window.showDirectoryPicker({id:'twlv-branch',mode:'read'}); await put({bsdir:dir}); delete box.dataset.pick; }
      if(await dir.requestPermission({mode:'read'})==='granted') await sync(dir); else ask();
    }catch(e){ if(e&&e.name!=='AbortError') say('<span class="bad">'+String(e.name||e)+'</span> '+btn('再試一次')); } }
  function ask(){ say(btn('讀取新分點')+' <span class="mu">瀏覽器詢問時選「每次造訪都允許」，以後就全自動。</span>'); }
  async function start(id,fn){
    box=document.getElementById(id); onNew=fn||onNew; if(!box) return;
    if(!window.showDirectoryPicker){ say('<span class="mu">自動讀取分點要用電腦版 Chrome 或 Edge。</span>'); return; }
    box.addEventListener('click',function(e){ if(e.target.closest('[data-bs]')) click(); });
    try{ var dir=await get('bsdir');
      if(!dir) say(btn('連結分點資料夾')+' <span class="mu">只要選一次，之後自動讀新檔。資料不會上傳。</span>');
      else if(await dir.queryPermission({mode:'read'})==='granted') await sync(dir);
      else ask();
    }catch(e){ say(btn('連結分點資料夾')); } }
  return {start:start, run:function(){ if(!window.showDirectoryPicker) return false; if(!busy) click(); return true; }};
})();
