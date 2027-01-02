const assert=require('node:assert/strict');
const {featuredProducts,premiumCount,catalogRoute,sortCatalog}=require('../assets/catalog-v48.js');
const items=[
{id:'s1',status:'sold',sold:true,price:2000000},{id:'a1',status:'available',sold:false,price:1000000},
{id:'s2',status:'sold',sold:true,price:1500000},{id:'a2',status:'available',sold:false,price:400000},
{id:'s3',status:'sold',sold:true,price:900000},{id:'s4',status:'sold',sold:true,price:800000},
{id:'s5',status:'sold',sold:true,price:700000},{id:'cheap',status:'available',price:300000},
{id:'hidden',status:'hidden',price:9000000},{id:'unknown',status:'sold',price:null},
{id:'a1',status:'available',price:1000000}];
const ranked=featuredProducts(items,6);
assert.equal(ranked.length,6);
assert.equal(ranked[0].id,'s1');
assert.equal(ranked[ranked.length-1].id,'a2');
assert.equal(ranked.filter(p=>p.status==='available').length,2);
assert.deepEqual(ranked.map(p=>p.price),ranked.map(p=>p.price).sort((a,b)=>b-a));
assert(!ranked.some(p=>['cheap','hidden','unknown'].includes(p.id)));
assert.equal(premiumCount(items),7);
assert.equal(featuredProducts(items,100).length,7);
assert.deepEqual(featuredProducts([],18),[]);
assert.equal(catalogRoute('sold'),'shop');
assert.equal(catalogRoute('available'),'shop');
assert.equal(catalogRoute('fitting'),'fitting');
console.log('BENLY V4.8 catalog ranking and former archive route: PASS');

const recentSales=[
 {id:'archive-1',status:'sold',sold:true,price:180000},
 {id:'available',status:'available',sold:false,price:140000},
 {id:'paid-before',status:'sold',sold:true,price:500000,sold_at:'2027-01-01T08:00:00Z'},
 {id:'archive-2',status:'sold',sold:true,price:100000},
 {id:'paid-now',status:'sold',sold:true,price:105000,sold_at:'2027-01-02T08:00:00Z'},
 {id:'reserved',status:'reserved',sold:false,price:170000}
];
const sold=recentSales.filter(p=>p.sold);
for(const sort of ['', 'newest'])assert.deepEqual(sortCatalog(sold,sort,'sold').map(p=>p.id),['paid-now','paid-before','archive-1','archive-2']);
assert.deepEqual(sortCatalog(recentSales,'','all').map(p=>p.id),['available','reserved','paid-now','paid-before','archive-1','archive-2']);
assert.deepEqual(sortCatalog(sold,'asc','sold').map(p=>p.id),['archive-2','paid-now','archive-1','paid-before']);
assert.equal(recentSales[0].id,'archive-1','sort does not mutate source');
console.log('BENLY V5.0.2 recent confirmed sales first, original archive and price sorting preserved: PASS');
