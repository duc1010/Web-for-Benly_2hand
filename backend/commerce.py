import os, re, secrets, hashlib, hmac
from uuid import uuid4
from urllib.parse import urlsplit
import httpx
from fastapi import APIRouter, HTTPException, Request, Response, Depends
from pydantic import BaseModel, Field
from backend.db import connect

router=APIRouter(prefix="/api/v4")
COOKIE="benly_session"
def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def password_hash(password,salt): return hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),600000).hex()
def same_origin(request:Request):
    origin=request.headers.get("origin")
    allowed=os.getenv("BENLY_PUBLIC_URL","").rstrip("/") or str(request.base_url).rstrip("/")
    if origin and origin != allowed: raise HTTPException(403,"Origin không hợp lệ")
    if request.headers.get("sec-fetch-site") == "cross-site": raise HTTPException(403,"Origin không hợp lệ")
def account(request:Request):
    token=request.cookies.get(COOKIE,"")
    if not token: raise HTTPException(401,"Vui lòng đăng nhập")
    with connect() as c:
        row=c.execute("SELECT a.id,a.email,a.name FROM customer_accounts a JOIN customer_sessions s ON s.customer_id=a.id WHERE s.token_hash=%s AND s.expires_at>now()", (digest(token),)).fetchone()
    if not row: raise HTTPException(401,"Phiên đăng nhập đã hết hạn")
    return row
class Credentials(BaseModel):
    email:str=Field(min_length=5,max_length=254)
    password:str=Field(min_length=10,max_length=128)
    name:str=Field(default="",max_length=120)
def email_of(data):
    email=data.email.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): raise HTTPException(422,"Email không hợp lệ")
    return email
def session(c, cid, response):
    token=secrets.token_urlsafe(32)
    c.execute("DELETE FROM customer_sessions WHERE expires_at<=now()")
    c.execute("INSERT INTO customer_sessions(token_hash,customer_id,expires_at) VALUES(%s,%s,now()+interval '7 days')",(digest(token),cid))
    response.set_cookie(COOKIE,token,max_age=604800,httponly=True,secure=os.getenv("BENLY_SECURE_COOKIE","false").lower()=="true",samesite="strict",path="/")
@router.post("/register",dependencies=[Depends(same_origin)])
def register(data:Credentials,response:Response,request:Request):
    auth_limit(request,"register",5)
    email=email_of(data); name=data.name.strip()
    if not name: raise HTTPException(422,"Nhập tên")
    salt=secrets.token_hex(16); hashed=password_hash(data.password,salt); cid=uuid4()
    with connect() as c:
        row=c.execute("INSERT INTO customer_accounts(id,email,name,salt,password_hash) VALUES(%s,%s,%s,%s,%s) ON CONFLICT(email) DO NOTHING RETURNING id",(cid,email,name,salt,hashed)).fetchone()
        if not row: raise HTTPException(409,"Không thể đăng ký email này")
        session(c,cid,response)
    return {"name":name,"email":email}
@router.post("/login",dependencies=[Depends(same_origin)])
def login(data:Credentials,response:Response,request:Request):
    auth_limit(request,"login",15)
    email=email_of(data)
    with connect() as c:
        row=c.execute("SELECT * FROM customer_accounts WHERE email=%s",(email,)).fetchone()
        candidate=password_hash(data.password,row["salt"] if row else "00"*16)
        if not row or not hmac.compare_digest(candidate,row["password_hash"]): raise HTTPException(401,"Email hoặc mật khẩu không đúng")
        session(c,row["id"],response)
    return {"name":row["name"],"email":email}
@router.post("/logout",dependencies=[Depends(same_origin)])
def logout(request:Request,response:Response):
    with connect() as c: c.execute("DELETE FROM customer_sessions WHERE token_hash=%s",(digest(request.cookies.get(COOKIE,"")),))
    response.delete_cookie(COOKIE,path="/")
    return {"ok":True}
@router.get("/me")
def me(user=Depends(account)):
    with connect() as c:
        address=c.execute("SELECT recipient,phone,province_id,province_name,ward_code,ward_name,street FROM customer_addresses WHERE customer_id=%s",(user["id"],)).fetchone()
    return {"name":user["name"],"email":user["email"],"address":address}
