"""Import an extracted JSON export for @benly_2hand. All new posts require review."""
import argparse
import hashlib
import json
import os
import re
import shutil
from datetime import datetime,timezone
from pathlib import Path
from psycopg.types.json import Jsonb
from backend.db import connect,init_db
from backend.parser import extract

ALLOWED={".jpg",".jpeg",".png",".webp",".gif",".mp4",".mov"}
ACCOUNT="benly_2hand"

def posts_from(obj):
    if isinstance(obj,list):
        for x in obj:
            yield from posts_from(x)
    elif isinstance(obj,dict):
        if isinstance(obj.get("media"),list) and any(isinstance(m,dict) and m.get("uri") for m in obj["media"]):
            yield obj
        elif obj.get("uri") and isinstance(obj["uri"],str):
            yield {"media":[obj],"title":obj.get("title",""),"creation_timestamp":obj.get("creation_timestamp")}
        else:
            for key in ("ig_posts","posts","your_posts","content"):
                if key in obj: yield from posts_from(obj[key])

def fix_text(s):
    if not isinstance(s,str): return ""
    # Some Meta exports encode UTF-8 as Latin-1 escaped bytes.
    try:
        repaired=s.encode("latin-1").decode("utf-8")
        return repaired
    except (UnicodeEncodeError,UnicodeDecodeError): return s

def resolve_media(root,uri):
    if not isinstance(uri,str): return None
    p=(root/uri).resolve()
    if not p.is_relative_to(root) or not p.is_file() or p.suffix.lower() not in ALLOWED: return None
    return p

def copy_media(src,media_root):
    h=hashlib.sha256()
    with src.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    filename=h.hexdigest()+src.suffix.lower()
    dest=media_root/filename
    if not dest.exists():shutil.copyfile(src,dest)
    return {"url":"/media/"+filename,"type":"video" if src.suffix.lower() in {".mp4",".mov"} else "image"}

def normalize(post,root,media_root):
    items=[m for m in post.get("media",[]) if isinstance(m,dict) and m.get("uri")]
    if not items:return None
    caption=fix_text(post.get("title") or post.get("caption") or next((m.get("title") for m in items if m.get("title")),""))
    ts=post.get("creation_timestamp") or items[0].get("creation_timestamp")
    try: posted=datetime.fromtimestamp(int(ts),tz=timezone.utc)
    except (ValueError,TypeError,OverflowError,OSError):posted=None
    key=str(post.get("id") or hashlib.sha256(json.dumps([str(ts),sorted(str(m["uri"]) for m in items)],ensure_ascii=False).encode()).hexdigest())
    pid="igexp_"+hashlib.sha256(key.encode()).hexdigest()[:32]
    media=[]
    for m in items:
        src=resolve_media(root,m["uri"])
        if src:media.append(copy_media(src,media_root))
    return pid,key,caption,posted,media,extract(caption),len(items)-len(media)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("folder",help="Extracted export root, under /imports in Docker")
    p.add_argument("--account",required=True,choices=[ACCOUNT])
    p.add_argument("--dry-run",action="store_true")
    args=p.parse_args()
    root=Path(args.folder).resolve()
    allowed=Path(os.getenv("IMPORT_ROOT","/imports")).resolve()
    if not root.is_relative_to(allowed) or not root.is_dir():p.error("Folder must exist under IMPORT_ROOT")
    candidates=sorted(f for f in root.rglob("*.json") if re.fullmatch(r"(?:posts|your_posts)(?:_\d+)?\.json",f.name,re.I))
    if not candidates:raise SystemExit("No recognized posts JSON files. Inspect export structure; do not import messages or unrelated JSON.")
    records=[]
    for f in candidates:
        try:obj=json.loads(f.read_text(encoding="utf-8-sig"))
        except (ValueError,UnicodeError) as exc:raise SystemExit(f"Invalid JSON: {f.name}: {exc}")
        records.extend(posts_from(obj))
    print(f"Found {len(candidates)} posts JSON files and {len(records)} candidate posts.")
    if not records:raise SystemExit("No recognized posts. Export layout needs adaptation.")
    if args.dry_run:
        missing=sum(resolve_media(root,m.get("uri")) is None for x in records for m in x.get("media",[]) if isinstance(m,dict))
        print(f"Dry run: {missing} missing/unsupported media entries; no files or database changed.")
        return
    media_root=Path(os.getenv("MEDIA_ROOT","/data/media"));media_root.mkdir(parents=True,exist_ok=True)
    init_db(); count=missing=0
    with connect() as conn:
        for post in records:
            r=normalize(post,root,media_root)
            if not r:continue
            pid,key,caption,posted,media,parsed,absent=r
            # Reconcile exact, unique timestamp+caption matches from the official API.
            # Do not overwrite live captions or stock from an older archive.
            if conn.execute("SELECT 1 FROM ig_links WHERE product_id=%s",(pid,)).fetchone():
                count+=1
                continue
            if caption.strip() and posted:
                live=conn.execute("""SELECT p.id FROM products p JOIN ig_links l ON l.product_id=p.id
                    WHERE p.posted_at=%s AND p.caption=%s LIMIT 2""",(posted,caption)).fetchall()
                if len(live)==1:
                    count+=1
                    continue
            # Preserve reviewed values, reservations and stock when an export is imported again.
            conn.execute("""INSERT INTO products(id,source_account,source_type,source_key,caption,posted_at,name,category,price,size,measurements,condition,material,media,inferred_status)
            VALUES (%s,%s,'export',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(source_account,source_type,source_key) DO UPDATE SET
            caption=EXCLUDED.caption,
            name=CASE WHEN products.status='review' THEN EXCLUDED.name ELSE products.name END,
            category=CASE WHEN products.status='review' THEN EXCLUDED.category ELSE products.category END,
            price=CASE WHEN products.status='review' THEN EXCLUDED.price ELSE products.price END,
            size=CASE WHEN products.status='review' THEN EXCLUDED.size ELSE products.size END,
            measurements=CASE WHEN products.status='review' THEN EXCLUDED.measurements ELSE products.measurements END,
            condition=CASE WHEN products.status='review' THEN EXCLUDED.condition ELSE products.condition END,
            material=CASE WHEN products.status='review' THEN EXCLUDED.material ELSE products.material END,
            media=CASE WHEN jsonb_array_length(EXCLUDED.media)>0 THEN EXCLUDED.media ELSE products.media END,
            inferred_status=EXCLUDED.inferred_status,updated_at=now()""",
            (pid,ACCOUNT,key,caption,posted,parsed["name"],parsed["category"],parsed["price"],parsed["size"],Jsonb(parsed["measurements"]),parsed["condition"],parsed["material"],Jsonb(media),parsed["inferred_status"]))
            count+=1;missing+=absent
    print(f"Imported/updated {count} candidates; {missing} missing/unsupported media entries. New candidates are REVIEW, not publicly listed.")
if __name__=="__main__":main()
