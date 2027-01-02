import os, re, secrets, hashlib, hmac
from uuid import uuid4
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from fastapi import APIRouter, HTTPException, Request, Response, Depends
from pydantic import BaseModel, Field
from backend.db import connect
from backend.mailer import order_mail,mail_ready
from backend.catalog_review import local_images
from backend.parser import sold_heading_name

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
        row=c.execute("SELECT a.id,a.email,a.name,a.email_verified_at FROM customer_accounts a JOIN customer_sessions s ON s.customer_id=a.id WHERE s.token_hash=%s AND s.expires_at>now()", (digest(token),)).fetchone()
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
    return {"name":user["name"],"email":user["email"],"address":address,"email_verified":bool(user["email_verified_at"]),"email_required":config_on("BENLY_REQUIRE_VERIFIED_EMAIL"),"mail_enabled":mail_ready()}
from functools import lru_cache
@lru_cache(maxsize=256)
def cached_ghn_master(path,params_tuple,bucket):
    return fetch_ghn_master(path,dict(params_tuple))
def ghn_master(path,params=None):
    return cached_ghn_master(path,tuple(sorted((params or {}).items())),int(time.time()//300))
def fetch_ghn_master(path,params=None):
    token=os.getenv("GHN_TOKEN","")
    if not token or ghn_base() not in (GHN_LIVE,GHN_TEST): raise HTTPException(503,"Chưa cấu hình dữ liệu địa chỉ GHN")
    try:
        r=httpx.get(ghn_base()+path,headers={"Token":token,"ShopId":os.getenv("GHN_SHOP_ID","")},params=params,timeout=12)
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
        c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(user["id"],))
        c.execute("""INSERT INTO customer_addresses(customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(customer_id) DO UPDATE SET recipient=excluded.recipient,phone=excluded.phone,province_id=excluded.province_id,province_name=excluded.province_name,ward_code=excluded.ward_code,ward_name=excluded.ward_name,street=excluded.street""",(user["id"],data.recipient,data.phone,province["id"],province["name"],ward["id"],ward["name"],data.street))
        c.execute("""INSERT INTO customer_address_book(id,customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street)
          VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(customer_id,recipient,phone,province_id,ward_code,street)
          DO UPDATE SET province_name=EXCLUDED.province_name,ward_name=EXCLUDED.ward_name""",(uuid4(),user["id"],data.recipient,data.phone,province["id"],province["name"],ward["id"],ward["name"],data.street))
    return {"ok":True}

@router.get("/address-book")
def address_book(user=Depends(account)):
    with connect() as c:
        return c.execute("""SELECT b.id,b.recipient,b.phone,b.street,b.province_id,b.province_name,b.ward_code,b.ward_name,
            (a.recipient=b.recipient AND a.phone=b.phone AND a.street=b.street AND a.province_id=b.province_id AND a.ward_code=b.ward_code) AS selected
            FROM customer_address_book b LEFT JOIN customer_addresses a ON a.customer_id=b.customer_id
            WHERE b.customer_id=%s ORDER BY selected DESC NULLS LAST,b.created_at DESC LIMIT 30""",(user["id"],)).fetchall()

@router.post("/address-book/{address_id}/select",dependencies=[Depends(same_origin)])
def select_address(address_id:str,user=Depends(account)):
    try:
        from uuid import UUID
        address_id=UUID(address_id)
    except ValueError: raise HTTPException(422,"Địa chỉ không hợp lệ")
    with connect() as c:
        c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(user["id"],))
        row=c.execute("SELECT * FROM customer_address_book WHERE id=%s AND customer_id=%s",(address_id,user["id"])).fetchone()
        if not row:raise HTTPException(404,"Không tìm thấy địa chỉ")
        c.execute("""INSERT INTO customer_addresses(customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street)
            SELECT customer_id,recipient,phone,province_id,province_name,ward_code,ward_name,street FROM customer_address_book WHERE id=%s
            ON CONFLICT(customer_id) DO UPDATE SET recipient=EXCLUDED.recipient,phone=EXCLUDED.phone,province_id=EXCLUDED.province_id,province_name=EXCLUDED.province_name,ward_code=EXCLUDED.ward_code,ward_name=EXCLUDED.ward_name,street=EXCLUDED.street""",(address_id,))
    return {"ok":True}

# V4.3: payOS signed provider requests, immutable price snapshots and wallet ledger.
import json, time, logging
from datetime import datetime, timezone, timedelta
log=logging.getLogger("benly.commerce")
RESERVE_SECONDS=120
from uuid import UUID
from psycopg.types.json import Jsonb
from typing import Literal
def config_on(key): return os.getenv(key,"false").lower()=="true"
def accepting_orders():
    # Keep webhook/reconciliation active while blocking new charges.
    return (os.getenv("BENLY_CHECKOUT_ENABLED") or ("false" if config_on("BENLY_PRODUCTION") else "true")).lower()=="true"