def ghn_master(path,params=None):
    token=os.getenv("GHN_TOKEN","")
    if not token: raise HTTPException(503,"Chưa cấu hình dữ liệu địa chỉ GHN")
    try:
        r=httpx.get(os.getenv("GHN_BASE","https://online-gateway.ghn.vn/shiip/public-api")+path,headers={"Token":token,"ShopId":os.getenv("GHN_SHOP_ID","")},params=params,timeout=12)
        r.raise_for_status(); data=r.json()["data"]
        if not isinstance(data,list): raise ValueError()
        return data
    except (httpx.HTTPError,ValueError,KeyError): raise HTTPException(503,"Không tải được danh sách địa chỉ")
def normalize(rows):
    return [{"id":str(r.get("_id") or r.get("ProvinceID") or r.get("WardCode")),"name":r.get("name") or r.get("ProvinceName") or r.get("WardName")} for r in rows if (r.get("_id") or r.get("ProvinceID") or r.get("WardCode")) and (r.get("name") or r.get("ProvinceName") or r.get("WardName"))]
def provinces(): return normalize(ghn_master("/v3/master-data/province/all"))
def wards(province_id): return normalize(ghn_master("/v3/master-data/ward/all-by-province-id",{"province_id":province_id,"limit":200}))
@router.get("/addresses/provinces")
def get_provinces(user=Depends(account)): return provinces()
@router.get("/addresses/wards")
def get_wards(province_id:str,user=Depends(account)): return wards(province_id)
class Address(BaseModel):
    recipient:str=Field(min_length=2,max_length=120)
    phone:str=Field(pattern=r"^(0[0-9]{9}|\+84[0-9]{9})$")
    province_id:str=Field(min_length=1,max_length=60)
    ward_code:str=Field(min_length=1,max_length=60)
    street:str=Field(min_length=5,max_length=300)
@router.put("/address",dependencies=[Depends(same_origin)])
def save_address(data:Address,user=Depends(account)):
    province=next((x for x in provinces() if x["id"]==data.province_id),None)
    if not province: raise HTTPException(422,"Tỉnh/thành không hợp lệ")
    ward=next((x for x in wards(data.province_id) if x["id"]==data.ward_code),None)
    if not ward: raise HTTPException(422,"Phường/xã không hợp lệ")
    with connect() as c:
        c.execute("""INSERT INTO customer_addresses(customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(customer_id) DO UPDATE SET recipient=excluded.recipient,phone=excluded.phone,province_id=excluded.province_id,province_name=excluded.province_name,ward_code=excluded.ward_code,ward_name=excluded.ward_name,street=excluded.street""",(user["id"],data.recipient,data.phone,province["id"],province["name"],ward["id"],ward["name"],data.street))
    return {"ok":True}

# V4.3: payOS signed provider requests, immutable price snapshots and wallet ledger.
import json, time
from uuid import UUID
from psycopg.types.json import Jsonb
from typing import Literal
def config_on(key): return os.getenv(key,"false").lower()=="true"
def payos_ready():
    return all(os.getenv(k) for k in ("PAYOS_CLIENT_ID","PAYOS_API_KEY","PAYOS_CHECKSUM_KEY","BENLY_PUBLIC_URL"))
def signature(data):
    def value(v):
        if v is None or v in ("null","undefined"): return ""
        if isinstance(v,(dict,list)): return json.dumps(v,ensure_ascii=False,separators=(",",":"),sort_keys=True)
        if isinstance(v,bool): return str(v).lower()
        return str(v)
    raw="&".join(f"{k}={value(data[k])}" for k in sorted(data))
    return hmac.new(os.environ["PAYOS_CHECKSUM_KEY"].encode(),raw.encode(),hashlib.sha256).hexdigest()
