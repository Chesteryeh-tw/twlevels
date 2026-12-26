/* 分點與八大行庫自動讀取（2026-12-22；12-27 加八大行庫、換資料夾、統一分點名稱）。籌碼看板、四季、明日名單共用。
   使用者連結一次資料夾（D:\BrokerDB），之後開頁就檢查有沒有新檔，只讀新的或變大的那幾天。
   連 D:\BrokerDB → 分點（券商分點資訊）＋八大行庫（八大行庫\02_整理交付\八大行庫_最新.zip）；連券商分點資訊 → 只有分點；連到單一整理包 → 提醒重選（以後的新包讀不到）。
   資料只從使用者電腦讀進這個瀏覽器的 IndexedDB（twlvBroker），不上傳。需要電腦版 Chrome 或 Edge（File System Access API）。
   只認 GPT 整理包：資料夾名 BranchClean…_起日_迄日_vN 裡的 branch_clean_日期.csv、stock_status_日期.csv、broker_class.csv；其他檔不讀。
   存的格式跟 chips.html 手動匯入完全一樣：stk[代號]={bk:{日期:[列]},st:{日期:狀態}}、kv.meta；另存 kv.bsdir（資料夾）、kv.bsfiles（檔名→大小）、kv.gov（八大行庫近 20 個交易日）。
   用法：<span id="bsync"></span>，BranchSync.start('bsync', 有新資料時的函式) */
