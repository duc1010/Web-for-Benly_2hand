"""Local-only admin tools. All routes are protected by the parent app."""
import os
import re
import hashlib
import subprocess
import sys
import threading
from pathlib import Path
from uuid import uuid4
from typing import Literal
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb
from backend.db import connect
from backend.catalog_review import local_images
from backend.instagram import enabled as sync_enabled

router=APIRouter(prefix="/api/admin")
IMPORT=Path(os.getenv("IMPORT_ROOT","/imports")).resolve()
MEDIA=Path(os.getenv("MEDIA_ROOT","/data/media"))
import_lock=threading.Lock()

def ai_enabled():
    with connect() as c:
        row=c.execute("SELECT value FROM app_settings WHERE key='ai_enabled'").fetchone()
    return bool(row and row["value"] is True)

@router.get("/summary")
def summary():
    with connect() as c:
        counts={r["status"]:r["n"] for r in c.execute("SELECT status,count(*) AS n FROM products GROUP BY status").fetchall()}
        orders={r["status"]:r["n"] for r in c.execute("SELECT status,count(*) AS n FROM orders GROUP BY status").fetchall()}
        value=c.execute("SELECT COALESCE(sum(i.price),0) AS n FROM order_items i JOIN orders o ON o.id=i.order_id WHERE o.status='confirmed'").fetchone()["n"]
        customers=c.execute("SELECT count(DISTINCT lower(trim(contact))) AS n FROM orders").fetchone()["n"]
    return {"products":counts,"orders":orders,"confirmed_order_value":value,"customers":customers,"source":"benly_2hand","auto_sync":sync_enabled()}

class Settings(BaseModel):
    ai_enabled:bool

@router.get("/settings")
def settings():
    return {"ai_enabled":ai_enabled(),"model":os.getenv("OLLAMA_MODEL","qwen3:4b"),"auto_sync":sync_enabled()}

@router.put("/settings")
def set_settings(p:Settings):
    with connect() as c:c.execute("INSERT INTO app_settings(key,value) VALUES ('ai_enabled',%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",(Jsonb(p.ai_enabled),))
    return settings()

@router.post("/upload-image")
async def upload(request:Request):
    limit=10*1024*1024
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>limit:raise HTTPException(413,"Maximum image size is 10 MB")
    # Decode actual raster contents, not just a supplied extension.
    from PIL import Image, ImageOps, UnidentifiedImageError
    from io import BytesIO
    try:
        with Image.open(BytesIO(data)) as im:
            if im.format not in {"JPEG","PNG","WEBP"} or im.width*im.height>25_000_000:raise ValueError("Unsupported image")
            im=ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1600,1600))
            out=BytesIO()
            im.save(out,format="WEBP",quality=87)
            payload=out.getvalue()
    except (OSError,ValueError,UnidentifiedImageError,Image.DecompressionBombError):
        raise HTTPException(422,"Invalid JPEG, PNG or WebP image")
    filename=hashlib.sha256(payload).hexdigest()+".webp"
    MEDIA.mkdir(parents=True,exist_ok=True)
    (MEDIA/filename).write_bytes(payload)
    return {"url":"/media/"+filename,"type":"image"}

class Manual(BaseModel):
    name:str=Field(min_length=1,max_length=200)
    category:str=Field(default="",max_length=50)
    price:int|None=Field(default=None,gt=0,le=100000000)
    size:str=Field(default="",max_length=80)
    condition:str=Field(default="",max_length=100)
    material:str=Field(default="",max_length=300)
    caption:str=Field(default="",max_length=12000)
    measurements:dict=Field(default_factory=dict)
    images:list[str]=Field(default_factory=list,max_length=15)

