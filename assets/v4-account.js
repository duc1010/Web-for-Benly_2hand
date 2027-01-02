'use strict';
let customerProfile=null,registerMode=false,paymentOptions=null,cartQuote=null,quoteKey='',quoteSequence=0;
async function v4api(path,method='GET',data){
 const r=await fetch('/api/v4'+path,{method,credentials:'same-origin',cache:'no-store',headers:data?{'Content-Type':'application/json'}:{},body:data?JSON.stringify(data):undefined});
 const result=await r.json();
 if(!r.ok){const error=Error(typeof result.detail==='string'?result.detail:'Không thể thực hiện yêu cầu');error.status=r.status;throw error}
 return result
}
function accountMsg(message){$('accountStatus').textContent=message}
let accountFromCart=false,addressEditing=false,addressBusy=false,editorSequence=0,wardSequence=0,profileSequence=0,cartProfileLoading=false;
function setOptions(id,rows,selected){
 const select=$(id);select.replaceChildren(new Option('Chọn địa chỉ',''),...rows.map(r=>new Option(r.name,r.id)));
 if(selected)select.value=selected
}
async function loadWards(selected){
 const seq=++wardSequence,province=$('province').value;
 setOptions('ward',[]);$('ward').disabled=true;
 if(province){
   const rows=await v4api('/addresses/wards?province_id='+encodeURIComponent(province));
   if(seq!==wardSequence)return;
   setOptions('ward',rows,selected);$('ward').disabled=addressBusy
 }
}
function showAddressCard(container,a){
 container.replaceChildren();
 if(a){
   const label=document.createElement('strong');label.textContent=a.recipient+' · '+a.phone;
   const line=document.createElement('p');line.textContent=[a.street,a.ward_name,a.province_name].join(', ');
   container.append(label,line)
 }else{
   const line=document.createElement('p');line.textContent='Bạn chưa lưu địa chỉ giao hàng.';container.append(line)
 }
}
function renderAccount(){
 const p=customerProfile,editing=!!p&&addressEditing;
 $('accountTitle').textContent=editing?'Địa chỉ giao hàng':p?'Tài khoản BENLY':registerMode?'Đăng ký':'Đăng nhập';
 $('accountForm').hidden=!!p||!$('resetForm').hidden;
 $('profilePanel').hidden=!p||!$('resetForm').hidden;
 $('profileHeader').hidden=editing;
 $('accountOrdersPanel').hidden=editing;
 $('addressHeading').hidden=editing;
 $('addressSummary').hidden=editing;
 $('addressEditor').hidden=!editing;
 if(!p){
   $('customerOrders').replaceChildren();orderRenderKey='';$('profileName').textContent='';$('walletBalance').textContent='';
   $('order_customer').value='';$('order_contact').value='';$('order_address').value='';return
 }
 $('verificationState').textContent=p.email_verified?'Email đã xác thực':p.email_required?'Cần xác thực email để thanh toán':'Email chưa xác thực';
 $('verifyEmail').hidden=p.email_verified||!p.mail_enabled;
 $('profileName').textContent=p.name+' · '+p.email;
 const a=p.address;
 showAddressCard($('savedAddressCard'),a);
 $('editAddress').textContent=a?'Cập nhật địa chỉ':'Thêm địa chỉ giao hàng';
 $('order_customer').value=a?.recipient||'';$('order_contact').value=a?.phone||'';
 $('order_address').value=a?[a.street,a.ward_name,a.province_name].join(', '):''
}
async function refreshProfile(){
 const seq=++profileSequence;
 let p;
 try{p=await v4api('/me')}catch(e){if(e.status!==401)throw e;p=null}
 if(seq!==profileSequence)return customerProfile;
 customerProfile=p;renderAccount();return p
}
function setAddressBusy(busy,loading=false){
 addressBusy=busy&&!loading;
 for(const id of ['recipient','phone','street','province','ward','savedAddress','useSavedAddress','addressSave'])$(id).disabled=busy;
 $('addressCancel').disabled=addressBusy;
 document.querySelector('[data-close="account"]').disabled=addressBusy
}
async function showAddressEditor(){
 if(!customerProfile)return;
 const seq=++editorSequence,a=customerProfile.address;
 addressEditing=true;renderAccount();accountMsg('');
 $('account').scrollTop=0;$('savedAddressLabel').hidden=true;
 $('recipient').value=a?.recipient||customerProfile.name;$('phone').value=a?.phone||'';$('street').value=a?.street||'';
 setOptions('province',[]);setOptions('ward',[]);
 setAddressBusy(true,true);
 // Book and GHN master data are independent. A saved address can still be used if GHN master data is temporarily unavailable.
 try{
   const [book,provinces]=await Promise.allSettled([v4api('/address-book'),v4api('/addresses/provinces')]);
   if(seq!==editorSequence)return;
   if(book.status==='fulfilled'){
     $('savedAddress').replaceChildren(...book.value.map(b=>new Option(b.recipient+' · '+b.street+' · '+b.ward_name,b.id,b.selected,b.selected)));
     $('savedAddressLabel').hidden=!book.value.length
   }
   if(provinces.status==='rejected')throw provinces.reason;
   setOptions('province',provinces.value,a?.province_id);
   await loadWards(a?.ward_code);
 }catch(e){if(seq===editorSequence)accountMsg(e.message+' — Có thể chọn địa chỉ đã lưu hoặc quay lại thử lại.')}
 finally{if(seq===editorSequence){setAddressBusy(false);$('ward').disabled=!$('province').value;$('addressSave').disabled=!$('ward').value}}
}
function returnToCart(message=''){
 accountFromCart=false;addressEditing=false;++editorSequence;++wardSequence;setAddressBusy(false);
 if($('account').open)$('account').close();
 $('cartBtn').click();$('cart').scrollTop=0;
 if(message)$('cartMessage').textContent=message
}
async function openAccount(fromCart=false){
 if(addressBusy)return;
 accountFromCart=fromCart;addressEditing=false;++editorSequence;++wardSequence;setAddressBusy(false);
 if(fromCart&&$('cart').open){++quoteSequence;$('cart').close()}
 $('resetForm').hidden=true;accountMsg('');renderAccount();openDialog('account');$('account').scrollTop=0;
 try{
   await refreshProfile();
   if(!$('account').open)return;
   if(fromCart&&customerProfile)await showAddressEditor();
   else await loadCommerce()
 }catch(e){accountMsg(e.message)}
}
function leaveAddressEditor(){
 addressEditing=false;++editorSequence;++wardSequence;setAddressBusy(false);accountMsg('');
 if(accountFromCart)returnToCart();else{renderAccount();$('account').scrollTop=0;$('editAddress').focus()}
}
async function saveAndUseAddress(path,method,data){
 if(addressBusy)return;
 setAddressBusy(true);accountMsg('Đang lưu địa chỉ…');
 let saved=false;
 try{
   await v4api(path,method,data);saved=true;await refreshProfile();
   if(!customerProfile?.address)throw Error('Không tải được địa chỉ vừa lưu');
   addressEditing=false;++editorSequence;renderAccount();
   if(accountFromCart)returnToCart('Đã cập nhật địa chỉ giao hàng.');
   else{accountMsg('Đã lưu địa chỉ giao hàng.');$('account').scrollTop=0;$('editAddress').focus()}
 }catch(e){accountMsg(saved?'Địa chỉ đã lưu nhưng chưa tải lại được. '+e.message:e.message)}
 finally{setAddressBusy(false);if(addressEditing){$('ward').disabled=!$('province').value;$('addressSave').disabled=!$('ward').value}}
}
$('editAddress').onclick=showAddressEditor;
$('addressCancel').onclick=leaveAddressEditor;
$('useSavedAddress').onclick=()=>{const id=$('savedAddress').value;if(id)return saveAndUseAddress('/address-book/'+encodeURIComponent(id)+'/select','POST')};
$('account').addEventListener('cancel',e=>{if(addressBusy){e.preventDefault();return}if(accountFromCart){e.preventDefault();returnToCart()}});
$('account').addEventListener('close',()=>{if($('account').open)return;if(accountFromCart)returnToCart();addressEditing=false;++editorSequence;++wardSequence;setAddressBusy(false)});
$('registerToggle').onclick=()=>{registerMode=!registerMode;$('accountTitle').textContent=registerMode?'Tạo tài khoản':'Đăng nhập';$('accountNameLabel').hidden=!registerMode;$('accountName').required=registerMode;$('accountPassword').autocomplete=registerMode?'new-password':'current-password';$('loginSubmit').textContent=registerMode?'Đăng ký':'Đăng nhập';$('registerToggle').textContent=registerMode?'Đã có tài khoản':'Tạo tài khoản'};
$('accountForm').onsubmit=async e=>{
 e.preventDefault();$('loginSubmit').disabled=true;
 try{
   await v4api(registerMode?'/register':'/login','POST',{email:$('accountEmail').value,password:$('accountPassword').value,name:$('accountName').value});
   $('accountPassword').value='';await refreshProfile();
   if(accountFromCart&&customerProfile){
     if(customerProfile.address)returnToCart('Đã đăng nhập. Kiểm tra địa chỉ và phí vận chuyển.');
     else await showAddressEditor()
   }else{accountMsg('Đã đăng nhập');await loadCommerce()}
 }catch(e){accountMsg(e.message)}finally{$('loginSubmit').disabled=false}
};
$('signOut').onclick=async()=>{try{await v4api('/logout','POST');accountMsg('Đã đăng xuất');paymentOptions=null;await refreshProfile()}catch(e){accountMsg(e.message)}};
$('province').onchange=async()=>{
 $('addressSave').disabled=true;
 try{await loadWards();accountMsg('')}catch(e){accountMsg(e.message)}
};
$('ward').onchange=()=>$('addressSave').disabled=addressBusy||!$('ward').value;
$('addressForm').onsubmit=e=>{
 e.preventDefault();
 return saveAndUseAddress('/address','PUT',{recipient:$('recipient').value,phone:$('phone').value,province_id:$('province').value,ward_code:$('ward').value,street:$('street').value})
};
refreshProfile().catch(()=>{});
const paymentLabels={unpaid:'Chưa thanh toán',paid:'Đã thanh toán',expired:'Hết hạn thanh toán',review:'Đang đối soát — liên hệ BENLY nếu đã chuyển tiền',refunded:'Đã hoàn tiền'};
const shippingLabels={created:'Đã tạo vận đơn',ready_to_pick:'Chờ lấy hàng',picking:'Đang lấy hàng',picked:'Đã lấy hàng',storing:'Đang ở kho',transporting:'Đang vận chuyển',sorting:'Đang phân loại',delivering:'Đang giao',delivered:'Đã giao',delivery_fail:'Giao chưa thành công',waiting_to_return:'Chờ hoàn',return:'Đang hoàn',returned:'Đã hoàn hàng',cancel:'Vận đơn đã hủy',lost:'Cần hỗ trợ — thất lạc',damage:'Cần hỗ trợ — hư hỏng',retry_required:'Đang xử lý vận đơn'};
let highlightedOrder=new URLSearchParams(location.search).get('payment'),ordersBusy=false,orderRenderKey='';
function ownCountdown(deadline){const n=remainingSeconds(deadline);return n?'Còn '+Math.floor(n/60)+':'+String(n%60).padStart(2,'0')+' để thanh toán':'Đang kiểm tra kết quả thanh toán'}
function orderElement(tag,cls='',text){
 const node=document.createElement(tag);if(cls)node.className=cls;if(text!==undefined)node.textContent=text;return node
}
function orderDate(value){
 const d=new Date(value);if(!Number.isFinite(d.getTime()))return '';
 return d.toLocaleDateString('vi-VN',{year:'numeric',month:'2-digit',day:'2-digit',timeZone:'Asia/Ho_Chi_Minh'})+' · '+d.toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'Asia/Ho_Chi_Minh'})
}
function orderLine(label,value,cls=''){
 const row=orderElement('div','receipt-line '+cls);row.append(orderElement('span','',label),orderElement('strong','',value));return row
}
function orderItem(i){
 const row=orderElement('li','receipt-item'),thumb=orderElement('div','receipt-thumb');
 // API supplies the actual local product image, including older sold/hidden items.
 // Fall back to the already-loaded catalog for compatibility during rolling updates.
 const p=inventory.find(p=>p.id===i.id);
 const src=localImage(i.image)||localImage(p?.image)||(p?.images||[]).map(localImage).find(Boolean);
 if(src){const img=orderElement('img');img.src=src;img.alt=i.name||'Sản phẩm BENLY';img.loading='lazy';img.addEventListener('error',()=>thumb.replaceChildren(orderElement('span','image-placeholder','Chưa có ảnh')));thumb.append(img)}
 else thumb.append(orderElement('span','image-placeholder','Chưa có ảnh'));
 const info=orderElement('div','receipt-item-info');info.append(orderElement('strong','',i.name||'Sản phẩm BENLY'),orderElement('span','',money(i.price)));
 row.append(thumb,info);return row
}
function orderNode(o,showDetails=false){
 const card=orderElement('article','customer-order');card.dataset.orderId=o.id;
 const status=o.payment_status,items=o.items||[];
 const header=orderElement('header','receipt-header');
 const stateText=paymentLabels[status]||(o.status==='cancelled'?'Đã hủy':'Đang xử lý');
 const badge=orderElement('span','receipt-badge',stateText);badge.dataset.status=status||'unknown';
 header.append(badge,orderElement('time','receipt-date',orderDate(o.created_at)));card.append(header);
 const list=orderElement('ul','receipt-items');for(const i of items.slice(0,2))list.append(orderItem(i));card.append(list);
 if(items.length>2){
   const more=orderElement('details','receipt-more');more.append(orderElement('summary','', 'Xem thêm '+(items.length-2)+' sản phẩm'));
   const remaining=orderElement('ul','receipt-items');for(const i of items.slice(2))remaining.append(orderItem(i));more.append(remaining);card.append(more)
 }
 const totals=orderElement('div','receipt-totals');totals.append(orderLine('Phí vận chuyển',money(o.shipping_fee||0)),orderLine('Tổng thanh toán',o.amount==null?'Chưa xác định':money(o.amount),'receipt-total'));card.append(totals);
 if(o.tracking_code){
   const tracking=orderElement('div','receipt-shipping');
   tracking.append(orderElement('strong','',shippingLabels[o.shipment_status]||'Đang cập nhật vận chuyển'),orderElement('p','','GHN · '+o.tracking_code));
   const link=orderElement('a','','Theo dõi vận đơn');link.href='https://donhang.ghn.vn/?order_code='+encodeURIComponent(o.tracking_code);link.target='_blank';link.rel='noopener noreferrer';tracking.append(link);card.append(tracking)
 }else if(status==='paid'){
   card.append(orderElement('p','receipt-fulfilment',o.is_pilot?'Đơn thử nghiệm · Không tự gửi hàng':o.packed_at?'Đã đóng gói · Chờ vận đơn':'Đang chuẩn bị đơn hàng'))
 }
 if(o.status==='pending'&&o.payment_method==='qr'){
   if(o.reserve_until){const timer=orderElement('p','receipt-fulfilment',ownCountdown(o.reserve_until));timer.dataset.ownReservation=o.reserve_until;card.append(timer)}
   const actions=orderElement('div','order-actions');
   if(status==='unpaid'&&remainingSeconds(o.reserve_until)>0){
     const b=orderElement('button','primary','Tiếp tục thanh toán');b.type='button';b.dataset.payDeadline=o.reserve_until;
     b.onclick=async()=>{b.disabled=true;try{const d=await v4api('/orders/'+o.id+'/pay','POST');location.assign(d.checkout_url)}catch(e){accountMsg(e.message);b.disabled=false}};actions.append(b)
   }
   const cancel=orderElement('button','','Hủy phiên thanh toán');cancel.type='button';
   cancel.onclick=async()=>{if(!confirm('Hủy phiên thanh toán? Hàng chỉ mở bán lại khi payOS xác nhận chưa nhận tiền.'))return;cancel.disabled=true;try{await v4api('/orders/'+o.id+'/cancel','POST');await loadCustomerOrders();await refreshStock()}catch(e){accountMsg(e.message)}finally{cancel.disabled=false}};actions.append(cancel);card.append(actions)
 }
 const details=orderElement('details','receipt-details');details.dataset.orderId=o.id;details.open=showDetails;
 details.append(orderElement('summary','','Chi tiết đơn hàng'));
 const body=orderElement('div','receipt-detail-body');
 body.append(orderElement('strong','','Mã đơn hàng'),orderElement('p','receipt-id',o.id));
 if(o.address_snapshot){const a=o.address_snapshot;body.append(orderElement('strong','','Địa chỉ nhận hàng'),orderElement('p','',[a.recipient,a.phone].filter(Boolean).join(' · ')),orderElement('p','',[a.street,a.ward_name,a.province_name].filter(Boolean).join(', ')))}
 details.append(body);card.append(details);return card
}
async function loadCustomerOrders(){
 if(ordersBusy||!customerProfile)return;ordersBusy=true;const email=customerProfile.email;
 try{
   const orders=await v4api('/orders');if(customerProfile?.email!==email)return;
   // Avoid replacing the cards on every six-second poll, losing focus or disclosure state.
   const key=JSON.stringify([email,orders]);if(key===orderRenderKey)return;
   const openIds=new Set([...$('customerOrders').querySelectorAll('.receipt-details[open]')].map(el=>el.dataset.orderId));
   const openMoreIds=new Set([...$('customerOrders').querySelectorAll('.receipt-more[open]')].map(el=>el.closest('.customer-order').dataset.orderId));
   let target=null;
   $('customerOrders').replaceChildren(...orders.map(o=>{
     const node=orderNode(o,openIds.has(o.id));const more=node.querySelector('.receipt-more');if(more&&openMoreIds.has(o.id))more.open=true;
     if(o.id===highlightedOrder)target=node;return node
   }));
   if(!orders.length)$('customerOrders').textContent='Bạn chưa có đơn hàng.';
   orderRenderKey=key;
   if(target&&$('account').open){highlightedOrder=null;target.scrollIntoView({block:'nearest'})}
 }finally{ordersBusy=false}
}
async function loadCommerce(){paymentOptions=null;if(!customerProfile)return;try{const opts=await v4api('/payment-options');paymentOptions=opts;$('paymentMethod').options[0].disabled=!opts.qr;$('paymentMethod').options[1].disabled=!opts.wallet;$('paymentMethod').options[1].hidden=!opts.wallet;if(!opts.wallet)$('paymentMethod').value='qr';$('walletBalance').hidden=!opts.wallet;$('walletBalance').textContent='Số dư: '+money(opts.balance);$('topupForm').hidden=!opts.wallet;await loadCustomerOrders()}catch(e){accountMsg(e.message)}}
setInterval(()=>{document.querySelectorAll('[data-own-reservation]').forEach(el=>el.textContent=ownCountdown(el.dataset.ownReservation));document.querySelectorAll('[data-pay-deadline]').forEach(el=>{if(!remainingSeconds(el.dataset.payDeadline))el.hidden=true})},1000);
setInterval(()=>{if($('account').open&&customerProfile)loadCustomerOrders().catch(()=>{})},6000);
$('accountBtn').onclick=()=>openAccount();$('cartBtn').addEventListener('click',()=>{
 const seq=++quoteSequence;cartProfileLoading=true;
 $('checkout').disabled=true;cartQuote=null;quoteKey='';$('quoteSummary').hidden=true;
 $('paymentNotice').textContent='Đang tải địa chỉ giao hàng…';$('checkoutAddress').replaceChildren();
 refreshProfile().then(()=>{if(seq===quoteSequence&&$('cart').open){cartProfileLoading=false;return refreshCheckout()}}).catch(e=>{if(seq===quoteSequence){$('paymentNotice').textContent=e.message;$('checkout').disabled=true}}).finally(()=>{if(seq===quoteSequence)cartProfileLoading=false})
});$('topupForm').onsubmit=async e=>{e.preventDefault();try{const d=await v4api('/topup','POST',{amount:Number($('topupAmount').value)});location.assign(d.checkout_url)}catch(e){accountMsg(e.message)}};