def payment_link(intent):
    if intent.get("checkout_url"): return intent["checkout_url"]
    if not payos_ready(): raise HTTPException(503,"Thanh toán QR chưa được cấu hình")
    url=os.environ["BENLY_PUBLIC_URL"].rstrip("/")
    payload={"orderCode":intent["code"],"amount":intent["amount"],"description":f"BENLY {intent['code']}"[:25],"returnUrl":url+"/#home","cancelUrl":url+"/#home"}
    payload["signature"]=signature(payload)
    try:
        r=httpx.post("https://api-merchant.payos.vn/v2/payment-requests",json=payload,headers={"x-client-id":os.environ["PAYOS_CLIENT_ID"],"x-api-key":os.environ["PAYOS_API_KEY"]},timeout=15)
        r.raise_for_status(); result=r.json()
        if result.get("code")!="00" or not result.get("data",{}).get("checkoutUrl"): raise ValueError()
        link=result["data"]["checkoutUrl"]
        if urlsplit(link).scheme!="https" or urlsplit(link).hostname!="pay.payos.vn": raise ValueError()
        with connect() as c: c.execute("UPDATE payment_intents SET checkout_url=%s WHERE code=%s",(link,intent["code"]))
        return link
    except (httpx.HTTPError,ValueError,KeyError):
        raise HTTPException(503,"Chưa tạo được liên kết thanh toán; kiểm tra đơn hàng trước khi đặt lại")
def create_intent(c,cid,amount,kind,oid=None):
    return c.execute("INSERT INTO payment_intents(customer_id,amount,kind,order_id) VALUES(%s,%s,%s,%s) RETURNING *",(cid,amount,kind,oid)).fetchone()
def balance(c,cid):
    return c.execute("SELECT COALESCE(sum(amount),0) AS total FROM wallet_ledger WHERE customer_id=%s",(cid,)).fetchone()["total"]
