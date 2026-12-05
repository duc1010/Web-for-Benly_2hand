"""Review existing inventory without overwriting merchant facts or guessing stock."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from backend.parser import extract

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
    return "confirm_stock"

def catalog_report(apply_sold=False):
    from backend.db import connect
    root=os.getenv("MEDIA_ROOT","/data/media")
    counts=Counter();states=Counter();changed=0
    with connect() as c:
        query="SELECT * FROM products ORDER BY id"
        if apply_sold:query+=" FOR UPDATE"
        for row in c.execute(query).fetchall():
            states[row["status"]]+=1
            reason=review_reason(row,root)
            counts[reason]+=1
            if apply_sold and reason=="sold_ready":
                changed+=c.execute("UPDATE products SET status='sold',updated_at=now() WHERE id=%s AND status='review'",(row["id"],)).rowcount
    return {"before":dict(states),"review":dict(counts),"published_sold":changed,"apply_sold":apply_sold}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply-sold",action="store_true",help="Publish only eligible explicit SOLD review products")
    args=p.parse_args()
    print(json.dumps(catalog_report(args.apply_sold),ensure_ascii=False,indent=2))
    print("No available products inferred or published. No name, price, measurement or visual facts changed.")

if __name__=="__main__":main()