$('passwordToggle').onclick=()=>{const input=$('accountPassword'),show=input.type==='password';input.type=show?'text':'password';$('passwordToggle').textContent=show?'Ẩn':'Hiện';$('passwordToggle').setAttribute('aria-label',show?'Ẩn mật khẩu':'Hiện mật khẩu')};
function cartIdentity(){return JSON.stringify([customerProfile?.address,cart.slice().sort().map(id=>[id,inventory.find(p=>p.id===id)?.status,inventory.find(p=>p.id===id)?.price])])}
let checkoutAttempt=null;
function updatePayButton(){const method=$('paymentMethod').value;const ready=method==='qr'?paymentOptions?.qr:paymentOptions?.wallet;$('checkout').textContent=!customerProfile?.address?(customerProfile?'Thêm địa chỉ giao hàng':'Đăng nhập để mua hàng'):method==='wallet'?'Thanh toán bằng số dư':'Thanh toán toàn bộ bằng QR';$('checkout').disabled=cartProfileLoading||submitting||!cart.length||(customerProfile?.email_required&&!customerProfile.email_verified)||cart.some(id=>!inventory.some(p=>p.id===id&&isAvailable(p)))||!!customerProfile?.address&&(!ready||!cartQuote||quoteKey!==cartIdentity());}
async function refreshCheckout(){const seq=++quoteSequence;cartQuote=null;quoteKey='';$('quoteSummary').hidden=true;const a=customerProfile?.address;$('checkoutAddress').replaceChildren();if(a){const label=document.createElement('strong');label.textContent=a.recipient+' · '+a.phone;const line=document.createElement('p');line.textContent=[a.street,a.ward_name,a.province_name].join(', ');$('checkoutAddress').append(label,line)}else{const line=document.createElement('p');line.textContent='Đăng nhập và lưu địa chỉ để tính phí vận chuyển.';$('checkoutAddress').append(line)}const edit=document.createElement('button');edit.type='button';edit.textContent=a?'Đổi địa chỉ':customerProfile?'Thêm địa chỉ giao hàng':'Đăng nhập / Đăng ký';edit.onclick=()=>openAccount(true);$('checkoutAddress').append(edit);
if(customerProfile?.email_required&&!customerProfile.email_verified){$('paymentNotice').textContent='Xác thực email trong Tài khoản trước khi thanh toán.';updatePayButton();return}if(!a){$('paymentNotice').textContent='Chỉ thanh toán trước, không thu hộ khi giao.';updatePayButton();return}
$('checkout').disabled=true;$('paymentNotice').textContent='Đang kiểm tra thanh toán…';if(!cart.length){$('paymentNotice').textContent='Giỏ hàng trống.';return}try{await loadCommerce();if(seq!==quoteSequence)return;const opts=paymentOptions;$('paymentNotice').textContent=opts?.qr?(opts.pilot?'Thử nghiệm riêng — thanh toán có thể là tiền thật, chưa tự gửi hàng.':'Thanh toán toàn bộ tiền hàng và phí giao hàng qua payOS.'):opts?.wallet?'Thanh toán trước bằng số dư BENLY.':'QR thanh toán chưa được kích hoạt. Chưa thể mua hàng.';const key=cartIdentity();const q=await v4api('/quote','POST',{product_ids:[...cart]});if(seq!==quoteSequence||key!==cartIdentity())return;cartQuote=q;quoteKey=key;$('quoteSubtotal').textContent=money(q.subtotal);$('quoteFee').textContent=money(q.shipping_fee);$('quoteTotal').textContent=money(q.amount);$('quoteSummary').hidden=false;$('shippingNotice').textContent='Sản phẩm được giữ 2 phút từ lúc tạo đơn. Hãy quét QR và thanh toán trong thời gian này.'}catch(e){if(seq===quoteSequence)$('paymentNotice').textContent=e.message}finally{if(seq===quoteSequence)updatePayButton()}}
$('paymentMethod').onchange=updatePayButton;
const baseRenderCart=renderCart;renderCart=function(){baseRenderCart();if($('cart').open){if(cartProfileLoading){$('checkout').disabled=true;return}if(quoteKey!==cartIdentity()&&!submitting)refreshCheckout().catch(()=>{});else updatePayButton()}};
$('orderForm').onsubmit=async e=>{e.preventDefault();if(cartProfileLoading||submitting||!cart.length)return;if(!customerProfile?.address){await openAccount(true);return}if(cart.some(id=>!inventory.some(p=>p.id===id&&isAvailable(p)))){$('cartMessage').textContent='Có sản phẩm đang được người khác thanh toán.';return}if(!cartQuote||quoteKey!==cartIdentity()){await refreshCheckout();return}const method=$('paymentMethod').value;if(!(method==='qr'?paymentOptions?.qr:paymentOptions?.wallet))return;submitting=true;updatePayButton();$('cartMessage').textContent='Đang tạo đơn thanh toán…';try{const key=JSON.stringify([cartIdentity(),method,cartQuote.amount]);if(!checkoutAttempt||checkoutAttempt.key!==key)checkoutAttempt={key,id:crypto.randomUUID()};const d=await v4api('/checkout','POST',{product_ids:[...cart],method,request_id:checkoutAttempt.id,expected_amount:cartQuote.amount});checkoutAttempt=null;cart=[];save();await refreshCatalog();$('cartMessage').textContent='Mã đơn '+d.id+' · Tổng '+money(d.amount);if(d.checkout_url)location.assign(d.checkout_url);else{highlightedOrder=d.id;$('cart').close();$('accountBtn').click()}}catch(e){$('cartMessage').textContent=e.message;await refreshStock();await refreshCatalog();$('cartMessage').textContent=e.message+' · Kiểm tra đơn hàng trong Tài khoản nếu đã tạo đơn.'}finally{submitting=false;if($('cart').open)await refreshCheckout()}};

