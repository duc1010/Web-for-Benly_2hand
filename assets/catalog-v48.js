/* BENLY catalog helpers: all decisions derived from existing catalog data. */
(function(root){
'use strict';
const live=p=>p.status==='available'&&!p.sold;
const archived=p=>p.status==='sold'||p.sold===true;
function premium(items){
  const seen=new Set();
  return items.filter(p=>{if(!p||(!live(p)&&!archived(p)&&p.status!=='reserved')||!Number.isFinite(Number(p.price))||Number(p.price)<=300000||seen.has(p.id))return false;seen.add(p.id);return true;})
    .sort((a,b)=>Number(b.price)-Number(a.price));
}
function featuredProducts(items,count=18){
  const ranked=premium(items),limit=Math.min(ranked.length,Math.max(0,Math.floor(count)));
  // Reserve up to one third for each status when stock allows; use all remaining slots
  // for the highest-priced items. Then display the chosen items in price order.
  const quota=Math.min(Math.floor(limit/2),Math.ceil(limit/3));
  const chosen=new Set([...ranked.filter(live).slice(0,quota),...ranked.filter(archived).slice(0,quota)].map(p=>p.id));
  for(const p of ranked){if(chosen.size>=limit)break;chosen.add(p.id)}
  return ranked.filter(p=>chosen.has(p.id));
}
function catalogRoute(hash){if(hash==='sold'||hash==='available')return 'shop';return ['home','shop','fitting','about','policy','contact'].includes(hash)?hash:'home'}
const api={featuredProducts,premiumCount:items=>premium(items).length,catalogRoute};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.BenlyCatalog=api;
})(typeof window!=='undefined'?window:globalThis);