def pilot_emails():
    return {v.strip().lower() for v in os.getenv("BENLY_PILOT_EMAILS","").split(",") if v.strip()}
def pilot_mode():
    return not accepting_orders() and config_on("BENLY_PILOT_ENABLED")
def local_payment_pilot():
    # Explicit opt-in for testing actual payOS payments on an intentionally
    # private loopback deployment. Never relax verification in production.
    if not pilot_mode() or config_on("BENLY_PRODUCTION") or not config_on("BENLY_LOCAL_PILOT_ENABLED"):
        return False
    if config_on("BENLY_REQUIRE_VERIFIED_EMAIL") or shipment_create_enabled():
        return False
    try:
        url=urlsplit(os.getenv("BENLY_PUBLIC_URL",""))
        return (url.scheme=="http" and url.hostname in ("localhost","127.0.0.1","::1")
                and not url.username and not url.password and url.path in ("","/")
                and not url.query and not url.fragment)
    except ValueError:
        return False
def checkout_access(user):
    if accepting_orders(): return True
    if not pilot_mode() or user.get("email","").strip().lower() not in pilot_emails(): return False
    return bool(user.get("email_verified_at")) or local_payment_pilot()
def shipment_create_enabled():
    return (os.getenv("BENLY_SHIPPING_CREATE_ENABLED") or ("false" if config_on("BENLY_PRODUCTION") else "true")).lower()=="true"
GHN_LIVE="https://online-gateway.ghn.vn/shiip/public-api"
GHN_TEST="https://dev-online-gateway.ghn.vn/shiip/public-api"
def ghn_base():
    return os.getenv("GHN_BASE",GHN_LIVE).rstrip("/")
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
def payos_request(method,path,payload=None):
    if not payos_ready(): raise HTTPException(503,"Thanh toán QR chưa được cấu hình")
    try:
        r=httpx.request(method,"https://api-merchant.payos.vn/v2/payment-requests"+path,json=payload,headers={"x-client-id":os.environ["PAYOS_CLIENT_ID"],"x-api-key":os.environ["PAYOS_API_KEY"]},timeout=8)
        r.raise_for_status(); result=r.json()
        if result.get("code")!="00" or not isinstance(result.get("data"),dict): raise ValueError()
        return result["data"]
    except (httpx.HTTPError,ValueError,KeyError,TypeError):
        raise HTTPException(503,"Chưa xác minh được giao dịch với payOS")
def payment_payload(intent,deadline):
    url=os.environ["BENLY_PUBLIC_URL"].rstrip("/")
    result={"orderCode":intent["code"],"amount":intent["amount"],"description":f"BENLY {intent['code']}"[:25],"returnUrl":url+"/?payment="+str(intent["order_id"] or "topup")+"#home","cancelUrl":url+"/?payment="+str(intent["order_id"] or "topup")+"#home"}
    # payOS signs exactly these five fields, not expiredAt.
    result["signature"]=signature(result)
    result["expiredAt"]=int(deadline.timestamp())
    return result
def valid_checkout_url(link):
    return isinstance(link,str) and urlsplit(link).scheme=="https" and urlsplit(link).hostname=="pay.payos.vn"