var BranchSync=(function(){
  var KEEP=['side','rank','broker','buy_lots','sell_lots','net_lots','avg_price','history_mode','broker_class'];
  var STK=['branch_status_qc','branch_missing_reason','branch_history_mode','buy_count','sell_count','raw_volume_lots','branch_numeric_blank_fields'];
  var PACK=/^BranchClean.*_(\d{8})_(\d{8})_v(\d+)$/, GOVZIP='八大行庫_最新.zip', GOVCSV='stockdog_p4_lots_clean.csv',
    BANK=['bank_taiwan','land_bank','cooperative','mega','first_bank','hua_nan','chang_hwa','taiwan_business'];
  // 分點名稱統一：12-21 起來源從 HiStock 換成富邦，同一家寫法不同（元大→元大證券、臺銀證券→臺銀、犇→(牛牛牛)、臺灣企銀→台灣企銀）。跟本機 branch.py 的 canon() 同一套，只在讀出來時換，存的是原文
  // 元大改名（12-27，GPT 查公告＋HiStock 103 天逐日核對）：名字被別家接手，同一個名字在兩個來源是不同分點，所以要傳 hi（true＝HiStock、false＝富邦；富邦沒有均價）和日期
  function canon(b,hi,day){ b=String(b==null?'':b).trim().replace('(牛牛牛)','犇');
    if(b==='元大-南屯') return hi===true?'元大-市府':hi===false?'元大-向上':b;                      // 9853 原南屯→市府（11-30）；9824 原向上→南屯（12-21）
    if(b==='元大-四維') return '元大-亞灣';                                                              // 9831（10-19）
    if(b==='元大-屏南') return '元大-屏東中正';                                                          // 981r
    if(b==='元大-彰化民生') return '元大-彰化';                                                          // 989J
    if(b==='元大-彰化'&&hi===true&&day<'20261214') return '元大-彰興';                                   // 981G 原彰化→彰興；12-14 起的彰化是 989J
    if(b.indexOf('台灣企銀')===0) b='臺'+b.slice(1);
    return b.length>3&&b.slice(-2)==='證券'&&b.indexOf('-')<0?b.slice(0,-2):b; }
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
    var b=document.getElementById('impBtn'), m=/讀取新分點 (\d+／\d+)/.exec(html); if(b) b.textContent=m?'讀取中 '+m[1]:/讀取八大行庫/.test(html)?'讀取中…':box&&box.dataset.pick?'重選資料夾':'更新分點'; }   // 籌碼看板右上角的按鈕
  function btn(t){ return '<button type="button" class="btn" data-bs>'+t+'</button>'; }
  function chg(){ return ' <button type="button" class="btn" data-bs="pick">換資料夾</button>'; }
  function dash(d){ return d?d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6):''; }
  // 找整理包：連結的資料夾本身，或往下兩層。資料夾名稱對不上的都不進去看
  async function packs(dir,depth){
    var out=[], m=PACK.exec(dir.name); if(m) return [{h:dir,from:m[1],to:m[2],v:+m[3]}];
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
  // 八大行庫：zip 裡的張數檔（約 400 MB、依日期排好）邊解壓邊丟，只留最後 12 MB，再取最近 20 個交易日。zip 沒變就不讀
  async function sub(dir,name){ try{ return await dir.getDirectoryHandle(name); }catch(e){ if(e.name==='NotFoundError'||e.name==='TypeMismatchError') return null; throw e; } }
  async function zipList(f){
    var t=new DataView(await f.slice(Math.max(0,f.size-65557)).arrayBuffer()), p=t.byteLength-22; while(p>=0&&t.getUint32(p,true)!==0x06054b50) p--; if(p<0) throw new Error('zip 還沒寫完');
    var n=t.getUint16(p+10,true), size=t.getUint32(p+12,true), off=t.getUint32(p+16,true), c=new DataView(await f.slice(off,off+size).arrayBuffer()), q=0, o={};
    for(var i=0;i<n;i++){ var nl=c.getUint16(q+28,true); o[new TextDecoder().decode(new Uint8Array(c.buffer,q+46,nl))]={m:c.getUint16(q+10,true),s:c.getUint32(q+20,true),at:c.getUint32(q+42,true)};
      q+=46+nl+c.getUint16(q+30,true)+c.getUint16(q+32,true); }
    return o; }
  async function zipTail(f,e,keep){
    var h=new DataView(await f.slice(e.at,e.at+30).arrayBuffer()), at=e.at+30+h.getUint16(26,true)+h.getUint16(28,true), st=f.slice(at,at+e.s).stream();
    if(e.m===8) st=st.pipeThrough(new DecompressionStream('deflate-raw'));
    var rd=st.getReader(), L=[], n=0, head=null, first=[], all=0;
    for(;;){ var r=await rd.read(); if(r.done) break; var u=r.value; all+=u.length;
      if(head===null){ first.push(u); var x=await new Blob(first).text(), k=x.indexOf('\n'); if(k>=0) head=x.slice(0,k).replace(/^\uFEFF/,'').trim().split(','); }
      L.push(u); n+=u.length; while(n-L[0].length>=keep) n-=L.shift().length; }
    var tx=await new Blob(L).text(); return {head:head||[],lines:tx.split(/\r?\n/).slice(1)}; }                 // 第一行是表頭或被切斷的半行
  async function gov(dir){
    var a=await sub(dir,'八大行庫'); if(!a) return null;
    var b=await sub(a,'02_整理交付'); if(!b) return null;
    var f; try{ f=await (await b.getFileHandle(GOVZIP)).getFile(); }catch(e){ if(e.name==='NotFoundError') return null; throw e; }
    var sig=f.size+'|'+f.lastModified, old=await get('gov'); if(old&&old.sig===sig) return {g:old,fresh:false};
    say('讀取八大行庫…（約 10～30 秒），請先不要關掉這一頁');
    var Z=await zipList(f); if(!Z[GOVCSV]) throw new Error('找不到張數檔');
    var T=await zipTail(f,Z[GOVCSV],12<<20), ix={}; T.head.forEach(function(h,i){ ix[h]=i; });
    ['trade_date','stock_id','total_reported'].concat(BANK).forEach(function(k){ if(ix[k]===undefined) throw new Error('少了欄位 '+k); });
    var D={}, v=function(s){ return s===''||s==null||isNaN(+s)?null:+s; };
    T.lines.forEach(function(l){ var p=l.split(','); if(p.length!==T.head.length||l.indexOf('"')>=0) return; var d=p[ix.trade_date].replace(/-/g,''); if(!/^\d{8}$/.test(d)) return;
      (D[d]=D[d]||{})[p[ix.stock_id]]=[v(p[ix.total_reported])].concat(BANK.map(function(k){ return v(p[ix[k]]); })); });
    var ds=Object.keys(D).sort().slice(-20); if(!ds.length) throw new Error('張數檔是空的');
    var g={sig:sig,last:ds[ds.length-1],days:ds,x:{}}; ds.forEach(function(d){ g.x[d]=D[d]; });                 // x[日期][代號]＝[合計, 八家依 BANK 順序]
    await put({gov:g}); return {g:g,fresh:true}; }
  async function sync(dir){
    if(busy) return; busy=true; delete box.dataset.pick;
    try{
      var one=PACK.test(dir.name), top=one?null:await sub(dir,'券商分點資訊'), root=dir, G=null, gerr=''; if(top) dir=top;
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
      if(!one) try{ G=await gov(root); }catch(e){ gerr=String(e&&e.message||e); }                                // 八大行庫讀不到不影響分點
      if(one) box.dataset.pick='1';
      var till=dash((sum.dates||[]).slice(-1)[0]);
      say(one?'<span class="bad">只連到一包舊資料（到 '+till+'），之後的新分點讀不到。</span>請重選 D:\\BrokerDB。 '+btn('重新選資料夾')
        :'<span class="ok">已讀到資料夾裡最新的</span>：分點到 '+till+(G?'，八大行庫到 '+dash(G.g.last):'')+(todo.length?'（剛讀了 '+todo.length+' 個分點檔）':'')+(small.length?'；'+small.length+' 個檔比原本小很多、沒有取代':'')+
          (gerr?'；<span class="bad">八大行庫讀取失敗：'+gerr.replace(/[<>&]/g,'')+'</span>':G?'':'；<span class="mu">沒有八大行庫，要一起更新請換成 D:\\BrokerDB</span>')+'。'+chg());
      if(todo.length||G&&G.fresh) onNew();
    }catch(e){ say('<span class="bad">讀取失敗：'+String(e&&e.name||e)+(e&&e.name==='QuotaExceededError'?'（瀏覽器空間不足）':e&&e.name==='NotFoundError'?'（資料夾被移動或刪除）':'')+'</span> '+btn('重新選資料夾')); box.dataset.pick='1'; }
    finally{ busy=false; } }
  async function click(pick){
    if(busy) return; var had=box.dataset.pick; if(pick) box.dataset.pick='1';
    try{
      var dir=box.dataset.pick?null:await get('bsdir');
      if(!dir){ dir=await window.showDirectoryPicker({id:'twlv-branch',mode:'read'}); await put({bsdir:dir}); delete box.dataset.pick; }
      if(await dir.requestPermission({mode:'read'})==='granted') await sync(dir); else ask();
    }catch(e){ if(!had) delete box.dataset.pick;                                                                     // 按了取消：維持原本的連結
      if(e&&e.name!=='AbortError') say('<span class="bad">'+String(e.name||e)+'</span> '+btn('再試一次')); } }
  function ask(){ say(btn('讀取新分點')+' <span class="mu">瀏覽器詢問時選「每次造訪都允許」，以後就全自動。</span>'); }
  async function start(id,fn){
    box=document.getElementById(id); onNew=fn||onNew; if(!box) return;
    if(!window.showDirectoryPicker){ say('<span class="mu">自動讀取分點要用電腦版 Chrome 或 Edge。</span>'); return; }
    box.addEventListener('click',function(e){ var t=e.target.closest('[data-bs]'); if(t) click(t.dataset.bs==='pick'); });
    try{ var dir=await get('bsdir');
      if(!dir) say(btn('連結分點資料夾')+' <span class="mu">選 D:\\BrokerDB，只要選一次，之後自動讀新的分點和八大行庫。資料不會上傳。</span>');
      else if(await dir.queryPermission({mode:'read'})==='granted') await sync(dir);
      else ask();
    }catch(e){ say(btn('連結分點資料夾')); } }
  return {start:start, canon:canon, run:function(){ if(!window.showDirectoryPicker) return false; if(!busy) click(); return true; }};
})();
