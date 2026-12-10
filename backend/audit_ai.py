"""Bounded local audit; dry-run unless --save. Never changes stock or product facts."""
import argparse
from collections import Counter
from backend.ai import suggest,model_name,VERSION,fingerprint,preserve_history
from backend.db import connect
from psycopg.types.json import Jsonb

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--limit",type=int,default=10)
    p.add_argument("--save",action="store_true")
    p.add_argument("--status",choices=["all","available","sold","review"],default="all",help="Limit audit to the selected stock status")
    group=p.add_mutually_exclusive_group()
    group.add_argument("--previous-v1",action="store_true",help="Retest only products with v1 audit or preserved v1 result")
    group.add_argument("--previous-v2",action="store_true",help="Retest prior v2 products with unchanged captions")
    group.add_argument("--previous-v3",action="store_true",help="Retest prior v3 products with unchanged captions")
    group.add_argument("--fresh",action="store_true",help="Use previously unaudited products only")
    args=p.parse_args()
    if not 1<=args.limit<=100:p.error("limit must be 1..100")
    with connect() as c:
        rows=c.execute("SELECT id,caption,ai_suggestion FROM products WHERE source_type IN ('graph','export') AND caption<>'' AND (%s='all' OR status=%s) ORDER BY posted_at DESC NULLS LAST,id",(args.status,args.status)).fetchall()
    counts=Counter();field_counts=Counter();done=0;skipped=0
    for row in rows:
        if done>=args.limit:break
        cached=row["ai_suggestion"] or {}
        if args.fresh and cached:continue
        if args.previous_v3:
            previous=cached if cached.get("version")=="caption-audit-v3" else cached.get("previous_v3") or {}
            if previous.get("caption_hash")!=fingerprint(row["caption"]):continue
        if args.previous_v2:
            previous=cached if cached.get("version")=="caption-audit-v2" else cached.get("previous_v2") or {}
            if previous.get("caption_hash")!=fingerprint(row["caption"]):continue
        if args.previous_v1 and cached.get("version")!="caption-audit-v1" and not cached.get("previous_v1"):continue
        if cached.get("version")==VERSION and cached.get("model")==model_name() and cached.get("caption_hash")==fingerprint(row["caption"]):
            skipped+=1;continue
        done+=1
        try:result=suggest(row["caption"])
        except Exception as e:
            counts["errors"]+=1
            print(row["id"],"AI error:",type(e).__name__,flush=True)
            if counts["errors"]>=3:break
            continue
        counts["agreement" if result["agreement"] else "differences"]+=1
        field_counts.update(x["field"] for x in result["differences"])
        field_counts.update(result["validation_issues"])
        preserve_history(result,cached)
        if args.save:
            with connect() as c:c.execute("UPDATE products SET ai_suggestion=%s WHERE id=%s AND caption=%s",(Jsonb(result),row["id"],row["caption"]))
        print(row["id"],"MATCH" if result["agreement"] else "REVIEW",[x["field"] for x in result["differences"]],result["validation_issues"],flush=True)
    print("Mode:","SAVE suggestions" if args.save else "PREVIEW only","Model:",model_name(),"status:",args.status,"eligible:",len(rows),"cached skipped:",skipped,"attempted:",done,"counts:",dict(counts))
    print("Field disagreements:",dict(field_counts))
    print("Agreement covers explicit caption facts only (not name/category), not accuracy. No product fields changed.")

if __name__=="__main__":main()
