/* 明日名單「精選」的判斷規則（明日名單與籌碼看板共用，2026-12-29）；跟 picks.py 的 chip_vote、tier 一樣。
 * x＝data/picks.json 的一檔；mp＝主力 5 日買賣超 ÷ 5 日量（%），沒有分點資料給 null */
var PickRule=(function(){
  function votes(x,mp){ var m=x.m.slice(); if(mp!=null) m.push(Math.abs(mp)<1?0:mp>0?1:-1); var t=m.reduce(function(a,c){ return a+c; },0);
    return {m:m,v:[x.vote[0],t>=2?1:t<=-2?-1:0,x.vote[2]]}; }
  function tier(x,sd,mp){ var k=sd==='L'?1:-1; if((sd==='L'?x.VL:x.VS).length) return 0; var v=votes(x,mp).v.map(function(a){ return a*k; }), t=v[0]+v[1]+v[2];
    if(t===3) return 2; return (t===2&&Math.min.apply(null,v)===0)||(sd==='L'&&x.key)?1:0; }
  return {votes:votes,tier:tier,
    SEA:{spring:'春（打底）',early:'立夏（剛要起漲，隔天別追）',summer:'盛夏（主升段）',autumn:'秋（高檔出貨）',winter:'冬（下跌）'},
    FLG:{fallwarn:'入秋警訊',fw60:'入秋警訊',exit3:'跌破月線第 3 天',bear:'空頭排列',nobid:'無量下跌',base20:'20 天沒破底',fake:'無量假跌破',hot:'極端乖離'},
    VET:{yn:'營收年減或沒有營收資料',open:'剛帶量開布林，隔天別追',fall:'入秋警訊',exit3:'跌破月線第 3 天',nh:'營收創 12 個月新高',y3:'營收連 3 月年增 > 20%',up3:'上軌斜率 > 3%，走勢太強',sq:'券資比 ≥ 20%，有軋空風險'}};
})();
