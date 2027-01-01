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
