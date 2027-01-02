/* twlevels 全站頂列（2026-12-21 改版）。頁籤只改這裡。
   用法：<nav class="sitenav" data-page="chips"></nav> ＋ <script src="site.js"></script>
   三線點位、籌碼看板、乖離點位、四季互相切換時，網址後面的 #代號 會跟著帶過去。 */
/* 會隨主管機關公告改變的制度，全站只寫這裡（2026-12-29）。改回時只要改數字。
   call＝融資追繳線：2026-11-24 起 130% → 120%（證交所公告，金管會說會視市場狀況調回）
   banDown＝平盤以下不得融券、借券放空：2026-11-23 起；ban＝最後一次查到仍有效的日期 */
window.TWRULE={call:120,callFrom:'2026-11-24',banDown:true,banFrom:'2026-11-23',ban:'2026-12-14'};
(function(){
  var PAGES=[['./','三線點位','index'],['chips.html','籌碼看板','chips'],['bias.html','乖離點位','bias'],
             ['seasons.html','四季','seasons'],['bt.html','回測','bt'],['watch.html','明日名單','watch'],['import.html','資料匯入','import']];
  var CARRY={index:1,chips:1,bias:1,seasons:1};
  function code(){ var h=(location.hash||'').replace('#',''); return /^[0-9A-Z]{4,6}$/.test(h)?h:''; }
  function render(nav){
    var cur=nav.getAttribute('data-page')||'', c=code();
    var tabs=PAGES.map(function(p){
      var href=p[0]+(CARRY[p[2]]&&c?'#'+c:'');
      return '<a href="'+href+'"'+(CARRY[p[2]]?' data-carry="'+p[0]+'"':'')+(p[2]===cur?' class="on" aria-current="page"':'')+'>'+p[1]+'</a>';
    }).join('');
    var w=nav.querySelector('#war');   // 桌機時戰情列放在頂列右邊（war.js），換股票重畫頁籤時要留著
    nav.innerHTML='<a class="brand" href="./">TW LEVELS</a><div class="tabs">'+tabs+'</div>'; if(w) nav.appendChild(w);
  }
  function all(){ var n=document.querySelectorAll('nav.sitenav'); for(var i=0;i<n.length;i++) render(n[i]); }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',all); else all();
  window.addEventListener('hashchange',all);
  // 頁面用 replaceState 換股票時不會觸發 hashchange，所以點的當下再帶上目前的代號
  document.addEventListener('click',function(e){
    var a=e.target.closest&&e.target.closest('nav.sitenav a[data-carry]'); if(!a) return;
    var c=code(); a.setAttribute('href',a.getAttribute('data-carry')+(c?'#'+c:''));
  },true);
})();