let resetToken=null;
function resetMode(token=null){resetToken=token;$('resetForm').hidden=false;$('accountForm').hidden=true;$('profilePanel').hidden=true;$('accountTitle').textContent='Đặt lại mật khẩu';$('resetPasswordLabel').hidden=!token;$('resetPassword').required=!!token;$('resetEmail').required=!token;$('resetEmail').parentElement.hidden=!!token;$('resetSubmit').textContent=token?'Đổi mật khẩu':'Gửi liên kết';$('resetEmail').value=$('accountEmail').value}
$('forgotPassword').onclick=()=>resetMode();
$('resetBack').onclick=()=>{$('resetForm').hidden=true;resetToken=null;refreshProfile().catch(e=>accountMsg(e.message))};
$('verifyEmail').onclick=async()=>{try{await v4api('/account/verify/request','POST');accountMsg('Đã xếp hàng gửi email xác thực. Kiểm tra hộp thư trong ít phút.')}catch(e){accountMsg(e.message)}};
$('resetForm').onsubmit=async e=>{e.preventDefault();$('resetSubmit').disabled=true;try{if(resetToken){await v4api('/account/reset','POST',{token:resetToken,password:$('resetPassword').value});$('resetPassword').value='';$('resetForm').hidden=true;resetToken=null;await refreshProfile();accountMsg('Đã đổi mật khẩu. Hãy đăng nhập lại.')}else{await v4api('/account/reset/request','POST',{email:$('resetEmail').value});accountMsg('Nếu email đã đăng ký, BENLY sẽ gửi liên kết đặt lại mật khẩu.')}}catch(e){accountMsg(e.message)}finally{$('resetSubmit').disabled=false}};
(async()=>{const hash=location.hash;const m=hash.match(/^#(verify|reset)-email=([A-Za-z0-9_-]+)$/);if(m){history.replaceState(null,'',location.pathname+'#home');openDialog('account');if(m[1]==='reset')resetMode(m[2]);else{try{await v4api('/account/verify','POST',{token:m[2]});await refreshProfile();accountMsg('Xác thực email thành công.')}catch(e){accountMsg(e.message)}}}else if(highlightedOrder){history.replaceState(null,'',location.pathname+'#home');openDialog('account');await refreshProfile();if(customerProfile)await loadCommerce();else accountMsg('Đăng nhập để kiểm tra trạng thái thanh toán của đơn hàng.')}})().catch(e=>accountMsg(e.message));
