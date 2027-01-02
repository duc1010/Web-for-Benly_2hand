import logging
import os, ipaddress
from urllib.parse import urlsplit
import secrets
import threading
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4,UUID
from fastapi import FastAPI,Depends,HTTPException,Query,Request
from fastapi.responses import FileResponse,JSONResponse
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBasic,HTTPBasicCredentials
from pydantic import BaseModel,Field
from psycopg.types.json import Jsonb
from backend.db import connect,init_db
from backend.commerce import router as commerce_router, expire_reservations, shipment_tick, config_on, auth_limit, same_origin, shipping_label, reconcile_payment, release_order, accepting_orders, payos_ready, pilot_mode, pilot_emails, shipment_create_enabled, ghn_base, GHN_LIVE, parcel_info
from backend.account_extra import router as account_router
from backend.mailer import mail_tick,mail_ready
from backend.ai import suggest,preserve_history
from backend.vision_preview import preview as vision_preview, media_hash, verified_facts, VisualFacts, color_group, catalog_facts
from backend.parser import extract, sold_heading_name, catalog_measurements
from backend.catalog_review import catalog_report, local_images
from backend.instagram import router as instagram_router, scheduler, recover_interrupted
from backend.admin_v31 import router as admin_v31, ai_enabled as admin_v31_ai_enabled

ROOT=Path(__file__).resolve().parent.parent
MEDIA=Path(os.getenv("MEDIA_ROOT","/data/media"))
MEDIA.mkdir(parents=True,exist_ok=True)
security=HTTPBasic()

@asynccontextmanager
async def lifespan(app):
    password=os.environ.get("ADMIN_PASSWORD","")
    if len(password)<12 or password.startswith("CHANGE_ME"):
        raise RuntimeError("Set a strong ADMIN_PASSWORD in .env (at least 12 characters)")
    if config_on("BENLY_PRODUCTION"):
        origin=urlsplit(os.getenv("BENLY_PUBLIC_URL",""))
        if origin.scheme!="https" or not origin.hostname or origin.path not in ("","/") or origin.query or origin.fragment or origin.username or origin.password:
            raise RuntimeError("Production requires BENLY_PUBLIC_URL=https://your-domain")
        if not config_on("BENLY_SECURE_COOKIE"):raise RuntimeError("Production requires secure cookies")
        if not admin_networks() or any(n.prefixlen == 0 for n in admin_networks()):raise RuntimeError("Production requires restricted BENLY_ADMIN_CIDRS")
        if (accepting_orders() or pilot_mode()) and (not payos_ready() or not config_on("GHN_ENABLED") or not os.getenv("GHN_TOKEN") or not os.getenv("GHN_SHOP_ID") or not mail_ready() or not config_on("BENLY_REQUIRE_VERIFIED_EMAIL")):
            raise RuntimeError("Production checkout requires payOS, GHN, SMTP and verified email")
        if accepting_orders() or pilot_mode():
            parcel_info(1)
            if not os.getenv("GHN_SHOP_ID","").isdigit(): raise RuntimeError("GHN_SHOP_ID must be numeric")
        if pilot_mode() and not pilot_emails(): raise RuntimeError("Pilot mode requires BENLY_PILOT_EMAILS")
        if accepting_orders() and (ghn_base()!=GHN_LIVE or not shipment_create_enabled()):
            raise RuntimeError("Public checkout requires production GHN and shipment creation")
        if accepting_orders() and config_on("BENLY_PILOT_ENABLED"): raise RuntimeError("Disable pilot mode before opening checkout")
    init_db()
    recover_interrupted()
    stop=threading.Event()
    worker=threading.Thread(target=scheduler,args=(stop,),daemon=True)
    worker.start()
    def commerce_worker(task,interval):
        while not stop.is_set():
            try: task()
            except Exception: logging.getLogger("benly.worker").exception("Background task %s failed",task.__name__)
            stop.wait(interval)
    threading.Thread(target=commerce_worker,args=(expire_reservations,2),daemon=True).start()
    threading.Thread(target=commerce_worker,args=(shipment_tick,30),daemon=True).start()
    threading.Thread(target=commerce_worker,args=(mail_tick,15),daemon=True).start()
    try:yield
    finally:stop.set()

