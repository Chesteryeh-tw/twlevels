/* 今日戰情：一排小按鈕，點了才往下展開（蓋在內容上，不把圖往下推）。資料 data/war.json（war.py 每天產生），樣式在 site.css。
   2027-01-02 第二版：使用者說四個大方框占掉太多看圖的空間。虛線框＝還沒驗證。 */
(function(){
  var el=document.getElementById('war'); if(!el) return;
  var pg=el.getAttribute('data-p'), W=null, on='';
  var esc=function(s){ return String(s==null?'':s).replace(/[&<>"]/g,function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); };
  var EV={pass:['pass','回測有賺'],track:['unv','驗證中'],none:['unv','未驗證'],fail:['unv','回測沒過'],avoid:['anti','要避開']};
  var SD={'多':'up','轉強':'up','空':'dn','轉弱':'dn','小心':'ca'};
  var TO={watch:'chips.html'};   // 其他頁＝在這頁換股票
  var sg=function(v){ return v==null?'':'<span class="'+(v>0?'r':v<0?'g':'')+'">'+(v>0?'+':'')+(+v).toFixed(1)+'%</span>'; };
  function draw(){ var p=W.pages[pg]; if(!p) return; var bt=pg==='bt', sx=el.firstChild?el.firstChild.scrollLeft:0;
    var h='<div class="wbar"><b title="'+esc(p.role)+'">'+(bt?'哪些有用':'今日戰情')+'</b>'+p.tiles.map(function(t){ var e=EV[t.ev]||EV.none;
      return '<button type="button" class="wi '+e[0]+(on===t.k?' on':'')+'" data-k="'+t.k+'" aria-expanded="'+(on===t.k)+'" title="'+esc(t.n+'：'+e[1])+'"><i class="sd '+(SD[t.side]||'')+'">'+esc(t.side)+'</i>'+esc(t.s||t.n)+'<b class="'+(t.c?'':'z')+'">'+t.c+'</b></button>'; }).join('')+'</div>';
    var t=p.tiles.filter(function(x){ return x.k===on; })[0];
    if(t){ var e=EV[t.ev]||EV.none;
      h+='<div class="wd"><div class="wt"><b>'+esc(t.n)+'</b><span class="tag '+e[0]+'">'+e[1]+'</span><span class="mu">'+(bt?'':esc(W.date)+' 收盤')+'</span><button type="button" data-x="1" aria-label="關閉">✕</button></div><p>'+esc(t.why)+'</p>'+
        (t.list.length?'<div class="wl'+(bt?' nb':'')+'">'+t.list.map(function(x){ return bt?'<a><span>'+esc(x[1])+'</span><span class="n">'+esc(x[3])+'</span></a>'
          :'<a href="'+(TO[pg]||'')+'#'+x[0]+'"><span class="c">'+x[0]+'</span><span>'+esc(x[1])+'</span>'+sg(x[2])+(x[3]?'<span class="n">'+esc(x[3])+'</span>':'')+'</a>'; }).join('')+'</div>'+(t.c>t.list.length?'<p class="mu">只列成交金額最大的 '+t.list.length+' 檔</p>':'')
          :'<p class="mu">'+(p.nochange&&t.k!=='big'?'今天缺前一個交易日的季節，換季名單明天恢復。':'今天沒有符合的股票。')+'</p>')+'</div>'; }
    el.innerHTML=h; el.firstChild.scrollLeft=sx; }
  el.addEventListener('click',function(e){ if(e.target.closest('.wl a')){ on=''; setTimeout(draw,0); return; } var b=e.target.closest('button'); if(!b) return;
    var k=b.getAttribute('data-k'); on=!k||on===k?'':k; draw(); });
  document.addEventListener('click',function(e){ if(on&&!el.contains(e.target)&&document.contains(e.target)){ on=''; draw(); } });
  document.addEventListener('keydown',function(e){ if(on&&e.key==='Escape'){ on=''; draw(); } });
  // 桌機：放進頂列右邊的空位，不另外占一行；窄螢幕放回原本的位置
  var home=document.createComment('war'), mq=window.matchMedia('(min-width:1200px)'); el.parentNode.insertBefore(home,el);
  function place(){ var nav=document.querySelector('nav.sitenav'); if(mq.matches&&nav) nav.appendChild(el); else home.parentNode.insertBefore(el,home.nextSibling); }
  place(); mq.addEventListener('change',place); document.addEventListener('DOMContentLoaded',place);
  fetch('data/war.json?t='+Date.now(),{cache:'no-store'}).then(function(r){ if(!r.ok) throw 0; return r.json(); }).then(function(j){ W=j; draw(); }).catch(function(){});
})();