@router.post("/manual-product",status_code=201)
def manual(p:Manual):
    if not p.name.strip():raise HTTPException(422,"Name required")
    for url in p.images:
        if not re.fullmatch(r"/media/[a-f0-9]{64}\.webp",url) or not (MEDIA/url.split("/")[-1]).is_file():
            raise HTTPException(422,"Upload a valid image first")
    key=uuid4().hex;pid="manual_"+key
    with connect() as c:
        c.execute("""INSERT INTO products(id,source_account,source_type,source_key,name,category,price,size,condition,material,caption,measurements,media)
        VALUES (%s,'benly_2hand','manual',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(pid,key,p.name.strip(),p.category,p.price,p.size,p.condition,p.material,p.caption,Jsonb(p.measurements),Jsonb([{"url":u,"type":"image"} for u in p.images])))
    return {"id":pid,"status":"review"}

class Bulk(BaseModel):
    ids:list[str]=Field(min_length=1,max_length=100)
    status:Literal["available","sold","hidden","review"]

@router.post("/bulk-status")
def bulk(p:Bulk):
    ids=sorted(set(p.ids));changed=[];skipped=[]
    with connect() as c:
        rows=c.execute("SELECT * FROM products WHERE id=ANY(%s) ORDER BY id FOR UPDATE",(ids,)).fetchall()
        found={r["id"] for r in rows}
        skipped.extend({"id":i,"reason":"not found"} for i in ids if i not in found)
        for r in rows:
            reason=None
            if r["status"]=="reserved":reason="pending order"
            elif p.status in {"available","sold"} and (not r["name"].strip() or not r["price"]):reason="missing name or price"
            elif p.status=="available" and (r["status"]=="sold" or r["inferred_status"]=="sold"):reason="SOLD conflict; review individually"
            elif p.status=="available" and not local_images(r,MEDIA):reason="missing image"
            if reason:skipped.append({"id":r["id"],"reason":reason})
            else:changed.append(r["id"])
        if changed:c.execute("UPDATE products SET status=%s,updated_at=now() WHERE id=ANY(%s)",(p.status,changed))
    return {"changed":len(changed),"skipped":skipped}

@router.get("/import-folders")
def folders():
    if not IMPORT.is_dir():return {"folders":[]}
    return {"folders":[p.name for p in sorted(IMPORT.iterdir()) if p.is_dir() and p.resolve().is_relative_to(IMPORT)]}

class ImportRequest(BaseModel):
    folder:str=Field(min_length=1,max_length=200)
    account:Literal["benly_2hand"]
    dry_run:bool=True

@router.post("/import")
def run_import(p:ImportRequest):
    root=(IMPORT/p.folder).resolve()
    if root==IMPORT or not root.is_relative_to(IMPORT) or not root.is_dir():raise HTTPException(422,"Choose an extracted folder inside imports")
    if not import_lock.acquire(blocking=False):raise HTTPException(409,"Another import is running")
    run_id=uuid4();status="failed";report=""
    try:
        with connect() as c:c.execute("INSERT INTO import_runs(id,folder,mode,status) VALUES (%s,%s,%s,'running')",(run_id,p.folder,"preview" if p.dry_run else "import"))
        cmd=[sys.executable,"-m","backend.import_ig",str(root),"--account",p.account]
        if p.dry_run:cmd.append("--dry-run")
        try:
            result=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=1800)
            status="success" if result.returncode==0 else "failed"
            report=(result.stdout+"\n"+result.stderr)[-12000:]
        except subprocess.TimeoutExpired:report="Import timed out. Check catalog and retry; reviewed data is preserved."
        except OSError:report="Could not start importer"
        with connect() as c:c.execute("UPDATE import_runs SET status=%s,report=%s,finished_at=now() WHERE id=%s",(status,report,run_id))
        return {"id":str(run_id),"status":status,"report":report}
    finally:import_lock.release()

@router.get("/import-runs")
def runs():
    with connect() as c:return c.execute("SELECT * FROM import_runs ORDER BY started_at DESC LIMIT 30").fetchall()

@router.get("/customers")
def customers(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
    with connect() as c:return c.execute("""SELECT lower(trim(contact)) AS contact_key,
        (array_agg(customer ORDER BY created_at DESC))[1] AS customer,
        (array_agg(contact ORDER BY created_at DESC))[1] AS contact,
        count(*) AS orders,max(created_at) AS last_order
        FROM orders GROUP BY lower(trim(contact)) ORDER BY last_order DESC,contact_key LIMIT %s OFFSET %s""",(limit,offset)).fetchall()

@router.get("/snapshot")
def snapshot():
    # Logical JSON export, not a complete database/media backup.
    with connect() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        tables={t:c.execute("SELECT * FROM "+t).fetchall() for t in ("products","orders","order_items","app_settings","import_runs","ig_links","ig_sync_runs")}
    return JSONResponse(jsonable_encoder({"version":"3.1","created_at":datetime.now(timezone.utc),"tables":tables}),headers={"Content-Disposition":"attachment; filename=benly-snapshot.json","Cache-Control":"no-store"})