def confirm_order(c,oid):
    ids=[r["product_id"] for r in c.execute("SELECT product_id FROM order_items WHERE order_id=%s ORDER BY product_id",(oid,)).fetchall()]
    rows=c.execute("SELECT id,status,inferred_status FROM products WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(ids,)).fetchall()
    if not ids or len(rows)!=len(ids) or any(r["status"]!="reserved" or r["inferred_status"]=="sold" for r in rows): return False
    c.execute("UPDATE products SET status='sold',updated_at=now() WHERE id=ANY(%s)",(ids,))
    c.execute("UPDATE orders SET status='confirmed' WHERE id=%s",(oid,))
    return True
def shipping_fee(address,rows):
    if config_on("GHN_ENABLED"):
        parcel=parcel_info(len(rows))
        result=ghn_call("fee",{"is_new_to_address":True,"to_ward_id_v2":int(address["ward_code"]),"to_address_v2":", ".join(address[k] for k in ("street","ward_name","province_name")),"service_type_id":2,**parcel})
        return int(result["total"])
    fee=os.getenv("BENLY_FLAT_SHIPPING_FEE","")
    if not fee.isdigit(): raise HTTPException(503,"Chưa thiết lập phí giao hàng")
    return int(fee)
class Checkout(BaseModel):
    product_ids:list[str]=Field(min_length=1,max_length=30)
    method:Literal["cod","qr","wallet"]
    request_id:UUID
    expected_amount:int=Field(gt=0)
@router.get("/payment-options")
def payment_options(user=Depends(account)):
    with connect() as c: return {"qr":payos_ready(),"wallet":config_on("BENLY_TOPUP_ENABLED") and payos_ready(),"balance":balance(c,user["id"])}
@router.post("/checkout",dependencies=[Depends(same_origin)])
def checkout(data:Checkout,user=Depends(account)):
    ids=sorted(set(data.product_ids))
    if len(ids)!=len(data.product_ids): raise HTTPException(422,"Sản phẩm trùng")
    if data.method=="qr" and not payos_ready(): raise HTTPException(503,"QR chưa cấu hình")
    if data.method=="wallet" and not config_on("BENLY_TOPUP_ENABLED"): raise HTTPException(403,"Ví chưa kích hoạt")
    with connect() as c:
        c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(user["id"],))
        prior=c.execute("SELECT * FROM orders WHERE id=%s AND customer_id=%s",(data.request_id,user["id"])).fetchone()
        if prior: raise HTTPException(409,"Đơn đã được tạo; xem lịch sử đơn hàng")
        address=c.execute("SELECT * FROM customer_addresses WHERE customer_id=%s",(user["id"],)).fetchone()
        if not address: raise HTTPException(422,"Vui lòng lưu địa chỉ giao hàng")
        rows=c.execute("SELECT id,price,status FROM products WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(ids,)).fetchall()
        if len(rows)!=len(ids) or any(r["status"]!="available" or not r["price"] for r in rows): raise HTTPException(409,"Sản phẩm không còn khả dụng")
        total=sum(r["price"] for r in rows); fee=shipping_fee(address,rows); amount=total+fee; oid=data.request_id
        if amount!=data.expected_amount: raise HTTPException(409,"Giá hoặc phí giao hàng đã thay đổi; vui lòng báo giá lại")
        if data.method=="wallet" and balance(c,user["id"])<amount: raise HTTPException(409,"Số dư không đủ")
        address_text=", ".join(address[k] for k in ("street","ward_name","province_name"))
        details={k:address[k] for k in ("recipient","phone","province_id","province_name","ward_code","ward_name","street")}
        c.execute("INSERT INTO orders(id,customer,contact,address,customer_id,payment_method,shipping_fee,amount,address_snapshot,reserve_until) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s='qr' THEN now()+interval '30 minutes' ELSE NULL END)",(oid,address["recipient"],address["phone"],address_text,user["id"],data.method,fee,amount,Jsonb(details),data.method))
        for r in rows: c.execute("INSERT INTO order_items(order_id,product_id,price) VALUES(%s,%s,%s)",(oid,r["id"],r["price"]))
        c.execute("UPDATE products SET status='reserved',updated_at=now() WHERE id=ANY(%s)",(ids,))
        intent=None
        if data.method=="qr": intent=create_intent(c,user["id"],amount,"order",oid)
        if data.method=="wallet":
            c.execute("INSERT INTO wallet_ledger(customer_id,amount,reference) VALUES(%s,%s,%s)",(user["id"],-amount,"order:"+str(oid)))
            if not confirm_order(c,oid): raise HTTPException(409,"Lỗi giữ hàng")
            c.execute("UPDATE orders SET payment_status='paid' WHERE id=%s",(oid,))
    return {"id":oid,"amount":amount,"shipping_fee":fee,"checkout_url":payment_link(intent) if intent else None}
@router.get("/orders")
def customer_orders(user=Depends(account)):
    with connect() as c: return c.execute("SELECT id,status,payment_method,payment_status,amount,shipping_fee,created_at,tracking_code,shipment_status FROM orders WHERE customer_id=%s ORDER BY created_at DESC LIMIT 100",(user["id"],)).fetchall()
class Topup(BaseModel):
    amount:int=Field(ge=10000,le=2000000)
@router.post("/topup",dependencies=[Depends(same_origin)])
def topup(data:Topup,user=Depends(account)):
    if not config_on("BENLY_TOPUP_ENABLED") or not payos_ready(): raise HTTPException(403,"Nạp tiền chưa được kích hoạt")
    with connect() as c: intent=create_intent(c,user["id"],data.amount,"topup")
    return {"checkout_url":payment_link(intent)}
@router.post("/payos/webhook")
def payos_webhook(body:dict):
    if not payos_ready(): raise HTTPException(503,"Unavailable")
    data=body.get("data"); sig=body.get("signature")
    if not isinstance(data,dict) or not isinstance(sig,str) or not hmac.compare_digest(signature(data),sig.lower()): raise HTTPException(401,"Invalid signature")
    if body.get("code")!="00" or data.get("code")!="00": return {"ok":True}
    code=data.get("orderCode"); amount=data.get("amount")
    if type(code) is not int or type(amount) is not int: raise HTTPException(422,"Invalid payment")
    with connect() as c:
        intent=c.execute("SELECT * FROM payment_intents WHERE code=%s FOR UPDATE",(code,)).fetchone()
        if not intent: return {"ok":True}
        if intent["status"] in ("paid","review"): return {"ok":True}
        if amount!=intent["amount"] or data.get("currency")!="VND":
            c.execute("UPDATE payment_intents SET status='review' WHERE code=%s",(code,));return {"ok":True}
        if intent["kind"]=="topup":
            c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(intent["customer_id"],))
            c.execute("INSERT INTO wallet_ledger(customer_id,amount,reference) VALUES(%s,%s,%s) ON CONFLICT(reference) DO NOTHING",(intent["customer_id"],amount,"payos:"+str(code)))
        else:
            order=c.execute("SELECT *, reserve_until>now() AS active FROM orders WHERE id=%s FOR UPDATE",(intent["order_id"],)).fetchone()
            if not order or order["status"]!="pending" or not order["active"] or not confirm_order(c,order["id"]):
                c.execute("UPDATE payment_intents SET status='review' WHERE code=%s",(code,))
                if order: c.execute("UPDATE orders SET payment_status='review' WHERE id=%s",(order["id"],))
                return {"ok":True}
            c.execute("UPDATE orders SET payment_status='paid' WHERE id=%s",(order["id"],))
        c.execute("UPDATE payment_intents SET status='paid',paid_at=now() WHERE code=%s",(code,))
    return {"ok":True}