def admin_networks():
    return [ipaddress.ip_network(n.strip(),strict=False) for n in os.getenv("BENLY_ADMIN_CIDRS","").split(",") if n.strip()]
production=config_on("BENLY_PRODUCTION")
app=FastAPI(title="BENLY V5.0 commerce",lifespan=lifespan,docs_url=None if production else "/docs",redoc_url=None if production else "/redoc",openapi_url=None if production else "/openapi.json")
app.add_middleware(GZipMiddleware,minimum_size=1024)
if production:
    public_host=urlsplit(os.getenv("BENLY_PUBLIC_URL","")).hostname or "invalid"
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=[public_host,"localhost","127.0.0.1"])
def is_admin_path(path):
    return path in ("/admin","/admin.html","/v3-admin.html","/v3-admin.js","/v31-admin.css") or path.startswith("/api/admin")


@app.middleware("http")
async def security_headers(request:Request,call_next):
    if production and is_admin_path(request.url.path):
        try: allowed=any(ipaddress.ip_address(request.client.host) in network for network in admin_networks())
        except (ValueError,AttributeError): allowed=False
        if not allowed:return JSONResponse({"detail":"Not found"},status_code=404)
    length=request.headers.get("content-length")
    max_body=16_000_000 if request.url.path=="/api/v4/try-on" else 256_000
    if length and (not length.isdigit() or int(length)>max_body):return JSONResponse({"detail":"Yêu cầu quá lớn"},status_code=413)
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="same-origin"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    response.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=()"
    if production: response.headers["Strict-Transport-Security"]="max-age=31536000"
    if is_admin_path(request.url.path): response.headers["Cache-Control"]="no-store"
    if request.url.path.startswith("/api/"): response.headers["Cache-Control"]="no-store"
    return response

def admin(request:Request,credentials:HTTPBasicCredentials=Depends(security)):
    if request.method not in ("GET","HEAD","OPTIONS"): same_origin(request)
    expected=os.environ["ADMIN_PASSWORD"]
    good_user=secrets.compare_digest(credentials.username.encode(),b"admin")
    good_password=secrets.compare_digest(credentials.password.encode(),expected.encode())
    if not (good_user and good_password):
        auth_limit(request,"admin",20)
        raise HTTPException(401,"Invalid admin credentials",headers={"WWW-Authenticate":"Basic"})

app.include_router(commerce_router)
app.include_router(account_router)
app.include_router(admin_v31,dependencies=[Depends(admin)])
app.include_router(instagram_router,dependencies=[Depends(admin)])

class ProductUpdate(BaseModel):
    name:str=Field(min_length=1,max_length=200)
    category:str=Field(max_length=50)
    price:int|None=Field(default=None,gt=0,le=100000000)
    size:str=Field(default="",max_length=80)
    measurements:dict=Field(default_factory=dict)
    condition:str=Field(default="",max_length=100)
    material:str=Field(default="",max_length=300)
    status:Literal["review","available","sold","hidden"]

class OrderIn(BaseModel):
    product_ids:list[str]=Field(min_length=1,max_length=30)
    customer:str=Field(min_length=1,max_length=120)
    contact:str=Field(min_length=1,max_length=100)
    address:str=Field(default="",max_length=500)

class OrderState(BaseModel):
    status:Literal["confirmed","cancelled"]

class CaptionIn(BaseModel):
    caption:str=Field(max_length=12000)

@app.get("/api/health")
def health():
    with connect() as c:c.execute("SELECT 1").fetchone()
    return {"status":"ok","database":"connected","source":"benly_2hand","version":"5.0"}

def public_product(p):
    images=local_images(p,MEDIA)
    name=sold_heading_name(p["name"]) if p["status"]=="sold" else p["name"]
    # Keep raw captions private; they may contain customer contact details.
    caption=""
    return {"id":p["id"],"name":name,"category":p["category"],"price":p["price"],
            "size":p["size"],"source_type":p["source_type"],"sold":p["status"]=="sold","status":p["status"],"reserve_until":p.get("reserve_until"),"sold_at":p.get("sold_at"),
            "image":images[0] if images else "", "images":images,
            "measurements":catalog_measurements(p),"condition":p["condition"],"material":p["material"],
            "caption":caption,**catalog_facts(p),"note":"Số đo được giữ theo cách ghi của shop."}

