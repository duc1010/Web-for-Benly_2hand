"""Read-only Meta Instagram integration. No token is returned to the browser."""
import os
import re
import hashlib
import tempfile
import shutil
import json
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from datetime import datetime,timezone,timedelta
from uuid import uuid4
import httpx
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel
from psycopg.types.json import Jsonb
from backend.db import connect
from backend.parser import extract, held_caption
from backend.stock_policy import classify
from backend.catalog_review import local_images

ACCOUNT="benly_2hand"
MEDIA=Path(os.getenv("MEDIA_ROOT","/data/media"))
router=APIRouter(prefix="/api/admin/instagram")
FIELDS="id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,children{id,media_type,media_url,thumbnail_url}"
LOCK=324823101
class SyncError(Exception):pass

def config():
    token=os.getenv("IG_ACCESS_TOKEN","").strip()
    version=os.getenv("IG_API_VERSION","v27.0")
    if not token:raise SyncError("Chưa cấu hình IG_ACCESS_TOKEN trong .env.")
    if not re.fullmatch(r"v\d{2}\.\d",version):raise SyncError("IG_API_VERSION không hợp lệ.")
    return token,version

def login_mode():
    mode=os.getenv("IG_LOGIN_MODE","unified").strip().lower()
    if mode not in {"unified","instagram"}:raise SyncError("IG_LOGIN_MODE không hợp lệ.")
    return mode

def graph(path,params=None):
    token,version=config()
    try:
        host="graph.facebook.com" if login_mode()=="unified" else "graph.instagram.com"
        r=httpx.get("https://"+host+"/"+version+"/"+path,params=params,
            headers={"Authorization":"Bearer "+token},timeout=25,follow_redirects=False)
        d=r.json()
    except (httpx.HTTPError,ValueError):
        raise SyncError("Không kết nối được Meta Graph API.") from None
    if not r.is_success or not isinstance(d,dict) or "error" in d:
        err=d.get("error",{}) if isinstance(d,dict) else {}
        code=err.get("code")
        raise SyncError("Meta API từ chối yêu cầu (HTTP "+str(r.status_code)+", code "+str(code if isinstance(code,int) else "?")+"). Kiểm tra token/quyền/phiên bản.") 
    return d

def identity():
    if login_mode()=="instagram":
        d=graph("me",{"fields":"user_id,username"})
        uid=str(d.get("user_id") or d.get("id") or "")
        if str(d.get("username","")).lower()!=ACCOUNT or not uid.isdigit():
            raise SyncError("Token không thuộc @benly_2hand hoặc không đọc được ID.")
        return {"username":ACCOUNT,"id":uid}
    # Unified Login / SUAT: /me identifies the system user, not Instagram.
    configured=os.getenv("IG_ACCOUNT_ID","").strip()
    if configured and not configured.isdigit():raise SyncError("IG_ACCOUNT_ID phải là ID số của Instagram.")
    if configured:
        ids=[configured]
    else:
        ids=[];after=None
        for _ in range(10):
            params={"fields":"id,username","limit":50}
            if after:params["after"]=after
            d=graph("me/assigned_instagram_accounts",params)
            for item in d.get("data",[]):
                if not isinstance(item,dict):continue
                uid=str(item.get("id") or "")
                if uid.isdigit() and str(item.get("username","")).lower() in {"",ACCOUNT}:ids.append(uid)
            paging=d.get("paging") or {}
            after=(paging.get("cursors") or {}).get("after")
            if not paging.get("next") or not after:break
    for uid in dict.fromkeys(ids):
        d=graph(uid,{"fields":"id,username"})
        if str(d.get("username","")).lower()==ACCOUNT and str(d.get("id",""))==uid:
            return {"username":ACCOUNT,"id":uid}
    raise SyncError("Không tìm thấy @benly_2hand trong tài sản được cấp. Kiểm tra instagram_basic và tài khoản Instagram đã gán.")

def timestamp(v):
    try:
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (ValueError,TypeError):return None

def allowed_cdn(url):
    try:
        p=urlsplit(url)
        host=p.hostname or ""
        return p.scheme=="https" and p.port in (443,None) and not p.username and not p.password and any(host==d or host.endswith("."+d) for d in ("cdninstagram.com","fbcdn.net","fbsbx.com"))
    except ValueError:return False