def expire_reservations():
    with connect() as c:
        rows=c.execute("SELECT id FROM orders WHERE status='pending' AND payment_method='qr' AND reserve_until<=now() FOR UPDATE SKIP LOCKED").fetchall()
        for row in rows:
            c.execute("UPDATE products SET status=CASE WHEN inferred_status='sold' THEN 'sold' ELSE 'available' END,updated_at=now() WHERE status='reserved' AND id IN (SELECT product_id FROM order_items WHERE order_id=%s)",(row["id"],))
            c.execute("UPDATE orders SET status='cancelled' WHERE id=%s",(row["id"],))

# V4.4: GHN quote, create idempotent shipment and authenticated polling.
def parcel_info(count):
    # Operator-configured estimate, not measured size; verify before production.
    try:
        values={k:int(os.environ["GHN_PARCEL_"+k.upper()]) for k in ("weight","length","width","height")}
        if any(v<=0 for v in values.values()): raise ValueError()
        values["weight"]*=count
        values["height"]*=count
        if values["weight"]>50000 or any(values[k]>200 for k in ("length","width","height")): raise ValueError()
        return values
    except (KeyError,ValueError): raise HTTPException(503,"Chưa cấu hình kích thước kiện hàng phù hợp")
def ghn_call(action,payload,method="POST"):
    if not config_on("GHN_ENABLED") or not os.getenv("GHN_TOKEN") or not os.getenv("GHN_SHOP_ID"): raise HTTPException(503,"GHN chưa được cấu hình")
    try:
        url=os.getenv("GHN_BASE","https://online-gateway.ghn.vn/shiip/public-api")+"/v2/shipping-order/"+action
        headers={"Token":os.environ["GHN_TOKEN"],"ShopId":os.environ["GHN_SHOP_ID"]}
        r=httpx.request(method,url,headers=headers,json=payload if method=="POST" else None,params=payload if method=="GET" else None,timeout=15)
        r.raise_for_status(); result=r.json()
        if result.get("code")!=200 or not isinstance(result.get("data"),dict): raise ValueError()
        return result["data"]
    except (httpx.HTTPError,ValueError,KeyError): raise HTTPException(503,"GHN chưa trả kết quả")
class Quote(BaseModel):
    product_ids:list[str]=Field(min_length=1,max_length=30)
@router.post("/quote",dependencies=[Depends(same_origin)])
def quote(data:Quote,user=Depends(account)):
    with connect() as c:
        a=c.execute("SELECT * FROM customer_addresses WHERE customer_id=%s",(user["id"],)).fetchone()
        if not a: raise HTTPException(422,"Vui lòng lưu địa chỉ giao hàng")
        ids=sorted(set(data.product_ids))
        rows=c.execute("SELECT id,price,status FROM products WHERE id=ANY(%s)",(ids,)).fetchall()
        if len(rows)!=len(data.product_ids) or any(r["status"]!="available" or not r["price"] for r in rows): raise HTTPException(409,"Sản phẩm không còn khả dụng")
        fee=shipping_fee(a,rows); subtotal=sum(r["price"] for r in rows)
    return {"subtotal":subtotal,"shipping_fee":fee,"amount":subtotal+fee}