@app.get("/api/products")
def products():
    with connect() as c:
        rows=c.execute("""SELECT p.*, CASE WHEN p.status='reserved' THEN (SELECT max(o.reserve_until) FROM order_items i JOIN orders o ON o.id=i.order_id WHERE i.product_id=p.id AND o.status='pending') END AS reserve_until,
            CASE WHEN p.status='sold' THEN sales.sold_at END AS sold_at
            FROM products p
            LEFT JOIN (SELECT i.product_id,max(COALESCE(pi.paid_at,o.created_at)) AS sold_at
                FROM orders o JOIN order_items i ON i.order_id=o.id LEFT JOIN payment_intents pi ON pi.order_id=o.id
                WHERE o.status='confirmed' AND o.payment_status='paid' GROUP BY i.product_id) sales ON sales.product_id=p.id
            WHERE p.status IN ('available','sold','reserved') ORDER BY p.posted_at DESC NULLS LAST,p.id""").fetchall()
    return [item for p in rows if (item:=public_product(p))["images"]]

@app.get("/api/stock")
def stock_snapshot():
    with connect() as c:
        rows=c.execute("""SELECT p.id,p.status,p.media,CASE WHEN p.status='reserved' THEN (SELECT max(o.reserve_until) FROM order_items i JOIN orders o ON o.id=i.order_id WHERE i.product_id=p.id AND o.status='pending') END AS reserve_until FROM products p WHERE p.status IN ('available','reserved')""").fetchall()
        now=c.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    return {"server_time":now,"items":[{"id":r["id"],"status":r["status"],"reserve_until":r["reserve_until"]} for r in rows if local_images(r,MEDIA)]}

@app.get("/api/admin/products",dependencies=[Depends(admin)])
def review(status:Literal["all","review","available","sold","reserved","hidden"]="review",limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),q:str=Query("",max_length=200),category:str=Query("",max_length=50),size:str=Query("",max_length=80),min_price:int|None=Query(None,ge=0),max_price:int|None=Query(None,ge=0),color:str=Query("",max_length=20),graphic:str=Query("",max_length=20),cargo:str=Query("",max_length=20)):
    clauses=[];params=[]
    if status!="all":clauses.append("status=%s");params.append(status)
    if q:
        clauses.append("(name ILIKE %s OR caption ILIKE %s OR id ILIKE %s)");params.extend(["%"+q+"%"]*3)
    if category:clauses.append("category ILIKE %s");params.append(category)
    if size:clauses.append("size ILIKE %s");params.append(size)
    if min_price is not None:clauses.append("price >= %s");params.append(min_price)
    if max_price is not None:clauses.append("price <= %s");params.append(max_price)
    where=" WHERE "+" AND ".join(clauses) if clauses else ""
    args=tuple(params)
    with connect() as c:
        if color or graphic or cargo:
            candidates=c.execute("SELECT * FROM products"+where+" ORDER BY posted_at DESC NULLS LAST,id",args).fetchall()
            filtered=[]
            for row in candidates:
                v=catalog_facts(row)
                if (not color or (color_group(v["color"])==color if color in ("black","blue","white","camo","other","unknown") else v["color"]==color)) and (not graphic or v["graphic"]==graphic) and (not cargo or v["cargo"]==cargo):filtered.append(row)
            total=len(filtered);rows=filtered[offset:offset+limit]
        else:
            total=c.execute("SELECT count(*) AS n FROM products"+where,args).fetchone()["n"]
            rows=c.execute("SELECT * FROM products"+where+" ORDER BY posted_at DESC NULLS LAST,id LIMIT %s OFFSET %s",args+(limit,offset)).fetchall()
    return {"total":total,"items":[{**r,"vision_media_hash":media_hash(r["media"]),"vision_current":{**verified_facts(r),**({"cargo":r["vision_verified"]["cargo"]} if isinstance(r.get("vision_verified"),dict) and r["vision_verified"].get("media_hash")==media_hash(r["media"]) and "cargo" in r["vision_verified"] else {})},"vision_catalog":catalog_facts(r)} for r in rows]}

class CatalogReviewIn(BaseModel):
    apply_sold:bool=False
    apply_available:bool=False

@app.post("/api/admin/catalog-review",dependencies=[Depends(admin)])
def check_catalog(p:CatalogReviewIn):
    return catalog_report(p.apply_sold,p.apply_available)

