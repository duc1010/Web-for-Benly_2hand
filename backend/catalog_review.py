"""Review existing inventory without overwriting merchant facts or guessing stock."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from backend.parser import extract, folded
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
    if row["status"]!="review" or row["source_type"] not in ("graph","export"):return "protected"
    if not str(row.get("name") or "").strip() or not isinstance(row.get("price"),int) or row["price"]<=0:return "missing_name_price"
    if not local_images(row,root):return "missing_image"
    evidence=extract(row.get("caption") or "")["inferred_status"]
    if evidence=="sold" and row.get("inferred_status")=="sold":return "sold_ready"
    if evidence=="sold" or row.get("inferred_status")=="sold":return "stock_conflict"
    if any(x in folded(row.get("caption") or "") for x in ("sold","da ban","het hang")):return "stock_conflict"
    if classify(row,True)=="available":return "available_ready"
    return "confirm_stock"

def catalog_report(apply_sold=False,apply_available=False):
    from backend.db import connect
    root=os.getenv("MEDIA_ROOT","/data/media")
    from psycopg.types.json import Jsonb
    counts=Counter();states=Counter();changed=0;available=0
    with connect() as c:
        query="SELECT * FROM products ORDER BY id"
        if apply_sold or apply_available:query+=" FOR UPDATE"
        for row in c.execute(query).fetchall():
            states[row["status"]]+=1
            reason=review_reason(row,root)
            counts[reason]+=1
            if apply_sold and reason=="sold_ready":
                changed+=c.execute("UPDATE products SET status='sold',updated_at=now() WHERE id=%s AND status='review'",(row["id"],)).rowcount
            if apply_available and reason=="available_ready":
                available+=c.execute("UPDATE products SET status='available',updated_at=now() WHERE id=%s AND status='review'",(row["id"],)).rowcount
        if apply_available:
            c.execute("INSERT INTO app_settings(key,value) VALUES ('ig_auto_publish',%s) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value",(Jsonb(True),))
    return {"before":dict(states),"review":dict(counts),"published_sold":changed,"published_available":available,"apply_sold":apply_sold,"apply_available":apply_available}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply-sold",action="store_true",help="Publish only eligible explicit SOLD review products")
    p.add_argument("--apply-available",action="store_true",help="Confirm shop no-SOLD rule, publish eligible review items and enable automatic publishing")
    args=p.parse_args()
    print(json.dumps(catalog_report(args.apply_sold,args.apply_available),ensure_ascii=False,indent=2))
    print("No name, price, measurement or visual facts changed. Protected stock untouched.")

if __name__=="__main__":main()