def payment_link(intent):
    # Persist an attempt BEFORE external I/O. If a crash follows, expiry must
    # reconcile rather than assume no money was received. Lock intent first,
    # then order (same order as webhook / reconciler).
    code=intent["code"]
    with connect() as c:
        first=c.execute("SELECT * FROM payment_intents WHERE code=%s FOR UPDATE",(code,)).fetchone()
        if not first or first["status"]!="pending": raise HTTPException(409,"Đơn không còn chờ thanh toán")
        if first["order_id"]:
            active=c.execute("SELECT 1 FROM orders WHERE id=%s AND status='pending' AND reserve_until>clock_timestamp() FOR UPDATE",(first["order_id"],)).fetchone()
            if not active: raise HTTPException(409,"Đã hết thời gian thanh toán")
        fresh=first["provider_attempted"] is False
        if fresh: c.execute("UPDATE payment_intents SET provider_attempted=true WHERE code=%s",(code,))
    with connect() as c:
        intent=c.execute("SELECT * FROM payment_intents WHERE code=%s FOR UPDATE",(code,)).fetchone()
        if not intent or intent["status"]!="pending": raise HTTPException(409,"Đơn không còn chờ thanh toán")
        if intent["order_id"]:
            order=c.execute("SELECT status,reserve_until FROM orders WHERE id=%s FOR UPDATE",(intent["order_id"],)).fetchone()
            if not order or order["status"]!="pending" or not order["reserve_until"] or order["reserve_until"]<=datetime.now(timezone.utc):
                raise HTTPException(409,"Đã hết 2 phút thanh toán; đang đối soát")
            deadline=order["reserve_until"]
        else: deadline=intent["created_at"]+timedelta(minutes=15)
        if deadline<=datetime.now(timezone.utc): raise HTTPException(409,"Link đã hết hạn")
        if valid_checkout_url(intent.get("checkout_url")): return intent["checkout_url"]
        if fresh:
            result=payos_request("POST","",payment_payload(intent,deadline))
            link=result.get("checkoutUrl"); link_id=result.get("paymentLinkId")
            if not valid_checkout_url(link) or not link_id or result.get("orderCode")!=code or result.get("amount")!=intent["amount"] or result.get("currency")!="VND" or result.get("status")!="PENDING":
                raise HTTPException(503,"Link thanh toán chưa được xác minh")
        else:
            # A lost create response must not create a second payment request.
            result=payos_request("GET","/"+str(code));link_id=result.get("id")
            if provider_state(intent,result)!="pending" or result.get("status")!="PENDING" or not isinstance(link_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{10,100}",link_id):
                raise HTTPException(409,"Đơn đang được đối soát")
            link="https://pay.payos.vn/web/"+link_id
        c.execute("UPDATE payment_intents SET checkout_url=%s,provider_link_id=%s,provider_status=%s WHERE code=%s",(link,link_id,result.get("status"),code))
        return link
def create_intent(c,cid,amount,kind,oid=None):
    return c.execute("INSERT INTO payment_intents(customer_id,amount,kind,order_id,provider_attempted) VALUES(%s,%s,%s,%s,false) RETURNING *",(cid,amount,kind,oid)).fetchone()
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
    method:Literal["qr","wallet"]
    request_id:UUID
    expected_amount:int=Field(gt=0)
@router.get("/payment-options")
def payment_options(user=Depends(account)):
    with connect() as c: return {"qr":checkout_access(user) and payos_ready(),"wallet":accepting_orders() and config_on("BENLY_TOPUP_ENABLED") and payos_ready(),"balance":balance(c,user["id"]),"pilot":pilot_mode() and checkout_access(user)}
@router.post("/checkout",dependencies=[Depends(same_origin)])
def checkout(data:Checkout,request:Request,user=Depends(account)):
    if not checkout_access(user):raise HTTPException(503,"BENLY đang chuẩn bị mở bán")
    auth_limit(request,"checkout",30)
    if config_on("BENLY_REQUIRE_VERIFIED_EMAIL") and not user["email_verified_at"]: raise HTTPException(403,"Xác thực email trước khi thanh toán")
    ids=sorted(set(data.product_ids))
    if len(ids)!=len(data.product_ids): raise HTTPException(422,"Sản phẩm trùng")
    if data.method=="qr" and not payos_ready(): raise HTTPException(503,"QR chưa cấu hình")
    if data.method=="wallet" and (not accepting_orders() or not config_on("BENLY_TOPUP_ENABLED")): raise HTTPException(403,"Ví chưa kích hoạt")
    # Quote before obtaining product locks to avoid holding stock during GHN I/O.
    with connect() as c:
        address=c.execute("SELECT * FROM customer_addresses WHERE customer_id=%s",(user["id"],)).fetchone()
        if not address: raise HTTPException(422,"Vui lòng lưu địa chỉ giao hàng")
        quoted_rows=c.execute("SELECT id,price,status FROM products WHERE id=ANY(%s) ORDER BY id",(ids,)).fetchall()
        prior=c.execute("SELECT * FROM orders WHERE id=%s AND customer_id=%s",(data.request_id,user["id"])).fetchone()
    if prior:
        with connect() as c:
            old_ids=[r["product_id"] for r in c.execute("SELECT product_id FROM order_items WHERE order_id=%s ORDER BY product_id",(prior["id"],)).fetchall()]
            intent=c.execute("SELECT * FROM payment_intents WHERE order_id=%s",(prior["id"],)).fetchone()
        if old_ids!=ids or prior["amount"]!=data.expected_amount or prior["payment_method"]!=data.method:
            raise HTTPException(409,"Mã yêu cầu đã được sử dụng cho đơn khác")
        return {"id":prior["id"],"amount":prior["amount"],"shipping_fee":prior["shipping_fee"],"reserve_until":prior["reserve_until"],"checkout_url":payment_link(intent) if intent and prior["status"]=="pending" else None}
    if len(quoted_rows)!=len(ids) or any(r["status"]!="available" or not r["price"] for r in quoted_rows): raise HTTPException(409,"Món đồ đang được người khác thanh toán hoặc đã bán")
    fee=shipping_fee(address,quoted_rows)
    with connect() as c:
        c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(user["id"],))
        prior=c.execute("SELECT id FROM orders WHERE id=%s AND customer_id=%s",(data.request_id,user["id"])).fetchone()
        if prior: raise HTTPException(409,"Đơn đã được tạo; xem lịch sử đơn hàng")
        if c.execute("SELECT 1 FROM orders WHERE customer_id=%s AND status='pending' AND payment_method='qr' LIMIT 1",(user["id"],)).fetchone():
            raise HTTPException(409,"Bạn có một đơn đang chờ thanh toán hoặc đối soát; xem lịch sử đơn hàng")
        # Limit repeated abandoned reservations without blocking normal purchases.
        if c.execute("SELECT count(*) AS n FROM orders WHERE customer_id=%s AND payment_method='qr' AND status='cancelled' AND created_at>now()-interval '15 minutes'",(user["id"],)).fetchone()["n"]>=3:
            raise HTTPException(429,"Bạn đã bỏ quá nhiều phiên thanh toán; vui lòng thử lại sau 15 phút")
        latest=c.execute("SELECT * FROM customer_addresses WHERE customer_id=%s",(user["id"],)).fetchone()
        if latest!=address: raise HTTPException(409,"Địa chỉ thay đổi; vui lòng tính phí lại")
        rows=c.execute("SELECT id,price,status FROM products WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(ids,)).fetchall()
        if rows!=quoted_rows: raise HTTPException(409,"Món đồ đang được người khác thanh toán, đã bán hoặc thay đổi giá")
        amount=sum(r["price"] for r in rows)+fee; oid=data.request_id
        if amount!=data.expected_amount: raise HTTPException(409,"Giá hoặc phí giao hàng đã thay đổi; vui lòng báo giá lại")
        if data.method=="wallet" and balance(c,user["id"])<amount: raise HTTPException(409,"Số dư không đủ")
        address_text=", ".join(address[k] for k in ("street","ward_name","province_name"))
        details={k:address[k] for k in ("recipient","phone","province_id","province_name","ward_code","ward_name","street")}
        order=c.execute("INSERT INTO orders(id,customer,contact,address,customer_id,payment_method,shipping_fee,amount,address_snapshot,reserve_until,is_pilot) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s='qr' THEN clock_timestamp()+%s*interval '1 second' ELSE NULL END,%s) RETURNING reserve_until",(oid,address["recipient"],address["phone"],address_text,user["id"],data.method,fee,amount,Jsonb(details),data.method,RESERVE_SECONDS,pilot_mode())).fetchone()
        for r in rows: c.execute("INSERT INTO order_items(order_id,product_id,price) VALUES(%s,%s,%s)",(oid,r["id"],r["price"]))
        c.execute("UPDATE products SET status='reserved',updated_at=now() WHERE id=ANY(%s)",(ids,))
        intent=None
        if data.method=="qr": intent=create_intent(c,user["id"],amount,"order",oid)
        if data.method=="wallet":
            c.execute("INSERT INTO wallet_ledger(customer_id,amount,reference) VALUES(%s,%s,%s)",(user["id"],-amount,"order:"+str(oid)))
            if not confirm_order(c,oid): raise HTTPException(409,"Lỗi giữ hàng")
            c.execute("UPDATE orders SET payment_status='paid' WHERE id=%s",(oid,))
            order_mail(c,oid,"paid")
    return {"id":oid,"amount":amount,"shipping_fee":fee,"reserve_until":order["reserve_until"],"checkout_url":payment_link(intent) if intent else None}
@router.get("/orders")
def customer_orders(user=Depends(account)):
    with connect() as c:
        orders=c.execute("""SELECT o.id,o.status,o.payment_method,o.payment_status,o.amount,o.shipping_fee,o.created_at,o.reserve_until,o.tracking_code,o.shipment_status,o.shipment_expected_at,o.packed_at,o.is_pilot,
            o.address_snapshot,COALESCE((SELECT jsonb_agg(jsonb_build_object('name',p.name,'id',i.product_id,'price',i.price,'media',p.media) ORDER BY p.name,i.product_id) FROM order_items i JOIN products p ON p.id=i.product_id WHERE i.order_id=o.id),'[]'::jsonb) AS items
            FROM orders o WHERE o.customer_id=%s ORDER BY o.created_at DESC LIMIT 100""",(user["id"],)).fetchall()
    # Resolve existing local garment images even if the item is sold/hidden.
    # Do not expose raw Instagram media metadata or assume a historical photo exists.
    media_root=Path(os.getenv("MEDIA_ROOT","/data/media"))
    for order in orders:
        for item in order["items"]:
            images=local_images(item,media_root)
            item.pop("media",None)
            item["image"]=images[0] if images else ""
            item["name"]=sold_heading_name(item["name"]) or "Sản phẩm BENLY"
    return orders
class Topup(BaseModel):
    amount:int=Field(ge=10000,le=2000000)
@router.post("/topup",dependencies=[Depends(same_origin)])
def topup(data:Topup,request:Request,user=Depends(account)):
    if not accepting_orders():raise HTTPException(503,"BENLY đang chuẩn bị mở bán")
    auth_limit(request,"topup",10)
    if not config_on("BENLY_TOPUP_ENABLED") or not payos_ready(): raise HTTPException(403,"Nạp tiền chưa được kích hoạt")
    with connect() as c: intent=create_intent(c,user["id"],data.amount,"topup")
    return {"checkout_url":payment_link(intent)}
def provider_state(intent,data):
    """Only authenticated provider data may determine the order outcome."""
    if data.get("orderCode")!=intent["code"] or data.get("amount")!=intent["amount"]:
        return "review"
    if intent.get("provider_link_id") and data.get("id")!=intent["provider_link_id"]:
        return "review"
    paid=data.get("amountPaid"); remaining=data.get("amountRemaining")
    if type(paid) is not int or type(remaining) is not int or paid<0 or remaining<0: return "review"
    status=data.get("status")
    if status=="PAID" and paid==intent["amount"] and remaining==0: return "paid"
    if status in ("CANCELLED","EXPIRED") and paid==0: return "expired"
    if paid>0 or status=="PAID": return "review"
    return "pending"
def set_review(c,intent,reason):
    c.execute("UPDATE payment_intents SET status='review',payment_error=%s WHERE code=%s",(reason,intent["code"]))
    if intent["order_id"]: c.execute("UPDATE orders SET payment_status='review' WHERE id=%s AND payment_status NOT IN ('paid','refunded')",(intent["order_id"],))
def release_order(c,oid):
    # Only release products owned by this still-pending order. A late callback
    # on a cancelled order must NEVER release another customer's reservation.
    order=c.execute("SELECT status FROM orders WHERE id=%s FOR UPDATE",(oid,)).fetchone()
    if not order or order["status"]!="pending": return
    c.execute("UPDATE products SET status=CASE WHEN inferred_status='sold' THEN 'sold' ELSE 'available' END,updated_at=now() WHERE status='reserved' AND id IN (SELECT product_id FROM order_items WHERE order_id=%s)",(oid,))
    c.execute("UPDATE orders SET status='cancelled',payment_status='expired' WHERE id=%s",(oid,))
def apply_provider_state(c,intent,data):
    result=provider_state(intent,data); code=intent["code"]
    c.execute("UPDATE payment_intents SET provider_status=%s,received_amount=%s,provider_link_id=COALESCE(provider_link_id,%s),provider_checked_at=now(),payment_error=NULL WHERE code=%s",(data.get("status"),data.get("amountPaid") if type(data.get("amountPaid")) is int else None,data.get("id"),code))
    if intent["status"] in ("paid","refunded"): return result
    if result=="paid":
        if intent["kind"]=="topup":
            c.execute("SELECT id FROM customer_accounts WHERE id=%s FOR UPDATE",(intent["customer_id"],))
            c.execute("INSERT INTO wallet_ledger(customer_id,amount,reference) VALUES(%s,%s,%s) ON CONFLICT(reference) DO NOTHING",(intent["customer_id"],intent["amount"],"payos:"+str(code)))
        else:
            order=c.execute("SELECT status FROM orders WHERE id=%s FOR UPDATE",(intent["order_id"],)).fetchone()
            if not order or order["status"]!="pending" or not confirm_order(c,intent["order_id"]):
                set_review(c,intent,"Đã nhận tiền nhưng tồn kho hoặc đơn hàng không còn hợp lệ");return "review"
            c.execute("UPDATE orders SET payment_status='paid' WHERE id=%s",(intent["order_id"],))
            order_mail(c,intent["order_id"],"paid")
        c.execute("UPDATE payment_intents SET status='paid',paid_at=now() WHERE code=%s",(code,))
    elif result=="expired":
        if intent["order_id"]: release_order(c,intent["order_id"])
        c.execute("UPDATE payment_intents SET status='expired' WHERE code=%s",(code,))
    elif result=="review": set_review(c,intent,"Số tiền, mã link hoặc trạng thái cần đối soát")
    return result
def reconcile_payment(code,force_cancel=False):
    with connect() as c:
        intent=c.execute("SELECT * FROM payment_intents WHERE code=%s FOR UPDATE",(code,)).fetchone()
        if not intent or intent["status"] in ("paid","refunded"): return
        order=c.execute("SELECT status,reserve_until FROM orders WHERE id=%s FOR UPDATE",(intent["order_id"],)).fetchone() if intent["order_id"] else None
        deadline=order["reserve_until"] if order else intent["created_at"]+timedelta(minutes=15)
        expired=bool(deadline and deadline<=datetime.now(timezone.utc))
        if intent["provider_attempted"] is False and (expired or force_cancel):
            if order: release_order(c,intent["order_id"])
            c.execute("UPDATE payment_intents SET status='expired',provider_checked_at=now() WHERE code=%s",(code,));return
        if intent["provider_attempted"] is False: return
        try:
            data=payos_request("GET","/"+str(code))
            if provider_state(intent,data)=="pending" and (expired or force_cancel):
                data=payos_request("POST","/"+str(code)+"/cancel",{"cancellationReason":"BENLY reservation expired or cancelled"})
            apply_provider_state(c,intent,data)
        except HTTPException:
            c.execute("UPDATE payment_intents SET provider_checked_at=now(),payment_error='Chưa kết nối được payOS, tiếp tục giữ hàng để đối soát' WHERE code=%s",(code,))
            log.warning("Payment reconciliation unavailable for code %s",code)
            # Unknown provider state is not evidence of nonpayment.
@router.post("/payos/webhook")
def payos_webhook(body:dict):
    if not payos_ready(): raise HTTPException(503,"Unavailable")
    data=body.get("data"); sig=body.get("signature")
    if not isinstance(data,dict) or not isinstance(sig,str) or not hmac.compare_digest(signature(data),sig.lower()): raise HTTPException(401,"Invalid signature")
    if body.get("code")!="00" or data.get("code")!="00": return {"ok":True}
    code=data.get("orderCode"); amount=data.get("amount")
    if type(code) is not int or type(amount) is not int or data.get("currency")!="VND": raise HTTPException(422,"Invalid payment")
    with connect() as c:
        intent=c.execute("SELECT * FROM payment_intents WHERE code=%s FOR UPDATE",(code,)).fetchone()
        if not intent: return {"ok":True}
        reference=data.get("reference")
        if not isinstance(reference,str) or not reference or len(reference)>200: raise HTTPException(422,"Invalid reference")
        c.execute("INSERT INTO payment_events(payment_code,reference,amount,provider_link_id) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",(code,reference,amount,data.get("paymentLinkId")))
        if intent["status"] in ("paid","refunded"): return {"ok":True}
    # Never trust a browser redirect or a partial transfer as payment.
    reconcile_payment(code)
    return {"ok":True}
def expire_reservations():
    with connect() as c:
        # Retry both active and overdue links; batch work and don't block other customers.
        rows=c.execute("""SELECT p.code FROM payment_intents p LEFT JOIN orders o ON o.id=p.order_id
            WHERE (p.status='pending' OR (p.status='review' AND COALESCE(p.provider_status,'') NOT IN ('PAID','EXPIRED','CANCELLED'))) AND (p.provider_checked_at IS NULL OR p.provider_checked_at<now()-interval '10 seconds' OR (o.reserve_until<=now() AND p.provider_checked_at<o.reserve_until))
            AND (p.provider_attempted IS DISTINCT FROM false OR (o.reserve_until<=now() OR p.created_at<now()-interval '15 minutes'))
            AND (p.checkout_url IS NOT NULL OR p.created_at<now()-interval '12 seconds' OR o.reserve_until<=now())
            ORDER BY CASE WHEN o.reserve_until<=now() THEN 0 ELSE 1 END,p.provider_checked_at NULLS FIRST LIMIT 20""").fetchall()
    from concurrent.futures import ThreadPoolExecutor
    def run(row):
        try: reconcile_payment(row["code"])
        except Exception: log.exception("Payment reconciliation failed for code %s",row["code"])
    if rows:
        with ThreadPoolExecutor(max_workers=4) as pool: list(pool.map(run,rows))
@router.post("/orders/{oid}/cancel",dependencies=[Depends(same_origin)])
def cancel_payment(oid:UUID,user=Depends(account)):
    with connect() as c:
        intent=c.execute("SELECT p.code FROM payment_intents p JOIN orders o ON o.id=p.order_id WHERE o.id=%s AND o.customer_id=%s AND o.status='pending'",(oid,user["id"])).fetchone()
    if not intent: raise HTTPException(409,"Đơn không còn chờ thanh toán")
    reconcile_payment(intent["code"],True)
    return {"ok":True}
# V4.4: GHN quote, create idempotent shipment and authenticated polling.
def parcel_info(count):
    # BENLY: first packed item 500 g, each additional item 300 g.
    # Folded items stack in height (5 cm per item); use one shared estimate
    # for both fee quotation and shipment creation.
    try:
        if type(count) is not int or count<1: raise ValueError()
        defaults={"weight":500,"length":30,"width":25,"height":5}
        values={k:int(os.getenv("GHN_PARCEL_"+k.upper()) or default) for k,default in defaults.items()}
        extra=int(os.getenv("GHN_PARCEL_EXTRA_WEIGHT") or "300")
        if any(v<=0 for v in values.values()) or extra<=0: raise ValueError()
        values["weight"]+=extra*(count-1)
        values["height"]*=count
        if values["weight"]>=20000 or any(values[k]>200 for k in ("length","width","height")): raise ValueError()
        return values
    except (KeyError,ValueError): raise HTTPException(503,"Chưa cấu hình kích thước kiện hàng phù hợp")
def ghn_call(action,payload,method="POST"):
    if not config_on("GHN_ENABLED") or not os.getenv("GHN_TOKEN") or not os.getenv("GHN_SHOP_ID") or ghn_base() not in (GHN_LIVE,GHN_TEST): raise HTTPException(503,"GHN chưa được cấu hình")
    try:
        url=ghn_base() + ("/v2/a5/gen-token" if action=="print" else "/v2/shipping-order/"+action)
        headers={"Token":os.environ["GHN_TOKEN"],"ShopId":os.environ["GHN_SHOP_ID"]}
        r=httpx.request(method,url,headers=headers,json=payload if method=="POST" else None,params=payload if method=="GET" else None,timeout=15)
        r.raise_for_status(); result=r.json()
        if result.get("code")!=200 or not isinstance(result.get("data"),dict): raise ValueError()
        return result["data"]
    except (httpx.HTTPError,ValueError,KeyError): raise HTTPException(503,"GHN chưa trả kết quả")
class Quote(BaseModel):
    product_ids:list[str]=Field(min_length=1,max_length=30)
def quote_access(user):
    # Explicit local-only quote preview; never opens checkout or creates an order.
    return checkout_access(user) or (not config_on("BENLY_PRODUCTION") and config_on("BENLY_QUOTE_PREVIEW_ENABLED"))
@router.post("/quote",dependencies=[Depends(same_origin)])
def quote(data:Quote,request:Request,user=Depends(account)):
    if not quote_access(user):raise HTTPException(503,"BENLY đang chuẩn bị mở bán")
    auth_limit(request,"quote",90)
    with connect() as c:
        a=c.execute("SELECT * FROM customer_addresses WHERE customer_id=%s",(user["id"],)).fetchone()
        if not a: raise HTTPException(422,"Vui lòng lưu địa chỉ giao hàng")
        ids=sorted(set(data.product_ids))
        rows=c.execute("SELECT id,price,status FROM products WHERE id=ANY(%s)",(ids,)).fetchall()
        if len(rows)!=len(data.product_ids) or any(r["status"]!="available" or not r["price"] for r in rows): raise HTTPException(409,"Sản phẩm không còn khả dụng")
        fee=shipping_fee(a,rows); subtotal=sum(r["price"] for r in rows)
    return {"subtotal":subtotal,"shipping_fee":fee,"amount":subtotal+fee}
SHIP_TERMINAL={"delivered","cancel","returned","lost","damage"}
def shipment_payload(row,count):
    a=row["address_snapshot"]
    return {"to_name":a["recipient"],"to_phone":a["phone"].replace("+84","0",1),"to_address":", ".join(a[k] for k in ("street","ward_name","province_name")),"to_ward_name":a["ward_name"],"to_province_name":a["province_name"],"is_new_to_address":True,"payment_type_id":1,"required_note":os.getenv("GHN_REQUIRED_NOTE","KHONGCHOXEMHANG"),"service_type_id":2,"client_order_code":str(row["id"]),"cod_amount":0,"content":"Quan ao secondhand",**parcel_info(count)}
def shipment_tick():
    if not config_on("GHN_ENABLED"): return
    with connect() as c:
        candidates=c.execute("""SELECT id FROM orders WHERE status='confirmed' AND customer_id IS NOT NULL AND address_snapshot IS NOT NULL AND payment_status='paid' AND payment_method IN ('qr','wallet') AND NOT is_pilot AND tracking_code IS NULL AND (shipment_checked_at IS NULL OR shipment_checked_at<now()-interval '5 minutes') ORDER BY created_at LIMIT 10""").fetchall() if shipment_create_enabled() else []
    for candidate in candidates:
        with connect() as c:
            row=c.execute("""SELECT * FROM orders WHERE id=%s AND status='confirmed' AND payment_status='paid' AND NOT is_pilot AND tracking_code IS NULL AND (shipment_checked_at IS NULL OR shipment_checked_at<now()-interval '5 minutes') FOR UPDATE SKIP LOCKED""",(candidate["id"],)).fetchone()
            if not row: continue
            c.execute("UPDATE orders SET shipment_checked_at=now(),shipment_attempts=shipment_attempts+1 WHERE id=%s",(row["id"],))
            try:
                count=c.execute("SELECT count(*) AS n FROM order_items WHERE order_id=%s",(row["id"],)).fetchone()["n"]
                result=None
                if row["shipment_attempts"]:
                    try: result=ghn_call("detail-by-client-code",{"client_order_code":str(row["id"])},"GET")
                    except HTTPException: pass # create uses the same unique client_order_code
                if not result: result=ghn_call("create",shipment_payload(row,count))
                code=result.get("order_code")
                if not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9-]{3,50}",code): raise ValueError()
                if result.get("cod_amount",0)!=0 or (result.get("client_order_code") and result["client_order_code"]!=str(row["id"])): raise ValueError()
                fee=result.get("total_fee"); expected=result.get("expected_delivery_time") or result.get("leadtime")
                c.execute("UPDATE orders SET tracking_code=%s,shipment_status=%s,shipment_error=NULL,shipment_actual_fee=%s,shipment_expected_at=%s WHERE id=%s",(code,result.get("status") or "created",fee if type(fee) is int else None,str(expected) if expected else None,row["id"]))
                order_mail(c,row["id"],"shipment")
            except (HTTPException,ValueError,KeyError):
                c.execute("UPDATE orders SET shipment_status='retry_required',shipment_error='Chưa tạo hoặc chưa xác minh được vận đơn GHN' WHERE id=%s",(row["id"],))
                log.warning("GHN retry required: %s",row["id"])
    with connect() as c:
        candidates=c.execute("""SELECT id FROM orders WHERE tracking_code IS NOT NULL AND COALESCE(shipment_status,'') NOT IN ('delivered','cancel','returned','lost','damage') AND (shipment_checked_at IS NULL OR shipment_checked_at<now()-interval '15 minutes') ORDER BY shipment_checked_at NULLS FIRST LIMIT 20""").fetchall()
    for candidate in candidates:
        with connect() as c:
            row=c.execute("SELECT id,tracking_code FROM orders WHERE id=%s FOR UPDATE SKIP LOCKED",(candidate["id"],)).fetchone()
            if not row or not row["tracking_code"]:continue
            c.execute("UPDATE orders SET shipment_checked_at=now() WHERE id=%s",(row["id"],))
            try:
                data=ghn_call("detail",{"order_code":row["tracking_code"]},"GET")
                if data.get("order_code")!=row["tracking_code"] or not data.get("status"): raise ValueError()
                c.execute("UPDATE orders SET shipment_status=%s,shipment_error=NULL WHERE id=%s",(data["status"],row["id"]))
            except (HTTPException,ValueError):
                c.execute("UPDATE orders SET shipment_error='Chưa đồng bộ được trạng thái GHN' WHERE id=%s",(row["id"],))
def shipping_label(tracking_code):
    data=ghn_call("print",{"order_codes":[tracking_code]})
    token=data.get("token")
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,200}",token): raise HTTPException(503,"Chưa tạo được nhãn GHN")
    host=urlsplit(os.getenv("GHN_BASE","https://online-gateway.ghn.vn/shiip/public-api")).hostname
    if host not in ("online-gateway.ghn.vn","dev-online-gateway.ghn.vn"): raise HTTPException(503,"GHN_BASE không hợp lệ")
    return "https://"+host+"/a5/public-api/printA5?token="+token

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
        intent=c.execute("""SELECT p.* FROM payment_intents p JOIN orders o ON o.id=p.order_id WHERE o.id=%s AND o.customer_id=%s AND o.status='pending' AND o.reserve_until>clock_timestamp() AND p.status='pending'""",(oid,user["id"])).fetchone()
    if not intent or not payos_ready(): raise HTTPException(409,"Đơn không còn chờ thanh toán")
    return {"checkout_url":payment_link(intent)}