def download(url,kind):
    if not isinstance(url,str) or not allowed_cdn(url):return None
    cap=50*1024*1024 if kind=="video" else 15*1024*1024
    tmp=None
    try:
        with httpx.stream("GET",url,timeout=40,follow_redirects=False) as r:
            if r.status_code!=200:return None
            mime=r.headers.get("content-type","").split(";")[0].lower()
            ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","video/mp4":".mp4"}.get(mime)
            if not ext or (kind=="video")!=(ext==".mp4"):return None
            if int(r.headers.get("content-length","0"))>cap:return None
            MEDIA.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=MEDIA,suffix=".part",delete=False) as f:
                tmp=Path(f.name);h=hashlib.sha256();n=0
                for chunk in r.iter_bytes():
                    n+=len(chunk)
                    if n>cap:return None
                    h.update(chunk);f.write(chunk)
            if not n:return None
            if kind=="image":
                from PIL import Image
                with Image.open(tmp) as im:im.verify()
            filename=h.hexdigest()+ext
            dest=MEDIA/filename
            if not dest.exists():tmp.replace(dest)
            return {"url":"/media/"+filename,"type":kind}
    except (httpx.HTTPError,OSError,ValueError):return None
    finally:
        if tmp:tmp.unlink(missing_ok=True)

def media_items(post):
    children=post.get("children") or {}
    nodes=children.get("data",[]) if post.get("media_type")=="CAROUSEL_ALBUM" else [post]
    out=[];missing=0 if nodes else 1
    if children.get("paging",{}).get("next"):missing+=1
    for node in nodes:
        kind="video" if node.get("media_type")=="VIDEO" else "image"
        m=download(node.get("media_url"),kind)
        if m:out.append(m)
        else:missing+=1
        if kind=="video" and node.get("thumbnail_url"):
            m=download(node["thumbnail_url"],"image")
            if m:out.append(m)
    return out,missing

def enabled():
    with connect() as c:
        row=c.execute("SELECT value FROM app_settings WHERE key='ig_sync_enabled'").fetchone()
    return bool(row and row["value"] is True)

def interval():
    try:return max(15,min(1440,int(os.getenv("IG_SYNC_MINUTES","30"))))
    except ValueError:return 30

def collect(uid,days=30,progress=None):
    # Recent-window reconciliation, bounded; no untrusted paging URL or token forwarding.
    cutoff=datetime.now(timezone.utc)-timedelta(days=days) if days is not None else None
    after=None;seen=set();posts=[];complete=False
    for page in range(100 if days is None else 20):
        params={"fields":FIELDS,"limit":50}
        if after:params["after"]=after
        d=graph(uid+"/media",params)
        data=d.get("data")
        if not isinstance(data,list):raise SyncError("Meta trả dữ liệu media không đúng cấu trúc.")
        old=False
        for p in data:
            ts=timestamp(p.get("timestamp"))
            if not ts:continue
            if cutoff is not None and ts<cutoff:old=True;continue
            mid=str(p.get("id",""))
            if mid.isdigit() and mid not in seen:seen.add(mid);posts.append(p)
        if progress:progress({"phase":"scan","pages":page+1,"scanned":len(posts)})
        paging=d.get("paging") or {}
        after=(paging.get("cursors") or {}).get("after")
        if not paging.get("next") or not data:complete=True;break
        # Do not assume order: continue paging up to the cap, including older posts.
        if cutoff is not None and old and all(timestamp(p.get("timestamp")) and timestamp(p["timestamp"])<cutoff for p in data):
            complete=True;break
        if not after:break
    return posts,complete

def choose_match(c,caption,posted):
    if not caption.strip() or not posted:return None
    rows=c.execute("""SELECT p.* FROM products p WHERE p.source_type='export' AND p.posted_at=%s AND p.caption=%s
        AND NOT EXISTS (SELECT 1 FROM ig_links l WHERE l.product_id=p.id) LIMIT 2 FOR UPDATE""",(posted,caption)).fetchall()
    return rows[0] if len(rows)==1 else None

def next_status(old,parsed,changed):
    if old in {"reserved","hidden","sold"}:return old
    if old=="available" and parsed["inferred_status"]=="sold":return "sold"
    if old=="available" and changed:return "review"
    return old

def auto_publish():
    with connect() as c:
        row=c.execute("SELECT value FROM app_settings WHERE key='ig_auto_publish'").fetchone()
    return bool(row and row["value"] is True)

def media_signature(post):
    children=post.get("children") or {}
    nodes=children.get("data",[]) if post.get("media_type")=="CAROUSEL_ALBUM" else [post]
    return hashlib.sha256(json.dumps([[str(n.get("id","")),n.get("media_type")] for n in nodes]).encode()).hexdigest()

