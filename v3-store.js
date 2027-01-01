'use strict';
let refreshing=false,submitting=false,stockBusy=false;
async function refreshCatalog(){if(refreshing)return;refreshing=true;try{const r=await fetch('/api/products',{cache:'no-store'});if(!r.ok)throw Error('catalog');const rows=await r.json();if(!Array.isArray(rows))throw Error('catalog');inventory=rows.filter(p=>p&&typeof p.id==='string'&&['available','sold','reserved'].includes(p.status));catalogReady=true;save();render();$('catalogNotice').hidden=true;if($('cart').open)renderCart();if($('wishlist').open)renderWish();if($('detail').open&&detailId)detail(detailId)}catch{$('catalogNotice').hidden=false;$('catalogNotice').textContent='Chưa tải được sản phẩm. Vui lòng thử lại.';if(!catalogReady)$('homeProducts').innerHTML=empty('Chưa tải được sản phẩm. Vui lòng thử lại.',true)}finally{refreshing=false}}
async function refreshStock(){if(stockBusy||refreshing||!catalogReady)return;stockBusy=true;try{
 const r=await fetch('/api/stock',{cache:'no-store'});if(!r.ok)return;const d=await r.json();const t=Date.parse(d.server_time);if(Number.isFinite(t))serverOffset=t-Date.now();
 const map=new Map(d.items.map(p=>[p.id,p]));let changed=false,full=false;
 for(const p of inventory){const latest=map.get(p.id);if(latest){map.delete(p.id);if(p.status!==latest.status||p.reserve_until!==latest.reserve_until){p.status=latest.status;p.sold=false;p.reserve_until=latest.reserve_until;changed=true}}else if(isShopStock(p))full=true}
 if(map.size||full){await refreshCatalog();return}
 if(changed){save();render();if($('cart').open)renderCart();if($('wishlist').open)renderWish();if($('detail').open&&detailId)detail(detailId)}updateCountdowns()
 }catch{/* Keep the last server state; never reopen a product locally. */}finally{stockBusy=false}}
refreshCatalog().then(refreshStock);setInterval(refreshCatalog,60000);setInterval(refreshStock,3000);setInterval(updateCountdowns,1000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshStock()});