def shipment_tick():
    if not config_on("GHN_ENABLED"): return
    with connect() as c:
        rows=c.execute("""SELECT * FROM orders WHERE status='confirmed' AND customer_id IS NOT NULL AND address_snapshot IS NOT NULL AND (payment_method='cod' OR payment_status='paid') AND tracking_code IS NULL AND (shipment_checked_at IS NULL OR shipment_checked_at<now()-interval '5 minutes') ORDER BY created_at LIMIT 10 FOR UPDATE SKIP LOCKED""").fetchall()
        for row in rows:
            c.execute("UPDATE orders SET shipment_checked_at=now() WHERE id=%s",(row["id"],))
            try:
                a=row["address_snapshot"]; count=c.execute("SELECT count(*) AS n FROM order_items WHERE order_id=%s",(row["id"],)).fetchone()["n"]
                payload={"to_name":a["recipient"],"to_phone":a["phone"].replace("+84","0",1),"to_address":a["street"],"to_ward_name":a["ward_name"],"to_province_name":a["province_name"],"is_new_to_address":True,"payment_type_id":1,"required_note":"KHONGCHOXEMHANG","service_type_id":2,"client_order_code":str(row["id"]),"cod_amount":int(row["amount"]) if row["payment_method"]=="cod" else 0,"content":"Quan ao secondhand",**parcel_info(count)}
                result=ghn_call("create",payload)
                code=result.get("order_code")
                if not code: raise ValueError()
                c.execute("UPDATE orders SET tracking_code=%s,shipment_status='created' WHERE id=%s",(code,row["id"]))
            except (HTTPException,ValueError,KeyError): c.execute("UPDATE orders SET shipment_status='retry_required' WHERE id=%s",(row["id"],))
    with connect() as c:
        rows=c.execute("""SELECT id,tracking_code FROM orders WHERE tracking_code IS NOT NULL AND COALESCE(shipment_status,'') NOT IN ('delivered','cancel','returned','lost','damage') AND (shipment_checked_at IS NULL OR shipment_checked_at<now()-interval '15 minutes') ORDER BY shipment_checked_at NULLS FIRST LIMIT 20 FOR UPDATE SKIP LOCKED""").fetchall()
        for row in rows:
            c.execute("UPDATE orders SET shipment_checked_at=now() WHERE id=%s",(row["id"],))
            try:
                data=ghn_call("detail",{"order_code":row["tracking_code"]},"GET")
                if data.get("status"): c.execute("UPDATE orders SET shipment_status=%s WHERE id=%s",(data["status"],row["id"]))
            except HTTPException: pass

# V4.5: image-only virtual try-on. No size recommendations.
import base64, binascii, io, threading
from pathlib import Path
from PIL import Image, ImageOps
from backend.catalog_review import local_images
fit_slots=threading.BoundedSemaphore(2)
class TryOn(BaseModel):
    product_id:str=Field(min_length=1,max_length=200)
    person_image:str=Field(min_length=1,max_length=14000000)
    consent:bool
def fit_ready(): return config_on("BENLY_VTO_ENABLED") and bool(os.getenv("GOOGLE_CLOUD_PROJECT"))
@router.get("/try-on/status")
def try_status(): return {"enabled":fit_ready()}
def fit_image(raw):
    if len(raw)>10*1024*1024: raise HTTPException(413,"Ảnh vượt quá 10 MB")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG","PNG","WEBP") or im.width*im.height>18000000: raise ValueError()
            im=ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1536,1536))
            out=io.BytesIO();im.save(out,"JPEG",quality=90)
        return base64.b64encode(out.getvalue()).decode()
    except (OSError,ValueError,Image.DecompressionBombError): raise HTTPException(422,"Ảnh không hợp lệ")
