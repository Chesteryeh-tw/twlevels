/* 重大事件標記：籌碼看板與乖離點位共用。2027-01-02 第二版（使用者：改成像四季那條色塊，放在 K 線圖最下面）。
   形狀＝哪一類、顏色＝哪一種：●公司公布的數字（營收、財報、法說會）、▲▼買賣自家股票（庫藏股、內部人申報賣）、◆股利與股本、■交易限制、✕意外。
   最下面那排固定放注意、處置、停券，其他放上一排；同一天好幾件就往上疊。避開 K 棒的紅綠。 */
window.EVM=(function(){
  var K={rev:['月營收','o','--ev-rev'],fin:['財報','o','--ev-fin'],conf:['法說會','o','--ev-conf'],confi:['受邀法說','O','--ev-confi'],
    buy:['庫藏股','u','--ev-buy'],ins:['申報轉讓','v','--ev-ins'],exd:['除權息','d','--ev-exd'],cap:['增資、可轉債、減資、併購','d','--ev-cap'],
    acc:['停工、資安、退票、暫停交易','x','--ev-acc'],attn:['注意','s','--ev-attn'],disp:['處置','s','--ev-disp'],cover:['停券','S','--ev-cover']};
  var CAP=/^(現金增資|私募|可轉債|減資|併購)/;
  var css=function(v){ return getComputedStyle(document.documentElement).getPropertyValue(v).trim(); };
  var esc=function(s){ return String(s==null?'':s).replace(/[&<>"]/g,function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); };
  function kind(e){ return e[1]==='news'?(CAP.test(e[2]||'')?'cap':'acc'):e[1]; }
  // 形狀：以 (0,0) 為中心、半徑 4 的點
  var P={u:[[0,-4.4],[4.6,3.6],[-4.6,3.6]],v:[[0,4.4],[4.6,-3.6],[-4.6,-3.6]],d:[[0,-5],[5,0],[0,5],[-5,0]],s:[[-4,-4],[4,-4],[4,4],[-4,4]]};
  function sym(k){ var t=K[k]; if(!t) return ''; var s=t[1], f=P[s.toLowerCase()], c='var('+t[2]+')', h;
    if(s==='o'||s==='O') h='<circle r="'+(s==='O'?3.5:4.2)+'"'+(s==='O'?' fill="none" stroke="'+c+'" stroke-width="1.6"':' fill="'+c+'"')+'/>';
    else if(s==='x') h='<path d="M-3.6-3.6 3.6 3.6M3.6-3.6-3.6 3.6" stroke="'+c+'" stroke-width="2.4" stroke-linecap="round"/>';
    else h='<polygon points="'+f.map(function(p){ return p.join(','); }).join(' ')+'"'+(s==='S'?' transform="scale(.85)" fill="none" stroke="'+c+'" stroke-width="2"':' fill="'+c+'"')+'/>';
    return '<svg class="evs" viewBox="-6 -6 12 12" width="12" height="12" aria-hidden="true">'+h+'</svg>'; }
  // o={bars:()=>[{t}], list:()=>事件, on:()=>要不要畫, chart:()=>圖, box:圖的容器}
  function attach(ser,o){ var upd=function(){}, top={};
    function groups(){ var B=o.bars(), ix={}, by={}; B.forEach(function(p){ ix[p.t]=1; });
      o.list().forEach(function(e){ var k=kind(e); if(!ix[e[0]]||!K[k]||k==='confi') return; (by[e[0]]=by[e[0]]||[]).push([k,e]); }); return by; }
    var draw=function(target){ target.useMediaCoordinateSpace(function(sc){
      var chart=o.chart(); top={}; if(!o.on()||!chart) return; var c=sc.context, ts=chart.timeScale(), W=sc.mediaSize.width, H=sc.mediaSize.height, by=groups(), box=[], bs=ts.options().barSpacing||6, LH=12;
      c.lineJoin='round'; c.lineCap='round';
      function put(x,lane,k,hw){ var t=K[k], s=t[1], y=H-8-lane*LH, col=css(t[2]);
        c.save(); c.translate(x,y); c.beginPath();
        if(s==='o') c.arc(0,0,4.2,0,7); else if(s==='x'){ c.moveTo(-3.6,-3.6); c.lineTo(3.6,3.6); c.moveTo(3.6,-3.6); c.lineTo(-3.6,3.6); }
        else P[s.toLowerCase()].forEach(function(p,i){ var q=hw&&s.toLowerCase()==='s'?p[0]/4*hw:p[0]; i?c.lineTo(q,p[1]):c.moveTo(q,p[1]); });
        if(s!=='x') c.closePath();
        if(k!=='attn'){ c.strokeStyle=css('--surface'); c.lineWidth=s==='x'?5.5:3; c.stroke(); }
        if(s==='x'||s==='S'){ if(s==='S'){ c.fillStyle=css('--surface'); c.fill(); } c.strokeStyle=col; c.lineWidth=s==='x'?2.4:1.8; c.stroke(); } else{ c.fillStyle=col; c.fill(); }
        c.restore(); box.push([x,lane,hw||4.5]); }
      var free=function(x,l){ return !box.some(function(b){ return b[1]===l&&Math.abs(b[0]-x)<b[2]+4.5; }); };
      var D=Object.keys(by).sort(), X={}; D=D.filter(function(t){ var x=ts.timeToCoordinate(t); if(x==null||x<-8||x>W+8) return false; X[t]=x; return true; });
      var aw=Math.max(1.5,Math.min(4,(bs-1)/2));                    // 注意：一天一格、連著排，跟四季的色塊一樣
      D.forEach(function(t){ if(by[t].some(function(z){ return z[0]==='attn'; })){ put(X[t],0,'attn',aw); top[t]=0; } });
      D.forEach(function(t){ var seen={attn:1}; by[t].sort(function(a,b){ var r=function(z){ return z[0]==='disp'?0:z[0]==='cover'?1:2; }; return r(a)-r(b); }).forEach(function(z){ var k=z[0]; if(seen[k]) return; seen[k]=1;
        var l=k==='disp'||k==='cover'?0:1; while(l<6&&(!free(X[t],l)||(top[t]!=null&&l<=top[t]))) l++; put(X[t],l,k); top[t]=l; }); }); }); };
    // 滑到那天：寫出是什麼事件
    var tip=null; if(o.box){ var old=o.box.querySelector('.evtip'); if(old) old.remove(); tip=document.createElement('div'); tip.className='evtip'; tip.hidden=true; o.box.appendChild(tip); }
    function move(p){ if(!tip) return; var t=p&&p.time; if(t&&typeof t!=='string') t=t.year+'-'+String(t.month).padStart(2,'0')+'-'+String(t.day).padStart(2,'0');
      var L=t&&p.point&&o.on()?groups()[t]:null; if(!L){ tip.hidden=true; return; }
      tip.innerHTML=L.map(function(z){ return '<div>'+sym(z[0])+'<span>'+esc(z[1][2])+'</span></div>'; }).join(''); tip.hidden=false;
      var ch=o.chart(), lw=0, h=0; try{ lw=ch.priceScale('left').width(); }catch(e){} try{ h=ch.panes()[0].getHeight(); }catch(e){}
      var x=lw+p.point.x+12; if(x+tip.offsetWidth>o.box.clientWidth-60) x=lw+p.point.x-12-tip.offsetWidth;
      tip.style.left=Math.max(4,x)+'px'; tip.style.top=Math.max(4,h-16-((top[t]||0)+1)*12-tip.offsetHeight)+'px'; }
    try{ o.chart().subscribeCrosshairMove(move); }catch(e){}
    var prim={attached:function(a){ upd=a.requestUpdate; },detached:function(){},updateAllViews:function(){},paneViews:function(){ return [{zOrder:function(){ return 'top'; },renderer:function(){ return {draw:draw}; }}]; },redraw:function(){ upd(); }};
    ser.attachPrimitive(prim); return prim; }
  // 圖例：符號＋短名稱，一直看得到
  function legend(){ return ['attn','disp','cover','rev','fin','conf','buy','ins','exd','cap','acc'].map(function(k){ return '<span>'+sym(k)+({cap:'增資減資',acc:'意外'}[k]||K[k][0])+'</span>'; }).join(''); }
  function help(){ var g=function(){ return Array.prototype.map.call(arguments,function(k){ return sym(k)+' '+K[k][0]; }).join('<br>'); }; return [
    [g('attn','disp','cover'),'交易限制，固定在最下面一排。停券＝融券要在這天前回補；停券從 2026-12-29 起累積'],
    [g('rev','fin','conf'),'公司公布的數字。營收、財報記的是本站第一次看到的日子；法說會標在開會那天，2021 年起'],
    [g('buy'),'公司宣布買回自家股票、買完，2021 年起'],[g('ins'),'內部人申報要在市場賣股票，2026-12-23 起累積'],
    [g('exd'),'除息、除權、減資換股'],[sym('cap')+' 增資減資','重大訊息裡的現金增資、私募、可轉債、減資、併購'],[sym('acc')+' 意外','重大訊息裡的暫停交易、資安、停工、退票'],
    [g('confi'),'受邀去券商論壇，只列在清單，不畫在圖上'],
    ['','重大訊息＝公司依規定必須馬上公告的大事。官方只給最新一天，所以從 2026-12-31 起累積；用公告文字自動分類，以公告原文為準。同一天有好幾件就往上疊。']]; }
  // 清單用：注意常連續好幾天，相隔 14 天內的併成一列，寫出幾次和最近一次的原因
  function fold(L){ var out=[], g=null, day=function(d){ return Date.parse(d)/864e5; };
    L.forEach(function(e){ if(e[1]!=='attn'){ out.push(e); return; }
      if(g&&day(e[0])-day(g[0])<=14){ g.n++; g[0]=e[0]; out.splice(out.indexOf(g),1); out.push(g); g[2]=String(e[2]).replace(/^注意/,'注意 '+g.n+' 次（'+g.a.slice(5)+' 起）'); }
      else{ g=[e[0],'attn',e[2]]; g.n=1; g.a=e[0]; out.push(g); } });
    return out; }
  function li(e,soon){ return '<li class="m"><span class="gl">'+sym(kind(e))+'</span><span>'+(soon?'<b>即將</b> ':'')+esc(e[2])+'</span><span class="mono mu d">'+esc(e[0])+'</span></li>'; }
  return {K:K,kind:kind,sym:sym,attach:attach,legend:legend,help:help,li:li,fold:fold};
})();
