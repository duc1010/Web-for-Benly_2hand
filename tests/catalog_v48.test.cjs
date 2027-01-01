const assert=require('node:assert/strict');
const {featuredProducts,premiumCount,catalogRoute}=require('../assets/catalog-v48.js');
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