def upsert(c,post,media,missing,allow_available=False):
    mid=str(post["id"]);caption=str(post.get("caption") or "")
    posted=timestamp(post.get("timestamp"));parsed=extract(caption)
    signature=media_signature(post) if not missing else ""
    existing=c.execute("SELECT p.* FROM products p JOIN ig_links l ON l.product_id=p.id WHERE l.graph_id=%s FOR UPDATE OF p",(mid,)).fetchone()
    if not existing:existing=choose_match(c,caption,posted)
    url=post.get("permalink")
    if not isinstance(url,str) or not url.startswith("https://www.instagram.com/"):url=None
    if existing:
        pid=existing["id"]
        c.execute("INSERT INTO ig_links(graph_id,product_id) VALUES (%s,%s) ON CONFLICT(graph_id) DO NOTHING",(mid,pid))
        changed=existing["caption"]!=caption
        status=next_status(existing["status"],parsed,changed)
        if existing["status"]=="available" and held_caption(caption):status="review"
        update_review=existing["status"]=="review"
        # Never overwrite previously verified price/size merely because a caption changed.
        merged=media if media and not missing else existing["media"] or media
        # Apply policy to incoming graph posts, not protected inventory.
        if existing["status"]=="review" and existing["source_type"] in ("graph","export"):
            candidate={**existing,**(parsed if changed else {}),"caption":caption,"inferred_status":parsed["inferred_status"],"media":merged}
            if local_images(candidate,MEDIA) and not missing:
                # Existing review facts may include manual corrections; preserve them.
                status=classify(candidate,allow_available)
        c.execute("""UPDATE products SET caption=%s,media=%s,source_url=%s,inferred_status=%s,status=%s,
            name=%s,category=%s,price=%s,size=%s,measurements=%s,condition=%s,updated_at=now() WHERE id=%s""",
            (caption,Jsonb(merged),url,parsed["inferred_status"],status,
            parsed["name"] if update_review and changed else existing["name"],
            parsed["category"] if update_review and changed else existing["category"],
            parsed["price"] if update_review and changed else existing["price"],
            parsed["size"] if update_review and changed else existing["size"],
            Jsonb(parsed["measurements"] if update_review and changed else existing["measurements"]),
            parsed["condition"] if update_review and changed else existing["condition"],pid))
        if signature:c.execute("UPDATE ig_links SET media_signature=%s WHERE graph_id=%s",(signature,mid))
        if update_review and changed:c.execute("UPDATE products SET material=%s WHERE id=%s",(parsed["material"],pid))
        return "updated" if changed else "seen",status=="sold" and existing["status"]!="sold",existing["status"]=="reserved" and parsed["inferred_status"]=="sold"
    pid="ig_"+mid
    c.execute("""INSERT INTO products(id,source_account,source_type,source_key,caption,posted_at,name,category,price,size,measurements,condition,media,source_url,inferred_status)
        VALUES (%s,'benly_2hand','graph',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (pid,mid,caption,posted,parsed["name"],parsed["category"],parsed["price"],parsed["size"],Jsonb(parsed["measurements"]),parsed["condition"],Jsonb(media),url,parsed["inferred_status"]))
    c.execute("INSERT INTO ig_links(graph_id,product_id,media_signature) VALUES (%s,%s,%s)",(mid,pid,signature))
    candidate={**parsed,"caption":caption,"posted_at":posted,"media":media}
    status=classify(candidate,allow_available and not missing) if local_images(candidate,MEDIA) else "review"
    c.execute("UPDATE products SET material=%s,status=%s WHERE id=%s",(parsed["material"],status,pid))
    return "new",status=="sold",False

def sync(mode):
    with connect() as lock:
        if not lock.execute("SELECT pg_try_advisory_lock(%s) AS ok",(LOCK,)).fetchone()["ok"]:raise SyncError("Đang có phiên đồng bộ khác.")
        run=uuid4();state="failed";report={}
        try:
            with connect() as c:c.execute("INSERT INTO ig_sync_runs(id,mode,status) VALUES (%s,%s,'running')",(run,mode))
            def progress(report):
                with connect() as c:c.execute("UPDATE ig_sync_runs SET report=%s WHERE id=%s",(Jsonb(report),run))
            ident=identity();days=None if mode=="history" else 30
            posts,complete=collect(ident["id"],days,progress)
            allow_available=auto_publish()
            report={"new":0,"updated":0,"seen":0,"auto_sold":0,"reserved_conflict":0,"media_missing":0,"scanned":len(posts),"window_days":days,"complete_window":complete,"phase":"media","processed":0}
            progress(report)
            baseline_used=shutil.disk_usage(MEDIA).used
            for p in posts:
                if mode=="history" and shutil.disk_usage(MEDIA).used-baseline_used>=3*1024**3:
                    report["error"]="Giới hạn tăng dung lượng 3 GiB mỗi lượt lịch sử. Kiểm tra dung lượng Windows rồi chạy tiếp."
                    break
                if shutil.disk_usage(MEDIA).free < 8*1024**3:
                    report["error"]="Dung lượng trống Docker dưới 8 GiB; dừng an toàn. Chạy lại sau khi giải phóng."
                    break
                # Existing complete media can be reused; new posts download only from allowed CDN.
                with connect() as c:
                    old=c.execute("SELECT p.media,p.caption,l.media_signature FROM products p JOIN ig_links l ON l.product_id=p.id WHERE l.graph_id=%s",(str(p["id"]),)).fetchone()
                # Re-fetch if caption changed or no image; preserve local bytes for known complete posts.
                # Also re-fetch albums to recover partial downloads (content hashes deduplicate).
                if old and old["media"] and (old["media_signature"]==media_signature(p) or (p.get("media_type")=="IMAGE" and any(m.get("type")=="image" for m in old["media"]))):
                    media,missing=old["media"],0
                else:media,missing=media_items(p)
                with connect() as c:
                    typ,sold,conflict=upsert(c,p,media,missing,allow_available)
                report[typ]+=1;report["auto_sold"]+=int(sold);report["reserved_conflict"]+=int(conflict);report["media_missing"]+=missing
                report["processed"]+=1
                if report["processed"]%5==0:progress(report)
            report["phase"]="done"
            state="success" if complete and not report.get("error") and not report["media_missing"] and not report["reserved_conflict"] else "partial"
        except SyncError as e:report["error"]=str(e)
        except Exception:report["error"]="Lỗi đồng bộ nội bộ. Kiểm tra cấu hình và database; không ghi token vào log."
        finally:
            with connect() as c:c.execute("UPDATE ig_sync_runs SET status=%s,report=%s,finished_at=now() WHERE id=%s",(state,Jsonb(report),run))
            lock.execute("SELECT pg_advisory_unlock(%s)",(LOCK,))
        return {"status":state,"report":report}

def recover_interrupted():
    with connect() as c:
        if c.execute("SELECT pg_try_advisory_xact_lock(%s) AS ok",(LOCK,)).fetchone()["ok"]:
            c.execute("UPDATE ig_sync_runs SET status='partial',finished_at=now(),report=report || %s WHERE status='running'",(Jsonb({"error":"Phiên bị gián đoạn; có thể chạy lại, dữ liệu đã commit được giữ."}),))

def scheduler(stop):
    last=float("-inf")
    while not stop.wait(30):
        try:
            if os.getenv("IG_ACCESS_TOKEN","").strip() and enabled() and time.monotonic()-last>=interval()*60:
                last=time.monotonic();sync("auto")
        except Exception:pass

@router.get("/status")
def status():
    with connect() as c:
        runs=c.execute("SELECT * FROM ig_sync_runs ORDER BY started_at DESC LIMIT 20").fetchall()
    return {"configured":bool(os.getenv("IG_ACCESS_TOKEN","").strip()),"enabled":enabled(),"auto_publish":auto_publish(),"interval_minutes":interval(),"account":ACCOUNT,"runs":runs}

@router.post("/check")
def check():
    try:return identity()
    except SyncError as e:raise HTTPException(422,str(e))

class Toggle(BaseModel):
    enabled:bool

@router.put("/settings")
def settings(p:Toggle):
    if p.enabled:
        try:identity()
        except SyncError as e:raise HTTPException(422,str(e))
    with connect() as c:c.execute("INSERT INTO app_settings(key,value) VALUES ('ig_sync_enabled',%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",(Jsonb(p.enabled),))
    return {"enabled":p.enabled}

@router.post("/sync")
def manual_sync(history:bool=False):
    try:return sync("history" if history else "manual")
    except SyncError as e:raise HTTPException(409,str(e))

class PublishToggle(BaseModel):
    enabled:bool

@router.put("/publish-policy")
def publish_policy(p:PublishToggle):
    with connect() as c:c.execute("INSERT INTO app_settings(key,value) VALUES ('ig_auto_publish',%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",(Jsonb(p.enabled),))
    return {"enabled":p.enabled}

class ClassifyRequest(BaseModel):
    apply:bool=False

@router.post("/classify")
def classify_existing(p:ClassifyRequest):
    allowed=auto_publish()
    counts={"sold":0,"available":0,"review":0}
    with connect() as c:
        query="SELECT * FROM products WHERE status='review' AND source_type IN ('graph','export') ORDER BY id"
        if p.apply:query+=" FOR UPDATE"
        for row in c.execute(query).fetchall():
            result=classify(row,allowed) if local_images(row,MEDIA) else "review"
            counts[result]+=1
            if p.apply and result!="review":
                c.execute("UPDATE products SET status=%s,updated_at=now() WHERE id=%s",(result,row["id"]))
    return {"applied":p.apply,"counts":counts,"auto_publish":allowed}
