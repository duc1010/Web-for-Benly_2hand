// DOM harness for storefront logic (not a browser layout test).
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const root=path.join(__dirname,'..');
const markup=fs.readFileSync(path.join(root,'index.html'),'utf8');
const nodes=new Map([...markup.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],makeNode()]));
function makeNode(){return {value:'',innerHTML:'',textContent:'',hidden:false,disabled:false,dataset:{},classList:{toggle(){},contains(){return false},add(){},remove(){}},setAttribute(k,v){this[k]=v},removeAttribute(k){delete this[k]},addEventListener(){},focus(){}}}
assert(!markup.includes('href="#sold"'));
nodes.get('filterPanel').hidden=true;
const context={console,Intl,JSON,Math,Set,Number,URL,localStorage:{getItem(){return null},setItem(){}},document:{getElementById(id){assert(nodes.has(id),'Missing HTML node '+id);return nodes.get(id)},querySelectorAll(){return []},querySelector(q){return q==='.filter-panel'?nodes.get('filterPanel'):null},body:makeNode(),addEventListener(){}},location:{hash:'#sold'},history:{replaceState(_a,_b,hash){context.location.hash=hash}},matchMedia(){return {matches:false,addEventListener(){}}},addEventListener(){},scrollTo(){},requestAnimationFrame(fn){fn()}};
context.window=context;vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root,'assets/catalog-v48.js'),'utf8'),context);
vm.runInContext(fs.readFileSync(path.join(root,'app.js'),'utf8'),context);
assert.equal(context.location.hash,'#shop');
assert.equal(nodes.get('filterPanel').hidden,true);
const sample=Array.from({length:40},(_,i)=>({id:'id'+i,name:'P'+i,status:i%2?'sold':'available',sold:!!(i%2),price:350000+i*10000,image:'/media/p.jpg',measurements:{waist_circumference_cm:'80'}}));
context.fixture=sample;vm.runInContext('inventory=fixture;catalogReady=true;render()',context);
assert.equal((nodes.get('homeProducts').innerHTML.match(/class="product"/g)||[]).length,18);
assert(nodes.get('homeProducts').innerHTML.includes('stock-tag sold'));
assert(!nodes.get('products').innerHTML.includes('stock-tag sold'));
assert.equal(nodes.get('resultCount').textContent,'20 sản phẩm');
nodes.get('featuredMore').onclick();
assert.equal((nodes.get('homeProducts').innerHTML.match(/class="product"/g)||[]).length,30);
nodes.get('filterToggle').onclick();assert.equal(nodes.get('filterPanel').hidden,false);
nodes.get('filterDone').onclick();assert.equal(nodes.get('filterPanel').hidden,true);
nodes.get('priceMin').value='650000';vm.runInContext('render()',context);
assert.equal(nodes.get('resultCount').textContent,'5 sản phẩm');
assert.equal(nodes.get('filterBadge').textContent,1);
console.log('BENLY V4.8 storefront DOM harness: PASS');
