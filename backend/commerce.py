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
def register(data:Credentials,response:Response):
    email=email_of(data); name=data.name.strip()
    if not name: raise HTTPException(422,"Nhập tên")
    salt=secrets.token_hex(16); hashed=password_hash(data.password,salt); cid=uuid4()
    with connect() as c:
        row=c.execute("INSERT INTO customer_accounts(id,email,name,salt,password_hash) VALUES(%s,%s,%s,%s,%s) ON CONFLICT(email) DO NOTHING RETURNING id",(cid,email,name,salt,hashed)).fetchone()
        if not row: raise HTTPException(409,"Không thể đăng ký email này")
        session(c,cid,response)
    return {"name":name,"email":email}
@router.post("/login",dependencies=[Depends(same_origin)])
def login(data:Credentials,response:Response):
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
        r=httpx.get(os.getenv("GHN_BASE","https://online-gateway.ghn.vn/shiip/public-api")+path,headers={"Token":token},params=params,timeout=12)
        r.raise_for_status(); data=r.json()["data"]
        if not isinstance(data,list): raise ValueError()
        return data
    except (httpx.HTTPError,ValueError,KeyError): raise HTTPException(503,"Không tải được danh sách địa chỉ")
def normalize(rows):
    return [{"id":str(r.get("_id") or r.get("ProvinceID") or r.get("WardCode")),"name":r.get("name") or r.get("ProvinceName") or r.get("WardName")} for r in rows if (r.get("_id") or r.get("ProvinceID") or r.get("WardCode")) and (r.get("name") or r.get("ProvinceName") or r.get("WardName"))]
def provinces(): return normalize(ghn_master("/v3/master-data/province/all"))
def wards(province_id): return normalize(ghn_master("/v3/master-data/ward/all-by-province-id",{"province_id":province_id}))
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
    if not payos_ready(): raise HTTPException(503,"Thanh toán QR chưa được cấu hình")
    url=os.environ["BENLY_PUBLIC_URL"].rstrip("/")
    payload={"orderCode":intent["code"],"amount":intent["amount"],"description":f"BENLY {intent['code']}"[:25],"returnUrl":url+"/#home","cancelUrl":url+"/#home"}
    payload["signature"]=signature(payload)
    try:
        r=httpx.post("https://api-merchant.payos.vn/v2/payment-requests",json=payload,headers={"x-client-id":os.environ["PAYOS_CLIENT_ID"],"x-api-key":os.environ["PAYOS_API_KEY"]},timeout=15)
        r.raise_for_status(); result=r.json()
        if result.get("code")!="00" or not result.get("data",{}).get("checkoutUrl"): raise ValueError()
        return result["data"]["checkoutUrl"]
    except (httpx.HTTPError,ValueError,KeyError):
        raise HTTPException(503,"Chưa tạo được liên kết thanh toán; kiểm tra đơn hàng trước khi đặt lại")
def create_intent(c,cid,amount,kind,oid=None):
    return c.execute("INSERT INTO payment_intents(customer_id,amount,kind,order_id) VALUES(%s,%s,%s,%s) RETURNING *",(cid,amount,kind,oid)).fetchone()
def balance(c,cid):
    return c.execute("SELECT COALESCE(sum(amount),0) AS total FROM wallet_ledger WHERE customer_id=%s",(cid,)).fetchone()["total"]
def confirm_order(c,oid):
    ids=[r["product_id"] for r in c.execute("SELECT product_id FROM order_items WHERE order_id=%s ORDER BY product_id",(oid,)).fetchall()]
    rows=c.execute("SELECT id,status FROM products WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(ids,)).fetchall()
    if not ids or len(rows)!=len(ids) or any(r["status"]!="reserved" for r in rows): return False
    c.execute("UPDATE products SET status='sold',updated_at=now() WHERE id=ANY(%s)",(ids,))
    c.execute("UPDATE orders SET status='confirmed' WHERE id=%s",(oid,))
    return True
def shipping_fee(address,rows):
    fee=os.getenv("BENLY_FLAT_SHIPPING_FEE","")
    if not fee.isdigit(): raise HTTPException(503,"Chưa thiết lập phí giao hàng")
    return int(fee)
class Checkout(BaseModel):
    product_ids:list[str]=Field(min_length=1,max_length=30)
    method:Literal["cod","qr","wallet"]
    request_id:UUID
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
