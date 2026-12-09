"""Review existing inventory without overwriting merchant facts or guessing stock."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from backend.parser import extract, folded, held_caption, archive_without_price
from backend.stock_policy import classify

def local_images(row, root):
    root=Path(root).resolve()
    result=[]
    for m in row.get("media") or []:
        if not isinstance(m,dict) or m.get("type")!="image":continue
        url=m.get("url")
        if not isinstance(url,str) or not url.startswith("/media/"):continue
        path=(root/url.removeprefix("/media/")).resolve()
        if path.parent==root and path.is_file() and path.stat().st_size>0 and url not in result:
            result.append(url)
    return result

def review_reason(row, root):
    if row["source_type"] not in ("graph","export"):return "protected"
    if row["status"]=="available" and held_caption(row.get("caption")):return "sold_ready"
    if row["status"]!="review":return "protected"
    if not str(row.get("name") or "").strip():return "missing_name_price"
    valid_price=isinstance(row.get("price"),int) and row["price"]>0
    evidence=extract(row.get("caption") or "")["inferred_status"]
    if evidence=="sold" and row.get("inferred_status")=="sold":
        if not valid_price and not archive_without_price(row):return "missing_name_price"
        return "sold_ready" if local_images(row,root) else "missing_image"
    if evidence=="sold" or row.get("inferred_status")=="sold":return "stock_conflict"
    if not valid_price:return "missing_name_price"
    if not local_images(row,root):return "missing_image"
    if any(x in folded(row.get("caption") or "") for x in ("sold","da ban","het hang")):return "stock_conflict"
    if classify(row,True)=="available":return "available_ready"
    return "confirm_stock"

def reparsed_candidate(row):
    """Fill missing source facts only; never replace existing merchant values."""
    if row["source_type"] not in ("graph","export"):return row
    if row["status"]=="available" and held_caption(row.get("caption")):
        return {**row,"inferred_status":"sold"}
    if row["status"]!="review":return row
    parsed=extract(row.get("caption") or "")
    result=dict(row)
    if not row.get("price") and parsed["price"]:result["price"]=parsed["price"]
    if not str(row.get("name") or "").strip() and parsed["name"]:result["name"]=parsed["name"]
    m=dict(row.get("measurements") or {})
    for key,value in parsed["measurements"].items():
        if key.startswith("waist_") and any(m.get(k) for k in ("waist_flat_cm","waist_circumference_cm","waist_unspecified_cm")):continue
        if m.get(key) is None:m[key]=value
    result["measurements"]=m
    if (row.get("inferred_status")=="unknown" or held_caption(row.get("caption"))) and parsed["inferred_status"]=="sold":
        result["inferred_status"]="sold"
    return result

def catalog_report(apply_sold=False,apply_available=False):
    from backend.db import connect
    root=os.getenv("MEDIA_ROOT","/data/media")
    from psycopg.types.json import Jsonb
    counts=Counter();states=Counter();changed=0;available=0;recovered=Counter()
    with connect() as c:
        query="SELECT * FROM products ORDER BY id"
        if apply_sold or apply_available:query+=" FOR UPDATE"
        for row in c.execute(query).fetchall():
            states[row["status"]]+=1
            candidate=reparsed_candidate(row)
            reason=review_reason(candidate,root)
            counts[reason]+=1
            for key in ("name","price","measurements","inferred_status"):
                if candidate.get(key)!=row.get(key):recovered[key]+=1
            target="sold" if apply_sold and reason=="sold_ready" else "available" if apply_available and reason=="available_ready" else None
            if target:
                n=c.execute("""UPDATE products SET status=%s,name=%s,price=%s,measurements=%s,inferred_status=%s,updated_at=now()
                    WHERE id=%s AND status=%s""",
                    (target,candidate["name"],candidate["price"],Jsonb(candidate["measurements"]),candidate["inferred_status"],row["id"],row["status"])).rowcount
                if target=="sold":changed+=n
                else:available+=n
        if apply_available:
            c.execute("INSERT INTO app_settings(key,value) VALUES ('ig_auto_publish',%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",(Jsonb(True),))
    return {"before":dict(states),"review":dict(counts),"recoverable_fields":dict(recovered),"published_sold":changed,"published_available":available,"apply_sold":apply_sold,"apply_available":apply_available}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply-sold",action="store_true",help="Publish only eligible explicit SOLD review products")
    p.add_argument("--apply-available",action="store_true",help="Confirm shop no-SOLD rule, publish eligible review items and enable automatic publishing")
    args=p.parse_args()
    print(json.dumps(catalog_report(args.apply_sold,args.apply_available),ensure_ascii=False,indent=2))
    print("Preview is read-only. Apply fills missing caption facts only for published review rows. Protected stock and vision unchanged.")

if __name__=="__main__":main()
