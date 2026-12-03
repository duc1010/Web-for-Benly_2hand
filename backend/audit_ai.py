"""Bounded local audit; dry-run unless --save. Never changes stock or product facts."""
import argparse
from collections import Counter
from backend.ai import suggest,model_name,VERSION,fingerprint
from backend.db import connect
from psycopg.types.json import Jsonb

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--limit",type=int,default=10)
    p.add_argument("--save",action="store_true")
    args=p.parse_args()
    if not 1<=args.limit<=100:p.error("limit must be 1..100")
    with connect() as c:
        rows=c.execute("SELECT id,caption,ai_suggestion FROM products WHERE source_type IN ('graph','export') AND caption<>'' ORDER BY posted_at DESC NULLS LAST,id").fetchall()
    counts=Counter();done=0
    for row in rows:
        if done>=args.limit:break
        cached=row["ai_suggestion"] or {}
        if cached.get("version")==VERSION and cached.get("model")==model_name() and cached.get("caption_hash")==fingerprint(row["caption"]):continue
        done+=1
        try:result=suggest(row["caption"])
        except Exception as e:
            counts["errors"]+=1
            print(row["id"],"AI error:",type(e).__name__,flush=True)
            if counts["errors"]>=3:break
            continue
        counts["agreement" if result["agreement"] else "differences"]+=1
        if args.save:
            with connect() as c:c.execute("UPDATE products SET ai_suggestion=%s WHERE id=%s AND caption=%s",(Jsonb(result),row["id"],row["caption"]))
        print(row["id"],"MATCH" if result["agreement"] else "REVIEW",[x["field"] for x in result["differences"]],flush=True)
    print("Mode:","SAVE suggestions" if args.save else "PREVIEW only","Model:",model_name(),"attempted:",done,"counts:",dict(counts))
    print("Agreement is not accuracy. No price, measurements or stock changed.")

if __name__=="__main__":main()
