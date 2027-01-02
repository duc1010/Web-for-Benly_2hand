// Isolated interaction regression: no network, database or real payments.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const root=path.join(__dirname,'..'),html=fs.readFileSync(path.join(root,'index.html'),'utf8');
class Node {
 constructor(tag='div'){this.tagName=tag;this.value='';this.children=[];this.textContent='';this.hidden=false;this.disabled=false;this.open=false;this.events={};this.dataset={};this.options=[{},{}]}
 append(...els){for(const el of els)el.parentNode=this;this.children.push(...els)}
 replaceChildren(...els){for(const el of els)el.parentNode=this;this.children=els;this.textContent='';if(els.some(x=>x.selected))this.value=els.find(x=>x.selected).value;else if(els[0]?.value!==undefined)this.value=els[0].value;else this.value=''}
 addEventListener(type,fn){(this.events[type]??=[]).push(fn)}
 close(){this.open=false;for(const fn of this.events.close||[])fn({})}
 showModal(){this.open=true}
 click(){if(this.disabled)return;const results=[this.onclick?.(),...(this.events.click||[]).map(fn=>fn({}))];return Promise.all(results)}
 focus(){}
 setAttribute(){}
 querySelectorAll(sel){const out=[];const visit=node=>{for(const el of node.children){if(sel&&sel.startsWith('.')&&(el.className||'').split(' ').includes(sel.slice(1).split('[')[0])&&(!sel.includes('[open]')||el.open))out.push(el);visit(el)}};visit(this);return out}
 querySelector(sel){return this.querySelectorAll(sel)[0]||null}
 closest(sel){return (this.className||'').split(' ').includes(sel.slice(1))?this:this.parentNode?.closest(sel)}
 scrollIntoView(){}
}
const nodes=new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],new Node()]));
const $=id=>{assert(nodes.has(id),'Missing id: '+id);return nodes.get(id)};
$('resetForm').hidden=true;$('paymentMethod').value='qr';
const closeButton=new Node();
let profile={name:'Test',email:'test@example.test',email_verified:false,email_required:false,mail_enabled:false,address:{recipient:'A Test',phone:'0901234567',province_id:'1',province_name:'Đồng Nai',ward_code:'101',ward_name:'Biên Hòa',street:'12 Đường thử'}};
const second={recipient:'B Test',phone:'0901234568',province_id:'2',province_name:'Hồ Chí Minh',ward_code:'201',ward_name:'Gò Vấp',street:'32 Đường thử'};
const initial={...profile.address};
let fail=false,login=true,customerOrders=[];
const calls=[];
async function fetch(url,opts={}){
 const endpoint=url.replace('/api/v4','');calls.push([opts.method,endpoint]);let status=200,result;
 if(endpoint==='/me'){result=profile;if(!login){status=401;result={detail:'Vui lòng đăng nhập'}}}
 else if(endpoint==='/login'){login=true;result={ok:true}}
 else if(endpoint==='/payment-options')result={qr:true,wallet:false,balance:0,pilot:true};
 else if(endpoint==='/orders')result=customerOrders;
 else if(endpoint==='/address-book')result=profile.address?[{id:'a1',...profile.address,selected:true},{id:'a2',...second,selected:false}]:[];
 else if(endpoint==='/addresses/provinces')result=[{id:'1',name:'Đồng Nai'},{id:'2',name:'Hồ Chí Minh'}];
 else if(endpoint==='/addresses/wards?province_id=1')result=[{id:'101',name:'Biên Hòa'}];
 else if(endpoint==='/addresses/wards?province_id=2')result=[{id:'201',name:'Gò Vấp'}];
 else if(endpoint==='/address'){
   if(fail){status=503;result={detail:'Không thể lưu địa chỉ'}}
   else{profile={...profile,address:{...profile.address,...JSON.parse(opts.body)}};result={ok:true}}
 }else if(endpoint==='/address-book/a2/select'){profile={...profile,address:{...second}};result={ok:true}}
 else if(endpoint==='/quote'){const shipping_fee=profile.address.province_id==='2'?30000:20000;result={subtotal:100000,shipping_fee,amount:100000+shipping_fee}}
 else throw Error('Unexpected API call: '+endpoint);
 return {status,ok:status===200,json:async()=>structuredClone(result)}
}
const context={console,$,fetch,URLSearchParams,location:{search:'',hash:'',pathname:'/'},history:{replaceState(){}},setInterval(){},inventory:[{id:'p1',status:'available',price:100000}],cart:['p1'],isAvailable:p=>p.status==='available',submitting:false,money:n=>String(n),renderCart(){},openDialog:id=>$(id).showModal(),localImage:v=>typeof v==='string'&&/^\/media\/[a-zA-Z0-9_.-]+$/.test(v)&&!v.includes('..')?v:'',document:{createElement:tag=>new Node(tag),querySelector:()=>closeButton,querySelectorAll:()=>[]},Option:class{constructor(text,value,defaultSelected=false,selected=false){Object.assign(this,{text,value,defaultSelected,selected})}}};
$('cartBtn').onclick=()=>{$('cartMessage').textContent='';$('cart').showModal()};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(root,'assets/v4-account.js'),'utf8'),context);
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const invoke=code=>vm.runInContext(code,context);
const submit=()=> $('addressForm').onsubmit({preventDefault(){}});
(async()=>{
 await settle();await $('accountBtn').click();
 assert.equal($('addressEditor').hidden,true);
 assert.equal($('addressSummary').hidden,false);
 assert(!calls.some(([,p])=>p==='/addresses/provinces'),'Viewing saved address must not call GHN master API');
 await $('editAddress').click();assert.equal($('addressEditor').hidden,false);assert.equal($('accountOrdersPanel').hidden,true);
 $('street').value='45 Đường cập nhật';fail=true;await submit();
 assert.equal($('addressEditor').hidden,false);assert.equal($('street').value,'45 Đường cập nhật');assert.match($('accountStatus').textContent,/Không thể lưu/);
 fail=false;await submit();assert.equal($('addressEditor').hidden,true);assert.match($('savedAddressCard').children[1].textContent,/45 Đường cập nhật/);
 $('account').close();await $('cartBtn').click();await settle();
 assert.equal($('quoteTotal').textContent,'120000');assert.equal($('checkout').disabled,false);
 await $('checkoutAddress').children.at(-1).onclick();
 assert.equal($('cart').open,false);assert.equal($('account').open,true);assert.equal($('accountTitle').textContent,'Địa chỉ giao hàng');
 $('savedAddress').value='a2';await $('useSavedAddress').click();await settle();
 assert.equal($('account').open,false);assert.equal($('cart').open,true);assert.match($('checkoutAddress').children[1].textContent,/32 Đường thử/);
 assert.equal($('quoteTotal').textContent,'130000');assert.equal($('checkout').disabled,false);
 await $('checkoutAddress').children.at(-1).onclick();$('street').value='Bỏ sửa';await $('addressCancel').click();await settle();
 assert.equal($('cart').open,true);assert.equal(profile.address.street,second.street);
 await $('checkoutAddress').children.at(-1).onclick();$('account').close();await settle();assert.equal($('cart').open,true);
 // New account without a saved address: login enters address editor and saving resumes checkout.
 $('cart').close();login=false;profile={...profile,address:null};
 await $('cartBtn').click();await settle();
 assert.equal($('checkout').textContent,'Đăng nhập để mua hàng');
 await $('checkoutAddress').children.at(-1).onclick();assert.equal($('accountForm').hidden,false);
 await $('accountForm').onsubmit({preventDefault(){}});assert.equal($('addressEditor').hidden,false);
 $('recipient').value=initial.recipient;$('phone').value=initial.phone;$('street').value=initial.street;
 $('province').value='1';await $('province').onchange();$('ward').value='101';$('ward').onchange();
 profile={...profile,address:{province_name:'Đồng Nai',ward_name:'Biên Hòa'}};await submit();await settle();
 assert.equal($('cart').open,true);assert.equal($('account').open,false);assert.equal($('checkout').disabled,false);
 assert.equal(invoke('cart.length'),1);assert(!calls.some(([,p])=>p==='/checkout'),'Address flow must never place order');
 console.log('BENLY V5.0.1 address save, retry, saved selection, cancel, login and cart quote: PASS')
 // Completed order: use API thumbnail even when not in the current catalog; hide private address/full ID behind a detail disclosure.
 customerOrders=[{id:'order-1',status:'confirmed',payment_status:'paid',payment_method:'qr',amount:138000,shipping_fee:33000,created_at:'2027-01-02T09:04:00Z',is_pilot:true,address_snapshot:initial,items:[{id:'sold-id',name:'BAGGY JEANS',price:105000,image:'/media/actual-jeans.jpg'}]}];
 await invoke('loadCustomerOrders()');
 const card=$('customerOrders').children[0];
 assert.equal(card.querySelector('.receipt-badge').textContent,'Đã thanh toán');
 assert.equal(card.querySelector('.receipt-thumb').children[0].src,'/media/actual-jeans.jpg');
 assert.equal(card.querySelector('.receipt-total').children[1].textContent,'138000');
 assert.equal(card.querySelector('.receipt-details').open,false);
 assert.equal(card.querySelector('.receipt-id').textContent,'order-1');
 assert.match(card.querySelector('.receipt-fulfilment').textContent,/Không tự gửi hàng/);
 const disclosure=card.querySelector('.receipt-details');disclosure.open=true;
 await invoke('loadCustomerOrders()');assert.equal($('customerOrders').children[0],card,'unchanged polling must not redraw card');
 customerOrders[0].is_pilot=false;customerOrders[0].tracking_code='GHN123';customerOrders[0].shipment_status='delivering';
 await invoke('loadCustomerOrders()');const shipped=$('customerOrders').children[0];assert.equal(shipped.querySelector('.receipt-details').open,true);assert.equal(shipped.querySelector('.receipt-shipping').children[0].textContent,'Đang giao');
 const external=invoke("orderItem({id:'missing',name:'No image',price:1,image:'https://example.invalid/image.jpg'})");
 assert.equal(external.querySelector('.receipt-thumb').children[0].textContent,'Chưa có ảnh');
 console.log('BENLY V5.0.2 compact order images, disclosures, safe image and stable polling: PASS')
})().catch(e=>{console.error(e);process.exitCode=1});
