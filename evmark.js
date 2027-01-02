/* 重大事件：字、顏色、畫在 K 棒下方的寫法，籌碼看板與乖離點位共用（2027-01-02 抽出來，兩頁不會再不同步）。
   顏色照意義分六組，避開 K 棒的紅綠：藍＝庫藏股、橘＝內部人賣、紫紅＝營收財報法說、青＝股利股本、黑（深色模式白）＝重大訊息、灰＝交易限制。 */
window.EVM=(function(){
  var T={buy:['庫藏股','庫','--ev-buy'],ins:['申報轉讓','讓','--ev-ins'],conf:['法說會','法','--ev-conf'],confi:['受邀法說','邀','--ev-confi'],rev:['營收','營','--ev-rev'],fin:['財報','財','--ev-fin'],exd:['除權息','息','--ev-exd'],news:['重大訊息','訊','--ev-news'],attn:['注意','注','--ev-attn'],disp:['處置','處','--ev-disp'],cover:['停券','停券','--ev-cover']};
  var N=[['現金增資','增'],['私募','增'],['可轉債','債'],['減資','減'],['併購','併'],['暫停交易','牌'],['恢復交易','復'],['退票','票'],['重整破產','整'],['資安','駭'],['災害停工','災'],['搜索','搜']];
  var css=function(v){ return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); };
  function gl(e){ var k=e[1], x=e[2]||'';
    if(k==='exd') return /^除權(?!息)/.test(x)?'權':/^減資/.test(x)?'減':/分割|面額/.test(x)?'割':'息';
    if(k==='news'){ var q=N.filter(function(n){ return x.indexOf(n[0])===0; })[0]; return q?q[1]:'訊'; }
    return T[k]?T[k][1]:'・'; }
  // 直接把字畫在當天 K 棒最低點下方；同一天好幾件往下排，跟旁邊的字疊到也往下讓。o={bars:()=>[{t,l}], list:()=>事件, on:()=>要不要畫, chart:()=>圖}
  function attach(ser,o){ var upd=function(){};
    var draw=function(target){ target.useMediaCoordinateSpace(function(sc){
      var chart=o.chart(); if(!o.on()||!chart) return; var c=sc.context, ts=chart.timeScale(), B=o.bars(), P={}, box=[]; B.forEach(function(p){ P[p.t]=p; });
      c.textAlign='center'; c.textBaseline='top'; c.lineJoin='round'; var fs=12, lh=14, by={};
      // 注意常連續好幾天：10 個交易日內只標第一次，而且最後畫、沒位置就不畫
      var ix={}, la=-99, lo={}; B.forEach(function(p,i){ ix[p.t]=i; });
      o.list().forEach(function(e){ if(!P[e[0]]||!T[e[1]]||e[1]==='confi') return; if(e[1]==='attn'){ var i=ix[e[0]], near=i-la<=10; la=i; if(!near) lo[e[0]]=[e]; return; } (by[e[0]]=by[e[0]]||[]).push(e); });
      var todo=Object.keys(by).sort().map(function(t){ return [t,by[t],0]; }).concat(Object.keys(lo).sort().map(function(t){ return [t,lo[t],1]; }));
      todo.forEach(function(w0){ var t=w0[0]; var x=ts.timeToCoordinate(t), y0=ser.priceToCoordinate(P[t].l); if(x==null||y0==null||x<-10||x>sc.mediaSize.width+10) return;
        var y=y0+5, seen={};
        w0[1].forEach(function(e){ var g=gl(e); if(seen[g]) return; seen[g]=1; var h=g.length*(g.length>1?12:lh);
          var hit=function(){ return box.some(function(b){ return Math.abs(b[0]-x)<fs+1&&y<b[2]&&y+h>b[1]; }); }; for(var k=0;k<8&&hit();k++) y+=7; if(w0[2]&&k>2) return;
          if(y+h>sc.mediaSize.height) return; box.push([x,y,y+h]);
          c.font='700 '+fs+'px "Microsoft JhengHei","PingFang TC",sans-serif'; c.strokeStyle=css('--surface'); c.lineWidth=3; c.fillStyle=css(T[e[1]][2]);
          g.split('').forEach(function(w,i){ c.strokeText(w,x,y+i*12); c.fillText(w,x,y+i*12); }); y+=h; }); }); }); };
    var prim={attached:function(a){ upd=a.requestUpdate; },detached:function(){},updateAllViews:function(){},paneViews:function(){ return [{zOrder:function(){ return 'top'; },renderer:function(){ return {draw:draw}; }}]; },redraw:function(){ upd(); }};
    ser.attachPrimitive(prim); return prim; }
  var G=function(k,w){ return '<span style="color:var(--ev-'+k+')">'+w+'</span>'; };
  // 兩頁共用的「圖上的字」對照
  function help(){ return [
    [G('buy','庫'),'庫藏股：公司宣布買回、買完。2021 年起'],[G('ins','讓'),'內部人申報要在市場賣股票。2026-12-23 起累積'],
    [G('conf','法')+G('rev','　營')+G('fin','　財'),'公司自己的法說會（2021 年起，標在開會那天）、月營收、財報（本站第一次看到的日子）'],[G('confi','邀'),'受邀去券商論壇，只列在清單、不畫在圖上'],
    [G('exd','息')+G('exd','　權')+G('exd','　減'),'除息或除權息、除權、減資換股'],
    [G('news','增 債 減 併'),'重大訊息：現金增資或私募、可轉債、減資、併購'],[G('news','牌 駭 災 票'),'重大訊息：暫停交易、資安、停工、退票'],
    [G('attn','注')+G('attn','　處'),'列入注意、處置。連續被注意只標第一次'],[G('cover','停券'),'融券要在這天前回補。2026-12-29 起累積'],
    ['','重大訊息＝公司依規定必須馬上公告的大事。官方只給最新一天，所以從 2026-12-31 起累積；只收會影響股價的幾類，用公告文字自動分類，以公告原文為準。']]; }
  // 清單用：注意常連續好幾天，相隔 14 天內的併成一列，寫出幾次
  function fold(L){ var out=[], g=null, day=function(d){ return Date.parse(d)/864e5; };
    L.forEach(function(e){ if(e[1]!=='attn'){ out.push(e); return; }
      if(g&&day(e[0])-day(g[0])<=14){ g.n++; g[0]=e[0]; out.splice(out.indexOf(g),1); out.push(g); g[2]='列入注意 '+g.n+' 次（'+g.a.slice(5)+' 起）'; }
      else{ g=[e[0],'attn',e[2]]; g.n=1; g.a=e[0]; out.push(g); } });
    return out; }
  // 清單一列
  function li(e,soon,esc){ var c=T[e[1]]?'var('+T[e[1]][2]+')':'var(--muted)', g=gl(e);
    return '<li class="m"><span class="gl" style="color:'+c+(g.length>1?';font-size:11.5px':'')+'">'+g+'</span><span>'+(soon?'<b>即將</b> ':'')+esc(e[2])+'</span><span class="mono mu d">'+esc(e[0])+'</span></li>'; }
  return {T:T,gl:gl,attach:attach,help:help,li:li,fold:fold};
})();
