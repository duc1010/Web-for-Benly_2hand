"""Preview or safely update parser-generated fields in unapproved Instagram products."""
import argparse
from collections import Counter
from psycopg.types.json import Jsonb
from backend.db import connect
from backend.parser import extract
from backend.parser_legacy import extract as legacy_extract

FIELDS=("name","category","price","size","measurements","condition","inferred_status")

def changes(row):
    old=legacy_extract(row["caption"])
    new=extract(row["caption"])
    result={}
    for key in FIELDS:
        # Preserve manually edited fields even if product is still in review.
        if row[key]==old[key] and new[key]!=row[key]:
            result[key]=new[key]
    if not row.get("material") and new.get("material"):result["material"]=new["material"]
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true",help="Update parser-generated fields only")
    args=parser.parse_args()
    counts=Counter();changed=0
    with connect() as conn:
        query="SELECT * FROM products WHERE status='review' AND source_type IN ('graph','export') ORDER BY id"
        if args.apply:query+=" FOR UPDATE"
        rows=conn.execute(query).fetchall()
        for row in rows:
            updates=changes(row)
            if not updates:continue
            changed+=1
            counts.update(updates.keys())
            if args.apply:
                keys=list(updates)
                values=[Jsonb(updates[k]) if k=="measurements" else updates[k] for k in keys]
                conn.execute("UPDATE products SET "+",".join(k+"=%s" for k in keys)+",updated_at=now() WHERE id=%s",values+[row["id"]])
    print("Mode:", "APPLY" if args.apply else "PREVIEW (no writes)")
    print("Review products:",len(rows),"Products with parser improvements:",changed)
    for key,count in sorted(counts.items()):print(key,count)
    print("No inventory status changed. Approved, reserved, hidden, sold and manual items untouched.")
if __name__=="__main__":main()
