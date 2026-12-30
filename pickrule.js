/* 明日名單「精選」的判斷規則（明日名單與籌碼看板共用，2026-12-29）；跟 picks.py 的 chip_vote、tier 一樣。
 * x＝data/picks.json 的一檔；mp＝主力 5 日買賣超 ÷ 5 日量（%），沒有分點資料給 null */
var PickRule=(function(){
  /* 主力跟外資或投信同方向時多半是同一筆單（法人也透過分點下單），只顯示、不另外加票；反方向才算一票（12-29） */
  function votes(x,mp){ var m=x.m.slice(), q=mp==null?0:Math.abs(mp)<1?0:mp>0?1:-1, dup=q!==0&&(m[0]===q||m[1]===q); if(mp!=null) m.push(q); var t=x.m.reduce(function(a,c){ return a+c; },0)+(dup?0:q);
    return {m:m,dup:dup,v:[x.vote[0],t>=2?1:t<=-2?-1:0,x.vote[2]]}; }
  function tier(x,sd,mp){ var k=sd==='L'?1:-1; if((sd==='L'?x.VL:x.VS).length) return 0; var v=votes(x,mp).v.map(function(a){ return a*k; }), t=v[0]+v[1]+v[2];
    if(t===3) return sd==='S'&&x.slow?1:2; return (t===2&&Math.min.apply(null,v)===0)||(sd==='L'&&x.key)?1:0; }
  return {votes:votes,tier:tier,
    /* 做多的「先避開」提醒：停損太遠、離壓力太近、今天跌 3% 以上收黑、漲停但外資轉賣（近一年 387 筆：抱 10 天比大盤 −0.31%，外資續買的 +1.58%）（網頁排到後面、可藏起來；不是剔除） */
    risk:function(x){ var a=[]; if(x.sl!=null&&x.sl/x.p<.9) a.push('停損太遠'); if(x.vote[2]<0||x.inr||(x.up!=null&&x.up/x.p<1.02)) a.push('離壓力太近'); if(x.blk) a.push('今天跌 3% 以上收黑'); if(x.g>=9.5&&x.m[0]>0&&x.d1&&x.d1[0]<=-.01*x.v) a.push('漲停但外資轉賣'); return a; },
    SEA:{spring:'春（打底）',early:'立夏（剛要起漲，隔天別追）',summer:'盛夏（主升段）',autumn:'秋（高檔出貨）',winter:'冬（下跌）'},
    FLG:{fallwarn:'入秋警訊',fw60:'入秋警訊',exit3:'跌破月線第 3 天',bear:'空頭排列',nobid:'無量下跌',base20:'20 天沒破底',fake:'無量假跌破',hot:'極端乖離'},
    VET:{yn:'營收年減或沒有營收資料',open:'剛帶量開布林，隔天別追',fall:'入秋警訊',exit3:'跌破月線第 3 天',nh:'營收創 12 個月新高',y3:'營收連 3 月年增 > 20%',up3:'上軌斜率 > 3%，走勢太強',sq:'券資比 ≥ 20%，有軋空風險',exd:'3 個交易日內除權息'}};
})();