@router.post("/try-on",dependencies=[Depends(same_origin)])
def try_on(data:TryOn,user=Depends(account)):
    if not fit_ready(): raise HTTPException(503,"AI thử đồ chưa được cấu hình")
    if not data.consent: raise HTTPException(422,"Cần đồng ý xử lý ảnh")
    try: raw=base64.b64decode(data.person_image,validate=True)
    except (ValueError,binascii.Error): raise HTTPException(422,"Ảnh không hợp lệ")
    person=fit_image(raw)
    root=Path(os.getenv("MEDIA_ROOT","/data/media")).resolve()
    with connect() as c:
        row=c.execute("SELECT * FROM products WHERE id=%s AND status='available'",(data.product_id,)).fetchone()
        if not row: raise HTTPException(404,"Sản phẩm không còn khả dụng")
        images=local_images(row,root)
        if not images: raise HTTPException(422,"Sản phẩm chưa có ảnh")
        path=root/images[0].removeprefix("/media/")
        if path.stat().st_size>10*1024*1024: raise HTTPException(422,"Ảnh sản phẩm quá lớn")
        product=fit_image(path.read_bytes())
    if not fit_slots.acquire(blocking=False): raise HTTPException(429,"AI đang bận")
    try:
        with connect() as c:
            c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(user["id"],))
            quota=c.execute("SELECT count(*) AS n FROM tryon_usage WHERE customer_id=%s AND created_at>now()-interval '1 day'",(user["id"],)).fetchone()["n"]
            if quota>=3: raise HTTPException(429,"Đã hết 3 lượt thử đồ hôm nay")
            c.execute("INSERT INTO tryon_usage(customer_id) VALUES(%s)",(user["id"],))
        import google.auth
        from google.auth.transport.requests import Request as GoogleRequest
        credentials,_=google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        credentials.refresh(GoogleRequest())
        project=os.environ["GOOGLE_CLOUD_PROJECT"]; region=os.getenv("GOOGLE_CLOUD_REGION","us-central1")
        url=f"https://{region}-aiplatform.googleapis.com/v1/projects/{project}/locations/{region}/publishers/google/models/virtual-try-on-001:predict"
        payload={"instances":[{"personImage":{"image":{"bytesBase64Encoded":person}},"productImages":[{"image":{"bytesBase64Encoded":product}}]}],"parameters":{"sampleCount":1}}
        r=httpx.post(url,json=payload,headers={"Authorization":"Bearer "+credentials.token},timeout=90);r.raise_for_status()
        result=r.json()["predictions"][0]["bytesBase64Encoded"]
        return {"image":fit_image(base64.b64decode(result,validate=True)),"mime":"image/jpeg"}
    except HTTPException: raise
    except Exception: raise HTTPException(503,"AI chưa tạo được ảnh thử đồ")
    finally: fit_slots.release()

# V4.6: database-backed rate limit; reverse proxy must pass only trusted client IPs.
def auth_limit(request:Request,action:str,maximum:int):
    key=digest(action+":"+(request.client.host if request.client else "unknown"))
    with connect() as c:
        row=c.execute("""INSERT INTO auth_limits(key,window_start,hits) VALUES(%s,now(),1)
        ON CONFLICT(key) DO UPDATE SET hits=CASE WHEN auth_limits.window_start<now()-interval '15 minutes' THEN 1 ELSE auth_limits.hits+1 END,
        window_start=CASE WHEN auth_limits.window_start<now()-interval '15 minutes' THEN now() ELSE auth_limits.window_start END RETURNING hits""",(key,)).fetchone()
    if row["hits"]>maximum: raise HTTPException(429,"Quá nhiều yêu cầu, thử lại sau 15 phút")
@router.post("/orders/{oid}/pay",dependencies=[Depends(same_origin)])
def retry_payment(oid:UUID,user=Depends(account)):
    with connect() as c:
        intent=c.execute("""SELECT p.* FROM payment_intents p JOIN orders o ON o.id=p.order_id WHERE o.id=%s AND o.customer_id=%s AND o.status='pending' AND o.reserve_until>now() AND p.status='pending'""",(oid,user["id"])).fetchone()
    if not intent or not payos_ready(): raise HTTPException(409,"Đơn không còn chờ thanh toán")
    if intent.get("checkout_url"): return {"checkout_url":intent["checkout_url"]}
    try:
        r=httpx.get("https://api-merchant.payos.vn/v2/payment-requests/"+str(intent["code"]),headers={"x-client-id":os.environ["PAYOS_CLIENT_ID"],"x-api-key":os.environ["PAYOS_API_KEY"]},timeout=10)
        r.raise_for_status(); data=r.json()
        link=data.get("data",{}).get("checkoutUrl")
        if data.get("code")=="00" and link and urlsplit(link).scheme=="https" and urlsplit(link).hostname=="pay.payos.vn": return {"checkout_url":link}
    except (httpx.HTTPError,ValueError): pass
    return {"checkout_url":payment_link(intent)}
