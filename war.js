/* 今日戰情：各看板最上面那排（2027-01-02）。資料 data/war.json（war.py 每天產生），樣式在 site.css。 */
(function(){
  var el=document.getElementById('war'); if(!el) return;
  var pg=el.getAttribute('data-p'), W=null, on='', hide=false, KEY='twlvWar';
  try{ hide=!!(JSON.parse(localStorage.getItem(KEY)||'{}')[pg]); }catch(e){}
  var esc=function(s){ return String(s==null?'':s).replace(/[&<>"]/g,function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; }); };
  var EV={pass:['pass','回測有賺'],track:['unv','驗證中'],none:['unv','未驗證'],fail:['unv','回測沒過'],avoid:['anti','要避開']};
  var SD={'多':'up','轉強':'up','空':'dn','轉弱':'dn','小心':'ca'};
  var TO={index:'',chips:'',bias:'',seasons:'',watch:'chips.html',bt:''};   // 空的＝在這頁換股票
  var sg=function(v){ return v==null?'':'<span class="'+(v>0?'r':v<0?'g':'')+'">'+(v>0?'+':'')+(+v).toFixed(1)+'%</span>'; };
  function draw(){ var p=W.pages[pg]; if(!p) return;
    var h='<div class="wh"><b>'+(pg==='bt'?'哪些做法有用':'今日戰情')+'</b><span>'+esc(p.role)+'</span><span class="mono">'+(pg==='bt'?'':esc(W.date)+' 收盤')+'</span><button type="button" data-hide="1">'+(hide?'展開 ▾':'收起 ▴')+'</button></div>';
    if(!hide){
      h+='<div class="wt">'+p.tiles.map(function(t){ var e=EV[t.ev]||EV.none;
        return '<button type="button" class="wi'+(on===t.k?' on':'')+'" data-k="'+t.k+'" aria-expanded="'+(on===t.k)+'"><span class="wn"><span>'+esc(t.n)+'</span><span class="wc'+(t.c?'':' z')+'">'+t.c+'</span></span>'+
          '<span class="wg"><span class="sd '+(SD[t.side]||'')+'">'+esc(t.side)+'</span><span class="tag '+e[0]+'">'+e[1]+'</span></span><span class="wx">'+(t.list.slice(0,3).map(function(x){ return esc(x[1]); }).join('、')||'今天沒有')+'</span></button>'; }).join('')+'</div>';
      var t=p.tiles.filter(function(x){ return x.k===on; })[0];
      if(t) h+='<div class="wd"><p>'+esc(t.why)+'</p>'+(t.list.length?'<div class="wl'+(pg==='bt'?' nb':'')+'">'+t.list.map(function(x){ return pg==='bt'?'<a><span>'+esc(x[1])+'</span><span class="n">'+esc(x[3])+'</span></a>'
          :'<a href="'+TO[pg]+'#'+x[0]+'" data-c="'+x[0]+'"><span class="c">'+x[0]+'</span><span>'+esc(x[1])+'</span>'+sg(x[2])+(x[3]?'<span class="n">'+esc(x[3])+'</span>':'')+'</a>'; }).join('')+'</div>'+(t.c>t.list.length?'<p style="margin:8px 0 0">只列成交金額最大的 '+t.list.length+' 檔</p>':''):'<p>今天沒有符合的股票。</p>')+'</div>';
      if(p.nochange) h+='<p style="margin:8px 0 0;font-size:12.5px;color:var(--muted)">今天缺前一個交易日的季節，換季名單明天恢復。</p>';
    }
    el.innerHTML=h; }
  el.addEventListener('click',function(e){ var b=e.target.closest('button'); if(!b) return;
    if(b.getAttribute('data-hide')){ hide=!hide; try{ var s=JSON.parse(localStorage.getItem(KEY)||'{}'); s[pg]=hide?1:0; localStorage.setItem(KEY,JSON.stringify(s)); }catch(x){} }
    else{ var k=b.getAttribute('data-k'); on=on===k?'':k; } draw(); });
  fetch('data/war.json?t='+Date.now(),{cache:'no-store'}).then(function(r){ if(!r.ok) throw 0; return r.json(); }).then(function(j){ W=j; draw(); }).catch(function(){});
})();
