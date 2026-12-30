/* 分點與八大行庫自動讀取（2026-12-22；12-27 加八大行庫、換資料夾、統一分點名稱）。籌碼看板、四季、明日名單、三線點位、資料匯入共用。
   使用者連結一次資料夾（D:\BrokerDB），之後開頁就檢查有沒有新檔，只讀新的或變大的那幾天。
   連 D:\BrokerDB → 分點（券商分點資訊）＋八大行庫（八大行庫\02_整理交付\八大行庫_最新.zip）；連券商分點資訊 → 只有分點；連到單一整理包 → 提醒重選（以後的新包讀不到）。
   資料只從使用者電腦讀進這個瀏覽器的 IndexedDB（twlvBroker），不上傳。需要電腦版 Chrome 或 Edge（File System Access API）。
   只認 GPT 整理包：資料夾名 BranchClean…_起日_迄日_vN 裡的 branch_clean_日期.csv、stock_status_日期.csv、broker_class.csv；其他檔不讀。
   存的格式跟 chips.html 手動匯入完全一樣：stk[代號]={bk:{日期:[列]},st:{日期:狀態}}、kv.meta；另存 kv.bsdir（資料夾）、kv.bsfiles（檔名→大小）、kv.gov（八大行庫近 20 個交易日）。
   12-27：匯入的入口只有 import.html（勾選項目、選資料夾、手動選檔、清除）。其他頁 <span id="bsync"></span>＋BranchSync.start('bsync', 有新資料時的函式)，只顯示一行狀態。
   kv.bsopt＝{br,gov,auto} 是勾選的項目。 */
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
  function idb(){ return new Promise(function(res,rej){ if(DB) return res(DB);
    var q=indexedDB.open('twlvBroker',2);
    q.onupgradeneeded=function(){ ['kv','stk'].forEach(function(s){ if(!q.result.objectStoreNames.contains(s)) q.result.createObjectStore(s); }); };
    q.onsuccess=function(){ DB=q.result; res(DB); }; q.onerror=function(){ rej(q.error); }; }); }
  function get(k,st){ st=st||'kv'; return idb().then(function(d){ return new Promise(function(res,rej){ var r=d.transaction(st).objectStore(st).get(k); r.onsuccess=function(){ res(r.result||null); }; r.onerror=function(){ rej(r.error); }; }); }); }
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
  // 找整理包：連結的資料夾本身，或往下兩層。資料夾名稱對不上的都不進去看
  async function packs(dir,depth){
    var out=[], m=PACK.exec(dir.name); if(m) return [{h:dir,from:m[1],to:m[2],v:+m[3]}];
    if(depth>2) return out;
    for await(var e of dir.values()){ if(e.kind!=='directory') continue;
      if(/^BranchClean/.test(e.name)||depth===0) out=out.concat(await packs(e,depth+1)); }
    return out; }
  async function scan(root){
    var P=await packs(root,0), files={}, size={};
    P.sort(function(a,b){ return a.to<b.to?-1:a.to>b.to?1:a.v-b.v||(a.from<b.from?1:-1); });   // 後面的蓋前面的：迄日新、版次新、範圍大
    for(var i=0;i<P.length;i++){ var F={};
      for await(var e of P[i].h.values()){
        if(e.kind==='file'&&/^(branch_clean_\d{8}|broker_class|stock_status_\d{8})\.csv$/.test(e.name)) F[e.name]=e;
        else if(e.kind==='directory'&&e.name==='stock_status') for await(var s of e.values()) if(/^stock_status_\d{8}\.csv$/.test(s.name)) F[s.name]=s; }
      // 同一天有好幾包：後面的優先，但分點檔比原本小兩成以上（不完整）就整天不換。例：12-08 舊包只有一半，單日補的包才完整（12-27）
      var N=Object.keys(F), skip={};
      for(var k=0;k<N.length;k++) if(/^branch_clean/.test(N[k])){ var n=(await F[N[k]].getFile()).size; if(size[N[k]]!==undefined&&n<size[N[k]]*0.8) skip[N[k].slice(-12)]=1; else size[N[k]]=n; }
      N.forEach(function(x){ if(!skip[x.slice(-12)]) files[x]=F[x]; }); }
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
  async function gov(dir,say){
    var a=await sub(dir,'八大行庫'); if(!a) return null;
    var b=await sub(a,'02_整理交付'); if(!b) return null;
    var f; try{ f=await (await b.getFileHandle(GOVZIP)).getFile(); }catch(e){ if(e.name==='NotFoundError') return null; throw e; }
    var sig=f.size+'|'+f.lastModified, old=await get('gov'); if(old&&old.sig===sig) return {g:old,fresh:false};
    say('讀取中，約 10～30 秒');
    var Z=await zipList(f); if(!Z[GOVCSV]) throw new Error('找不到張數檔');
    var T=await zipTail(f,Z[GOVCSV],12<<20), ix={}; T.head.forEach(function(h,i){ ix[h]=i; });
    ['trade_date','stock_id','total_reported'].concat(BANK).forEach(function(k){ if(ix[k]===undefined) throw new Error('少了欄位 '+k); });
    var D={}, v=function(s){ return s===''||s==null||isNaN(+s)?null:+s; };
    T.lines.forEach(function(l){ var p=l.split(','); if(p.length!==T.head.length||l.indexOf('"')>=0) return; var d=p[ix.trade_date].replace(/-/g,''); if(!/^\d{8}$/.test(d)) return;
      (D[d]=D[d]||{})[p[ix.stock_id]]=[v(p[ix.total_reported])].concat(BANK.map(function(k){ return v(p[ix[k]]); })); });
    var ds=Object.keys(D).sort().slice(-20); if(!ds.length) throw new Error('張數檔是空的');
    var g={sig:sig,last:ds[ds.length-1],days:ds,x:{}}; ds.forEach(function(d){ g.x[d]=D[d]; });                 // x[日期][代號]＝[合計, 八家依 BANK 順序]
    await put({gov:g}); return {g:g,fresh:true}; }
  /* ---------- 匯入核心（12-27 改成單一入口 import.html；其他頁只顯示狀態） ---------- */
  var LINK='<a href="import.html" style="color:var(--accent)">資料匯入</a>', OPT={br:true,gov:true,auto:true}, onNew=function(){}, busy=false, DB=null, GV=null;
  // 沒有榜單時，是「當天沒成交」還是「缺資料」：HiStock 包寫在 branch_missing_reason、富邦包寫在 branch_status_qc；那天的狀態檔沒列這檔＝還沒上市或停牌（12-27）
  var noTrade=function(st,d){ var t=(st||{})[d]; return t?/no_trade/.test((t.branch_missing_reason||'')+(t.branch_status_qc||'')):Object.keys(st||{}).length>0; };
  function dash(d){ return d?d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6):''; }
  function opts(){ return get('bsopt').then(function(o){ o=o||{}; var r={}; Object.keys(OPT).forEach(function(k){ r[k]=o[k]===undefined?OPT[k]:!!o[k]; }); return r; }); }
  // 讀一串檔案存進瀏覽器。list＝[檔名, 取得 File 的函式, 大小]；用表頭認檔案種類，看不懂的回報在 bad
  async function readList(list,prog,track){
    var done=(await get('bsfiles'))||{}, meta=(await get('meta'))||{cls:{},mpRows:0,sum:null}, sum=meta.sum||{codes:0,dates:[],rows:0,codeList:[]};
    sum.dayRows=sum.dayRows||{}; meta.sum=sum; meta.cls=meta.cls||{};
    var CS={}, DS={}, B={}, T={}, pend=0, fin=[], R={rows:0,bad:[],empty:[]};
    (sum.codeList||[]).forEach(function(c){ CS[c]=1; }); (sum.dates||[]).forEach(function(d){ DS[d]=1; });
    async function flush(){ if(!fin.length) return; await merge(B,T); B={}; T={}; pend=0;
      if(track) fin.forEach(function(x){ done[x[0]]=x[1]; }); fin=[];
      sum.codeList=Object.keys(CS); sum.codes=sum.codeList.length; sum.dates=Object.keys(DS).sort();
      sum.rows=Object.keys(sum.dayRows).reduce(function(a,d){ return a+sum.dayRows[d]; },0);
      await put({meta:meta,bsfiles:done}); }
    for(var k=0;k<list.length;k++){
      var nm=list[k][0]; prog(k+1,list.length,nm);
      var tx=await (await list[k][1]()).text(), H=tx.slice(0,tx.indexOf('\n')<0?tx.length:tx.indexOf('\n')).replace(/^\uFEFF/,'').trim().split(','), has=function(x){ return H.indexOf(x)>=0; };
      if(has('side')&&has('net_lots')&&has('broker')){ var cnt={}, n0=0;
        csv(tx,function(p,ix){ var c=p[ix.stock_code], d=(p[ix.trade_date]||'').replace(/-/g,''); if(!c||d.length!==8) return;
          var b=B[c]=B[c]||{}; (b[d]=b[d]||[]).push(KEEP.map(function(x){ return p[ix[x]]; })); CS[c]=1; DS[d]=1; cnt[d]=(cnt[d]||0)+1; n0++; });
        Object.keys(cnt).forEach(function(d){ sum.dayRows[d]=cnt[d]; }); pend+=n0; R.rows+=n0; if(!n0) R.empty.push(nm); }
      else if(has('branch_status_qc')){
        csv(tx,function(p,ix){ var c=p[ix.stock_code], d=(p[ix.trade_date]||'').replace(/-/g,''); if(!c||d.length!==8) return;
          var o={}; STK.forEach(function(x){ var v=p[ix[x]]; if(v!==undefined&&v!=='') o[x]=v; }); (T[c]=T[c]||{})[d]=o; pend++; }); }
      else if(has('classification_status')&&has('broker')) csv(tx,function(p,ix,H){ var o={}; H.forEach(function(h,i){ o[h]=p[i]==null?'':p[i]; }); meta.cls[o.broker]=o; });
      else { R.bad.push(nm); continue; }
      fin.push([nm,list[k][2]]); if(pend>=1200000) await flush();
      await new Promise(function(r){ setTimeout(r,0); }); }
    await flush(); R.sum=sum; return R; }
  async function syncBr(root,prog){
    var one=PACK.test(root.name), dir=(one?null:await sub(root,'券商分點資訊'))||root, S=await scan(dir), names=Object.keys(S.files), done=(await get('bsfiles'))||{}, todo=[], small=[];
    if(!names.length) return {err:'這個資料夾裡找不到 BranchClean 整理包',pick:true};
    for(var i=0;i<names.length;i++){ var h=S.files[names[i]], f=await h.getFile(), o=done[names[i]];
      if(o===f.size) continue;
      if(o&&f.size<o*0.8&&/^branch_clean/.test(names[i])){ small.push(names[i]); continue; }                       // 比較不完整的版本不蓋掉完整的
      todo.push([names[i],h.getFile.bind(h),f.size]); }
    var key=function(n){ return (/(\d{8})/.exec(n)||[,'99999999'])[1]; };
    todo.sort(function(a,b){ return key(a[0])<key(b[0])?1:-1; });                    // 新的日子先讀
    if(todo.length) await readList(todo,prog,true);
    return {n:todo.length,small:small.length,pick:one,err:one?'只連到一包舊資料，之後的新分點讀不到':''}; }
  // 網站的交易日清單（data/stock/2330.txt）；算「落後行情幾天」「中間缺哪幾天」用
  var CAL=null; function cal(){ return CAL=CAL||fetch('data/stock/2330.txt?d='+new Date().toISOString().slice(0,13)).then(function(r){ return r.ok?r.text():''; }).then(function(t){ return t.split('\n').filter(function(l){ return /^\d{8},/.test(l); }).map(function(l){ return l.slice(0,8); }); }).catch(function(){ CAL=null; return []; }); }
  function behind(d,C){ return d&&C.length?C.filter(function(x){ return x>d; }).length:0; }
  // 目前瀏覽器裡有的資料到哪一天
  async function state(){ var m=await get('meta'), g=await get('gov'), d=await get('bsdir'), s=m&&m.sum, D=(s&&s.dates||[]).slice().sort(), C=await cal(), H={}; D.forEach(function(x){ H[x]=1; });
    return {dir:d?d.name:'', perm:d&&d.queryPermission?await d.queryPermission({mode:'read'}).catch(function(){ return 'prompt'; }):'', can:!!window.showDirectoryPicker,
      br:D.length?{last:D[D.length-1],first:D[0],days:D.length,codes:s.codes,rows:s.rows,cls:Object.keys(m.cls||{}).length,clsOk:Object.keys(m.cls||{}).filter(function(k){ var q=m.cls[k].classification_status; return q==='confirmed'||q==='candidate'; }).length,behind:behind(D[D.length-1],C),gaps:C.filter(function(x){ return x>D[0]&&x<D[D.length-1]&&!H[x]; })}:null, gov:g?{last:g.last,first:g.days[0],days:g.days.length,behind:behind(g.last,C)}:null, market:C[C.length-1]||''}; }
  // want＝{br,gov}；ui(項目, 狀態 run／ok／bad, 文字)。回傳有沒有新資料
  async function sync(dir,want,ui){
    if(busy) return false; busy=true; var fresh=false;
    try{
      if(want.br) try{ ui('br','run','檢查有沒有新檔…');
        var r=await syncBr(dir,function(k,n,nm){ ui('br','run','讀取 '+k+'／'+n+(/(\d{8})/.test(nm)?'（'+dash(/(\d{8})/.exec(nm)[1])+'）':'')); });
        if(r.n) fresh=true;
        if(r.err) ui('br','bad',r.err,r.pick); else ui('br','ok',(r.n?'剛讀了 '+r.n+' 個檔':'已是最新')+(r.small?'；'+r.small+' 個檔比原本小很多，沒有取代':''));
      }catch(e){ ui('br','bad',why(e),e.name==='NotFoundError'); }
      if(want.gov) try{ ui('gov','run','檢查有沒有新檔…');
        var g=PACK.test(dir.name)?null:await gov(dir,function(t){ ui('gov','run',t); });
        if(!g) ui('gov','bad','這個資料夾裡沒有八大行庫',true); else { if(g.fresh){ fresh=true; GV=null; } ui('gov','ok',g.fresh?'剛讀了新檔':'已是最新'); }
      }catch(e){ ui('gov','bad',why(e)); }
    } finally{ busy=false; }
    if(fresh) onNew(); return fresh; }
  function why(e){ var n=String(e&&e.name||e); return n==='QuotaExceededError'?'瀏覽器空間不足':n==='NotFoundError'?'資料夾或檔案被移動、刪除':'讀取失敗：'+String(e&&e.message||e).replace(/[<>&]/g,''); }
  async function pick(){ var d=await window.showDirectoryPicker({id:'twlv-branch',mode:'read'}); await put({bsdir:d}); return d; }
  async function clear(){ var d=await idb(); GV=null; return new Promise(function(res,rej){ var t=d.transaction(['kv','stk'],'readwrite'); ['kv','stk'].forEach(function(s){ t.objectStore(s).clear(); }); t.oncomplete=function(){ res(); }; t.onerror=function(){ rej(t.error); }; }); }
  // 其他頁：只有一行狀態＋「資料匯入」連結；已授權而且開著自動更新，就順便讀新檔
  async function start(id,fn){
    var box=document.getElementById(id); onNew=fn||onNew; if(!box) return;
    var lag=function(o){ return o&&o.behind?' <span class="bslag" style="color:var(--warn,var(--mid,#b45309));font-weight:500" title="主力、隔日沖等分點數字是 '+dash(o.last)+' 的，還沒反映之後的交易日">落後行情 '+o.behind+' 個交易日</span>':''; };
    var line=function(s,x){ box.innerHTML='<span class="mu">'+(s.br?'分點到 '+dash(s.br.last):'還沒匯入分點')+lag(s.br)+(s.gov?'・八大行庫到 '+dash(s.gov.last)+lag(s.gov):'')+(x?'・'+x:'')+'</span>　'+LINK; };
    try{ var s=await state(), o=await opts(); line(s);
      if(!s.can||!s.dir||!o.auto) return;
      if(s.perm!=='granted') return line(s,'要檢查有沒有新檔，請到資料匯入按一次');
      var bad=[]; await sync(await get('bsdir'),o,function(k,st,t){ var n=k==='br'?'分點':'八大行庫'; if(st==='run'&&/讀取/.test(t)) box.innerHTML='<span class="mu">'+n+t+'，請先不要關掉這一頁</span>'; if(st==='bad') bad.push(n+'：'+t); });
      line(await state(),bad.join('；'));
    }catch(e){ box.innerHTML=LINK; } }
  // 主力 N 日＝前 15 大買超＋前 15 大賣超分點的淨張數（跟籌碼看板、四季同一個算法）；回傳 {last, v:[[1日,缺幾天],[5日],[10日],[20日]]}
  function main(code){ return get('meta').then(function(m){ var D=m&&m.sum&&m.sum.dates||[]; if(!D.length) return null;
    return get(code,'stk').then(function(k){ if(!k) return {last:D[D.length-1],v:null}; var bk=k.bk||{}, st=k.st||{};
      return {last:D[D.length-1],v:[1,5,10,20].map(function(n){ var s=0, miss=0, w=D.slice(-n);
        w.forEach(function(d){ var R=bk[d]; if(R&&R.length) R.forEach(function(x){ var v=Array.isArray(x)?x[5]:x.net_lots; if(v!==''&&v!=null&&!isNaN(+v)) s+=+v; });
          else if(!noTrade(st,d)) miss++; });
        return [s,miss+Math.max(0,n-w.length)]; })}; }); }); }
  // 八大行庫 N 日合計（張）
  function govN(code){ GV=GV||get('gov'); return GV.then(function(g){ if(!g) return null;
    return {last:g.last,v:[1,5,10,20].map(function(n){ var w=g.days.slice(-n), s=0, miss=Math.max(0,n-w.length), hit=0; w.forEach(function(d){ var r=g.x[d][code]; if(r&&r[0]!=null){ s+=r[0]; hit++; } }); return [s,hit?miss:n]; })}; }); }
  return {start:start,cal:cal,behind:behind,canon:canon,noTrade:noTrade,state:state,opts:opts,setOpts:function(o){ return put({bsopt:o}); },dir:function(){ return get('bsdir'); },pick:pick,sync:sync,clear:clear,main:main,gov:govN,dash:dash,isPack:function(n){ return PACK.test(n); },
    files:function(L,prog){ L=[].slice.call(L); var ig=L.filter(function(f){ return /^(mainprofit|branch_row_qc|quality_issues|meta_)/i.test(f.name); }).length; L=L.filter(function(f){ return !/^(mainprofit|branch_row_qc|quality_issues|meta_)/i.test(f.name); });
      return readList(L.map(function(f){ return [f.name,function(){ return Promise.resolve(f); },f.size]; }),prog,false).then(function(r){ r.ignored=ig; return r; }); }};
})();