@app.patch("/api/admin/products/{pid}",dependencies=[Depends(admin)])
def update_product(pid:str,p:ProductUpdate):
    with connect() as c:
        old=c.execute("SELECT * FROM products WHERE id=%s FOR UPDATE",(pid,)).fetchone()
        if not old:raise HTTPException(404,"Product not found")
        if old["status"]=="reserved":raise HTTPException(409,"Resolve pending order first")
        if p.status=="available" and (not p.price or not p.name.strip() or not local_images(old,MEDIA)):
            raise HTTPException(422,"Available products need confirmed price, name and an image")
        if p.status=="available" and (old["status"]=="sold" or old["inferred_status"]=="sold" or extract(old["caption"])["inferred_status"]=="sold"):
            raise HTTPException(422,"Caption or inventory says SOLD; do not reopen automatically")
        if p.status=="sold" and (not p.price or not p.name.strip()):raise HTTPException(422,"Sold archive requires a name and price; use hidden if unknown")
        c.execute("""UPDATE products SET name=%s,category=%s,price=%s,size=%s,measurements=%s,condition=%s,material=%s,status=%s,updated_at=now() WHERE id=%s""",
            (p.name.strip(),p.category,p.price,p.size,Jsonb(p.measurements),p.condition,p.material,p.status,pid))
    return {"ok":True}

@app.post("/api/admin/parse",dependencies=[Depends(admin)])
def parse_caption(p:CaptionIn):
    return extract(p.caption)

@app.post("/api/admin/products/{pid}/ai",dependencies=[Depends(admin)])
def ai_product(pid:str):
    with connect() as c:
        row=c.execute("SELECT caption,ai_suggestion FROM products WHERE id=%s",(pid,)).fetchone()
    if not row:raise HTTPException(404,"Product not found")
    if not admin_v31_ai_enabled():raise HTTPException(409,"AI is disabled in Settings")
    try:result=preserve_history(suggest(row["caption"]),row["ai_suggestion"])
    except Exception:raise HTTPException(503,"Ollama unavailable or invalid response. Start AI profile and download model.")
    with connect() as c:
        c.execute("UPDATE products SET ai_suggestion=%s WHERE id=%s AND caption=%s",(Jsonb(result),pid,row["caption"]))
    return {"suggestion":result,"review_required":True}

class VisionReview(BaseModel):
    color:Literal["black","blue","gray","white","brown","beige","green","red","yellow","orange","pink","purple","multicolor","other","unknown","camo"]
    graphic:Literal["present","plain","unknown"]
    cargo:Literal["present","absent","unknown"]|None=None
    media_hash:str

@app.post("/api/admin/products/{pid}/vision",dependencies=[Depends(admin)])
def vision_product(pid:str):
    if not admin_v31_ai_enabled():raise HTTPException(409,"AI is disabled in Settings")
    with connect() as c:
        row=c.execute("SELECT media,vision_suggestion FROM products WHERE id=%s",(pid,)).fetchone()
    if not row:raise HTTPException(404,"Product not found")
    try:result=vision_preview(row["media"],cached=row["vision_suggestion"])
    except Exception:raise HTTPException(503,"Vision failed; check Ollama and local images")
    with connect() as c:
        if c.execute("UPDATE products SET vision_suggestion=%s WHERE id=%s AND media=%s",(Jsonb(result),pid,Jsonb(row["media"]))).rowcount!=1:
            raise HTTPException(409,"Media changed; retry")
    return {"suggestion":result}

@app.put("/api/admin/products/{pid}/vision",dependencies=[Depends(admin)])
def confirm_vision(pid:str,p:VisionReview):
    with connect() as c:
        row=c.execute("SELECT media,vision_verified FROM products WHERE id=%s FOR UPDATE",(pid,)).fetchone()
        if not row:raise HTTPException(404,"Product not found")
        if p.media_hash!=media_hash(row["media"]):raise HTTPException(409,"Media changed; reopen product")
        if not any(m.get("type")=="image" for m in row["media"]):raise HTTPException(422,"No product image")
        data=p.model_dump(exclude_none=True)
        old=row.get("vision_verified") or {}
        if p.cargo is None and old.get("media_hash")==p.media_hash and "cargo" in old:data["cargo"]=old["cargo"]
        c.execute("UPDATE products SET vision_verified=%s WHERE id=%s",(Jsonb(data),pid))
    return {"verified":data}

@app.post("/api/orders",status_code=201)
def order(p:OrderIn):
    raise HTTPException(410,"BENLY chỉ nhận thanh toán trước. Vui lòng đăng nhập và thanh toán qua V4.")

@app.get("/api/admin/orders",dependencies=[Depends(admin)])
def orders(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
    with connect() as c:
        return c.execute("""SELECT o.*, COALESCE((SELECT jsonb_agg(jsonb_build_object('product_id',i.product_id,'price',i.price)) FROM order_items i WHERE i.order_id=o.id),'[]'::jsonb) AS items FROM orders o ORDER BY created_at DESC LIMIT %s OFFSET %s""",(limit,offset)).fetchall()

@app.patch("/api/admin/orders/{oid}",dependencies=[Depends(admin)])
def change_order(oid:UUID,p:OrderState):
    with connect() as c:
        row=c.execute("SELECT status,payment_method FROM orders WHERE id=%s FOR UPDATE",(oid,)).fetchone()
        if not row:raise HTTPException(404,"Order not found")
        if row["status"]!="pending":raise HTTPException(409,"Order already resolved")
        if row["payment_method"]!="cod" or p.status!="cancelled":raise HTTPException(409,"Không xác nhận đơn chưa thanh toán; có thể hủy đơn COD cũ")
        ids=[x["product_id"] for x in c.execute("SELECT product_id FROM order_items WHERE order_id=%s ORDER BY product_id",(oid,)).fetchall()]
        rows=c.execute("SELECT id,status,inferred_status FROM products WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(ids,)).fetchall()
        if any(x["status"]!="reserved" for x in rows):raise HTTPException(409,"Reservation conflict")
        if p.status=="confirmed" and any(x["inferred_status"]=="sold" for x in rows):raise HTTPException(409,"Instagram báo đã bán; kiểm tra đơn trước khi xác nhận")
        c.execute("UPDATE orders SET status=%s WHERE id=%s",(p.status,oid))
        c.execute("UPDATE products SET status=CASE WHEN %s OR inferred_status='sold' THEN 'sold' ELSE 'available' END,updated_at=now() WHERE id=ANY(%s)",(p.status=="confirmed",ids))
    return {"ok":True}

@app.get("/")
@app.get("/index.html")
def storefront():return FileResponse(ROOT/"index.html")
@app.get("/admin")
@app.get("/admin.html")
@app.get("/v3-admin.html")
def dashboard():return FileResponse(ROOT/"v3-admin.html")
@app.get("/{filename}")
def static_file(filename:str):
    if filename not in {"app.js","products.js","style.css","v3-store.js","v3-admin.js","v31-admin.css"}:raise HTTPException(404)
    return FileResponse(ROOT/filename)
app.mount("/assets",StaticFiles(directory=ROOT/"assets"),name="assets")
def media_file(filename:str):
    path=(MEDIA/filename).resolve()
    if path.parent!=MEDIA.resolve() or not path.is_file(): raise HTTPException(404)
    if path.suffix.lower() not in (".jpg",".jpeg",".png",".webp",".gif",".mp4",".mov",".avif"): raise HTTPException(404)
    return FileResponse(path)
@app.get("/media/{filename}")
def public_media(filename:str):
    with connect() as c:
        row=c.execute("SELECT 1 FROM products WHERE status IN ('available','sold','reserved') AND media @> %s LIMIT 1",(Jsonb([{"url":"/media/"+filename}]),)).fetchone()
    if not row: raise HTTPException(404)
    return media_file(filename)
@app.get("/api/admin/media/{filename}",dependencies=[Depends(admin)])
def private_media(filename:str):
    response=media_file(filename)
    response.headers["Cache-Control"]="no-store"
    return response
@app.get("/api/admin/commerce",dependencies=[Depends(admin)])
def commerce_summary():
    with connect() as c:
        return {"accounts":c.execute("SELECT count(*) AS n FROM customer_accounts").fetchone()["n"],
                "wallet_balance":c.execute("SELECT COALESCE(sum(amount),0) AS n FROM wallet_ledger").fetchone()["n"],
                "paid_orders":c.execute("SELECT count(*) AS n,COALESCE(sum(amount),0) AS amount FROM orders WHERE payment_status='paid' AND status='confirmed'").fetchone(),
                "payment_review":c.execute("SELECT count(*) AS n FROM payment_intents WHERE status='review' OR (status='pending' AND payment_error IS NOT NULL)").fetchone()["n"],
                "payments":c.execute("""SELECT p.code,p.kind,p.amount,p.status,p.order_id,p.created_at,p.paid_at,p.provider_link_id,p.provider_status,p.received_amount,p.payment_error,p.provider_checked_at,o.reserve_until
                   FROM payment_intents p LEFT JOIN orders o ON o.id=p.order_id
                   ORDER BY CASE WHEN p.status='review' OR (p.status='pending' AND p.payment_error IS NOT NULL) THEN 0 ELSE 1 END,p.created_at DESC LIMIT 100""").fetchall(),
                "shipment_retry":c.execute("SELECT count(*) AS n FROM orders WHERE shipment_status='retry_required' OR shipment_error IS NOT NULL").fetchone()["n"],
                "mail_retry":c.execute("SELECT count(*) AS n FROM mail_outbox WHERE sent_at IS NULL AND attempts>0").fetchone()["n"]}

class PaymentResolution(BaseModel):
    action:Literal["no_money_release","refund_recorded"]
    reference:str=Field(min_length=4,max_length=160)
    note:str=Field(min_length=10,max_length=800)
    amount:int|None=Field(default=None,gt=0)

@app.get("/api/admin/payments/{code}/audit",dependencies=[Depends(admin)])
def payment_audit(code:int):
    with connect() as c:
        return {"events":c.execute("SELECT reference,amount,provider_link_id,created_at FROM payment_events WHERE payment_code=%s ORDER BY created_at DESC",(code,)).fetchall(),
                "actions":c.execute("SELECT action,reference,note,amount,created_at FROM payment_actions WHERE payment_code=%s ORDER BY created_at DESC",(code,)).fetchall()}

@app.post("/api/admin/payments/{code}/reconcile",dependencies=[Depends(admin)])
def admin_reconcile(code:int):
    reconcile_payment(code)
    return {"ok":True}

@app.post("/api/admin/payments/{code}/resolve",dependencies=[Depends(admin)])
def admin_resolve(code:int,data:PaymentResolution):
    # Explicit operator attestation after checking payOS and bank statement.
    # This endpoint records reality only; it never initiates a bank transfer.
    with connect() as c:
        p=c.execute("SELECT * FROM payment_intents WHERE code=%s FOR UPDATE",(code,)).fetchone()
        if not p:raise HTTPException(404,"Không tìm thấy giao dịch")
        if p["status"]=="refunded":raise HTTPException(409,"Đã ghi nhận hoàn tiền")
        if p["kind"]!="order":raise HTTPException(409,"Giao dịch số dư cần đối soát riêng")
        order=c.execute("SELECT * FROM orders WHERE id=%s FOR UPDATE",(p["order_id"],)).fetchone()
        if data.action=="no_money_release":
            if p["status"] not in ("pending","review") or (p["received_amount"] or 0)>0 or not order or order["status"]!="pending":
                raise HTTPException(409,"Không thể mở bán lại nếu đã nhận hoặc có dấu hiệu nhận tiền")
            if c.execute("SELECT 1 FROM payment_events WHERE payment_code=%s AND amount>0 LIMIT 1",(code,)).fetchone():raise HTTPException(409,"Đã có thông báo giao dịch; phải đối soát hoặc hoàn tiền")
            if order["reserve_until"] is None or c.execute("SELECT %s>now() AS active",(order["reserve_until"],)).fetchone()["active"]:
                raise HTTPException(409,"Phiên thanh toán vẫn còn hiệu lực")
            release_order(c,p["order_id"])
            c.execute("UPDATE payment_intents SET status='expired',payment_error=NULL WHERE code=%s",(code,))
        else:
            if p["status"] not in ("paid","review") or not data.amount: raise HTTPException(409,"Chỉ ghi nhận khoản tiền thực tế đã hoàn")
            # Require the whole observed amount for this full-refund workflow.
            expected=p["received_amount"] or (p["amount"] if p["status"]=="paid" else None)
            if expected is None or expected<=0 or data.amount!=expected:raise HTTPException(409,"Số tiền hoàn phải bằng số tiền thực nhận đã đối soát")
            if order and order["tracking_code"] and order["shipment_status"] not in ("cancel","returned","lost","damage","delivered"):
                raise HTTPException(409,"Xử lý vận đơn trên GHN trước khi ghi nhận hoàn tiền")
            if c.execute("SELECT 1 FROM payment_actions WHERE reference=%s AND action='refund_recorded'",(data.reference.strip(),)).fetchone():raise HTTPException(409,"Mã giao dịch hoàn tiền đã dùng")
            if order and order["status"]=="pending":release_order(c,p["order_id"])
            c.execute("UPDATE orders SET status='cancelled',payment_status='refunded' WHERE id=%s",(p["order_id"],))
            c.execute("UPDATE payment_intents SET status='refunded',payment_error=NULL WHERE code=%s",(code,))
            # Confirmed SOLD products are NOT reopened: inspect returned garment first.
        c.execute("INSERT INTO payment_actions(payment_code,action,reference,note,amount) VALUES(%s,%s,%s,%s,%s)",(code,data.action,data.reference.strip(),data.note.strip(),data.amount))
    return {"ok":True}

@app.get("/api/admin/customer-accounts",dependencies=[Depends(admin)])
def registered_customers(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
    with connect() as c:
        return c.execute("SELECT a.id,a.email,a.name,a.created_at,d.phone,d.province_name,d.ward_name FROM customer_accounts a LEFT JOIN customer_addresses d ON d.customer_id=a.id ORDER BY a.created_at DESC LIMIT %s OFFSET %s",(limit,offset)).fetchall()


@app.post("/api/admin/orders/{oid}/shipping/retry",dependencies=[Depends(admin)])
def retry_shipping(oid:UUID):
    with connect() as c:
        row=c.execute("UPDATE orders SET shipment_checked_at=NULL WHERE id=%s AND status='confirmed' AND payment_status='paid' RETURNING id",(oid,)).fetchone()
        if not row: raise HTTPException(409,"Chỉ xử lý vận đơn của đơn đã thanh toán")
    return {"ok":True}

@app.post("/api/admin/orders/{oid}/shipping/packed",dependencies=[Depends(admin)])
def mark_packed(oid:UUID):
    with connect() as c:
        row=c.execute("UPDATE orders SET packed_at=COALESCE(packed_at,now()) WHERE id=%s AND status='confirmed' AND payment_status='paid' RETURNING id",(oid,)).fetchone()
        if not row: raise HTTPException(409,"Đơn chưa được thanh toán")
    return {"ok":True}

@app.post("/api/admin/orders/{oid}/shipping/label",dependencies=[Depends(admin)])
def label(oid:UUID):
    with connect() as c:
        row=c.execute("SELECT tracking_code FROM orders WHERE id=%s AND payment_status='paid'",(oid,)).fetchone()
    if not row or not row["tracking_code"]: raise HTTPException(409,"Chưa có mã vận đơn GHN")
    return {"url":shipping_label(row["tracking_code"])}

@app.get("/api/admin/readiness",dependencies=[Depends(admin)])
def readiness():
    with connect() as c:
        pending=c.execute("SELECT count(*) AS n FROM payment_intents WHERE status='review' OR payment_error IS NOT NULL AND status='pending'").fetchone()["n"]
        held=c.execute("SELECT count(*) AS n FROM orders WHERE status='pending' AND reserve_until<=now()").fetchone()["n"]
    return {"version":"5.0","production":production,"checkout_enabled":accepting_orders(),"pilot_enabled":pilot_mode(),"shipment_create_enabled":shipment_create_enabled(),"payos_configured":payos_ready(),"ghn_configured":bool(config_on("GHN_ENABLED") and os.getenv("GHN_TOKEN") and os.getenv("GHN_SHOP_ID")),"smtp_configured":mail_ready(),"secure_cookie":config_on("BENLY_SECURE_COOKIE"),"email_required":config_on("BENLY_REQUIRE_VERIFIED_EMAIL"),"instagram_configured":bool(os.getenv("IG_ACCESS_TOKEN")),"try_on_enabled":config_on("BENLY_VTO_ENABLED"),"overdue_reservations":held,"payments_attention":pending}
