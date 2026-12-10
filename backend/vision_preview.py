"""Bounded visual classification, optional suggestion storage. No name/caption supplied to model."""
import argparse
import base64
import io
import hashlib
from collections import Counter
import json
import os
from pathlib import Path
from typing import Literal
import httpx
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict
from backend.ai import model_name, LOCK
from backend.db import connect
from psycopg.types.json import Jsonb

VISION_VERSION="visual-color-graphic-v8"
REUSABLE_VERSIONS=("visual-color-graphic-v6","visual-color-graphic-v7",VISION_VERSION)
LEGACY_VERSION="visual-color-graphic-v6"

class VisualFacts(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    color:Literal["black","blue","green","white","camo","other","unknown"]
    graphic:Literal["present","not_visible","unknown"]

class CargoFacts(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    cargo:Literal["present","not_visible","unknown"]

class ColorFacts(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    color:Literal["black","blue","green","white","camo","other","unknown"]

class GraphicFacts(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    graphic:Literal["present","not_visible","unknown"]

def image_payload(url,root,size=512):
    if size not in (512,768,1024):raise ValueError("Unsupported image size")
    # Only local files under MEDIA_ROOT, no network or arbitrary file reads.
    if not isinstance(url,str) or not url.startswith("/media/"):raise ValueError("Not local media")
    root=Path(root).resolve()
    path=(root/url.removeprefix("/media/")).resolve()
    if not path.is_relative_to(root) or not path.is_file():raise ValueError("Missing/unsafe media")
    if path.stat().st_size>20*1024*1024:raise ValueError("Media exceeds 20 MiB")
    with Image.open(path) as src:
        if src.width*src.height>24_000_000:raise ValueError("Image too large")
        img=ImageOps.exif_transpose(src).convert("RGB")
        img.thumbnail((size,size),Image.Resampling.LANCZOS)
        buf=io.BytesIO()
        img.save(buf,format="JPEG",quality=92 if size>512 else 85)
    return base64.b64encode(buf.getvalue()).decode("ascii")

def media_hash(media):
    return hashlib.sha256(json.dumps(media,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def color_group(color):
    """Group verified legacy colors without modifying their stored values."""
    if color in ("blue","green"):return "blue"
    if color in ("black","white","camo"):return color
    if color in ("gray","brown","beige","red","yellow","orange","pink","purple","multicolor","other"):return "other"
    return "unknown"

def verified_facts(row):
    v=row.get("vision_verified") or {}
    if not isinstance(v,dict) or v.get("media_hash")!=media_hash(row["media"]):
        return {"color":"unknown","graphic":"unknown"}
    return {"color":v.get("color","unknown"),"graphic":v.get("graphic","unknown")}

def cargo_catalog(row):
    fingerprint=media_hash(row["media"])
    v=row.get("vision_verified") or {}
    if isinstance(v,dict) and v.get("media_hash")==fingerprint and "cargo" in v:
        value=v["cargo"]
        return {"cargo":value if value in ("present","absent") else "unknown",
                "cargo_source":"verified" if value in ("present","absent") else "unknown"}
    s=row.get("vision_suggestion") or {}
    if isinstance(s,dict) and s.get("version")==VISION_VERSION and s.get("media_hash")==fingerprint:
        facts=s.get("visual_suggestion") or {}
        if isinstance(facts,dict) and facts.get("cargo")=="present":
            return {"cargo":"present","cargo_source":"ai"}
    return {"cargo":"unknown","cargo_source":"unknown"}

def catalog_facts(row):
    """Use fresh AI suggestions as provisional catalog filters, never as verified facts."""
    facts=verified_facts(row)
    result={**facts,"color_source":"unknown","graphic_source":"unknown",**cargo_catalog(row)}
    verified=row.get("vision_verified") or {}
    fingerprint=media_hash(row["media"])
    if isinstance(verified,dict) and verified.get("media_hash")==fingerprint:
        for key in ("color","graphic"):
            if facts[key]!="unknown":result[key+"_source"]="verified"
        # Respect an explicit merchant decision, including unknown.
        return result
    s=row.get("vision_suggestion") or {}
    if not isinstance(s,dict) or s.get("version") not in REUSABLE_VERSIONS or s.get("media_hash")!=fingerprint:return result
    suggested=s.get("visual_suggestion")
    if not isinstance(suggested,dict):return result
    color=color_group(suggested.get("color"))
    if color!="unknown":result.update(color=color,color_source="ai")
    if suggested.get("graphic")=="present":
        result.update(graphic="present",graphic_source="ai")
    elif suggested.get("graphic")=="unknown":
        # A tentative minimalist suggestion requires at least two distinct photos,
        # every listed media item to be a photo, and every photo to be assessed.
        # Never treat unknown / partial coverage as evidence of absence.
        urls={x.get("url") for x in row["media"] if isinstance(x,dict) and x.get("type")=="image" and isinstance(x.get("url"),str)}
        obs=s.get("image_results") or []
        if (len(urls)>=2 and all(isinstance(x,dict) and x.get("type")=="image" and x.get("url") in urls for x in row["media"])
            and not s.get("skipped_images") and isinstance(obs,list) and all(isinstance(x,dict) and x.get("graphic")=="not_visible" for x in obs)
            and {x.get("image") for x in obs}==urls):
            result.update(graphic="plain",graphic_source="ai")
    return result

COLOR_PROMPT=("Classify the main garment color, ignoring the background. Camouflage print takes priority: camo. "
              "Otherwise black, blue (denim), green, white or other. Other includes brown, beige, gray and multicolor. Unknown if unclear. JSON only.")
GRAPHIC_PROMPT=("Look for a decorative printed or embroidered picture, large motif, illustration or lettering on the garment. "
                "Present if clearly visible. Ordinary seams, small brand labels, fading, stripes and camouflage alone do not count. "
                "Not_visible if the clear view shows no such artwork. Unknown if unclear. JSON only.")
CARGO_PROMPT=("Look at the pants legs. Is there an extra large sewn-on pocket on either leg below the normal waist/hip pockets? "
              "Look along the thigh, knee and lower leg. Flat denim patch pockets, soft pockets, bulky pockets, pockets with or without flaps, and strapped utility pockets all count. "
              "One visible extra leg pocket is enough. Do not count normal hip or back pockets, small tool loops, seams, or pockets on shirts/jackets. "
              "Return present if visible, not_visible for a clear pants view with none visible, unknown for tops or unclear images. JSON only.")

def infer_task(payload,schema,prompt,ctx=2048):
    with LOCK:
        r=httpx.post(os.getenv("OLLAMA_URL","http://localhost:11434").rstrip("/")+"/api/chat",json={
            "model":model_name(),"stream":False,"think":False,"format":schema.model_json_schema(),
            "keep_alive":"2m","options":{"temperature":0,"num_ctx":ctx,"num_predict":128},
            "messages":[{"role":"user","content":prompt,"images":[payload]}]},timeout=180)
        r.raise_for_status()
    data=r.json()
    if data.get("done_reason")=="length":raise ValueError("Vision output truncated")
    return schema.model_validate_json(data["message"]["content"]).model_dump()

def infer_color(payload):
    return infer_task(payload,ColorFacts,COLOR_PROMPT)["color"]

def infer_graphic(payload):
    return infer_task(payload,GraphicFacts,GRAPHIC_PROMPT)["graphic"]

def infer_cargo(payload,size=768):
    return infer_task(payload,CargoFacts,CARGO_PROMPT,4096 if size<=768 else 6144)["cargo"]

def aggregate(observations):
    colors=[x["color"] for x in observations if x["color"]!="unknown"]
    counts=Counter(colors)
    ranked=counts.most_common()
    color=ranked[0][0] if ranked and (len(ranked)==1 or ranked[0][1]>ranked[1][1]) else "unknown"
    if not colors and observations and all(x["color"]=="other" for x in observations):color="other"
    graphic="present" if any(x["graphic"]=="present" for x in observations) else "unknown"
    # No positive image evidence is not proof of product-wide absence.
    return {"color":color,"graphic":graphic,"cargo":"present" if any(x.get("cargo")=="present" for x in observations) else "unknown"}

def reusable(row,media,max_images):
    return (isinstance(row,dict) and row.get("version") in REUSABLE_VERSIONS
            and row.get("model")==model_name() and row.get("media_hash")==media_hash(media)
            and row.get("max_images")==max_images)

def preview(media,max_images=3,cached=None,cargo_size=768,cargo_only=False):
    if not 1<=max_images<=3:raise ValueError("max_images must be 1..3")
    if cargo_size not in (512,768,1024):raise ValueError("Unsupported cargo image size")
    root=os.getenv("MEDIA_ROOT","/data/media")
    sources=[];observations=[];errors=[];seen=set()
    old=cached if isinstance(cached,dict) else {}
    reuse={}
    if reusable(old,media,max_images):
        for item in old.get("image_results",[]):
            if isinstance(item,dict):
                try:
                    facts=VisualFacts.model_validate({k:item[k] for k in ("color","graphic")}).model_dump()
                    reuse[item["image"]]={**facts,"cargo":item.get("cargo","unknown")}
                except (KeyError,ValueError,TypeError):pass
    if cargo_only and not reuse:raise ValueError("Cargo-only requires fresh existing color/graphic results")
    graphic_split=old.get("version")==VISION_VERSION and old.get("graphic_task")=="split-v8"
    for item in media:
        if len(sources)>=max_images:break
        if not isinstance(item,dict) or item.get("type")!="image":continue
        url=item.get("url")
        if not isinstance(url,str) or url in seen:continue
        seen.add(url)
        try:
            cargo_payload=image_payload(url,root,cargo_size) if cargo_only else None
            prev=reuse.get(url)
            if cargo_only and not prev:raise ValueError("Missing cached color/graphic for image")
            base_payload=None if cargo_only or (prev and graphic_split) else image_payload(url,root)
        except (OSError,ValueError) as e:
            errors.append({"image":url,"error":str(e)[:120]});continue
        sources.append(url)
        color=prev["color"] if prev else infer_color(base_payload)
        graphic=prev["graphic"] if prev and (cargo_only or graphic_split) else infer_graphic(base_payload)
        if not cargo_only:
            cargo=prev["cargo"] if prev else "unknown"
        elif prev and old.get("version")==VISION_VERSION and old.get("cargo_size")==cargo_size and prev["cargo"] in ("present","not_visible","unknown"):
            cargo=prev["cargo"]
        else:
            cargo=infer_cargo(cargo_payload,cargo_size)
        observations.append({"image":url,"color":color,"graphic":graphic,"cargo":cargo})
    if not observations:raise ValueError("No readable local image")
    # Cargo-only must preserve the exact previous image set and color/graphic results.
    if cargo_only and set(sources)!=set(old.get("images",[])):raise ValueError("Cargo-only image coverage changed; run full mode")
    return {"version":VISION_VERSION,"model":model_name(),"media_hash":media_hash(media),
            "images":sources,"image_count":len(sources),"image_results":observations,"skipped_images":errors,
            "visual_suggestion":aggregate(observations),"review_required":True,"max_images":max_images,
            "cargo_size":cargo_size if cargo_only else (old.get("cargo_size") if reusable(old,media,max_images) and set(sources)==set(old.get("images",[])) else None),"graphic_task":"split-v8" if not cargo_only or graphic_split else "legacy"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limit",type=int,default=3)
    p.add_argument("--id",help="Preview one product ID")
    p.add_argument("--status",choices=["all","available","sold","review"],default="all",help="Limit batch to selected stock status")
    p.add_argument("--max-images",type=int,choices=[1,2,3],default=3)
    p.add_argument("--save",action="store_true",help="Save suggestions only")
    p.add_argument("--cargo-size",type=int,choices=[512,768,1024],default=768)
    p.add_argument("--cargo-only",action="store_true",help="Optional experimental cargo test; default runs only color and graphic")
    p.add_argument("--fresh",action="store_true",help="Force cargo re-inference even if current resolution was already tested")
    args=p.parse_args()
    if not 1<=args.limit<=100:p.error("limit must be 1..100")
    with connect() as c:
        if args.id:
            rows=c.execute("SELECT id,media,vision_suggestion FROM products WHERE id=%s AND (%s='all' OR status=%s)",(args.id,args.status,args.status)).fetchall()
        else:
            rows=c.execute("SELECT id,media,vision_suggestion FROM products WHERE source_type IN ('graph','export') AND jsonb_path_exists(media, '$[*] ? (@.type == \"image\")') AND (%s='all' OR status=%s) ORDER BY posted_at DESC NULLS LAST,id",(args.status,args.status)).fetchall()
    ok=0;errors=0;attempted=0;skipped=0;no_cache=0;colors=Counter();graphics=Counter();cargos=Counter();cargo_observations=Counter()
    for row in rows:
        if attempted>=args.limit:break
        cache=row["vision_suggestion"] or {}
        if args.cargo_only and not reusable(cache,row["media"],args.max_images):
            no_cache+=1;continue
        if args.save and not args.fresh and not args.id and reusable(cache,row["media"],args.max_images) and cache.get("version")==VISION_VERSION and (cache.get("cargo_size")==args.cargo_size if args.cargo_only else cache.get("graphic_task")=="split-v8") and not cache.get("skipped_images"):
            skipped+=1;continue
        if args.fresh and args.cargo_only:cache={**cache,"cargo_size":None}
        elif args.fresh:cache={**cache,"graphic_task":"legacy"}
        attempted+=1
        try:
            result=preview(row["media"],args.max_images,cache,args.cargo_size,args.cargo_only)
            if args.save:
                with connect() as c:
                    changed=c.execute("UPDATE products SET vision_suggestion=%s WHERE id=%s AND media=%s",(Jsonb(result),row["id"],Jsonb(row["media"]))).rowcount
                    if changed!=1:raise ValueError("Media changed; retry")
            print(json.dumps({"id":row["id"],**result},ensure_ascii=False),flush=True)
            ok+=1
            colors[result["visual_suggestion"]["color"]]+=1
            graphics[result["visual_suggestion"]["graphic"]]+=1
            cargos[result["visual_suggestion"]["cargo"]]+=1
            cargo_observations.update(x["cargo"] for x in result["image_results"])
        except Exception as e:
            print(json.dumps({"id":row["id"],"error":type(e).__name__,"reason":str(e)[:250]},ensure_ascii=False),flush=True)
            errors+=1
            if errors>=3:break
    print(f"VISION {'SAVE SUGGESTIONS' if args.save else 'PREVIEW ONLY'}: {ok} success, {errors} errors, {skipped} cached. No product facts or inventory changes.")
    print("Status:",args.status,"eligible:",len(rows),"attempted:",attempted)
    print("New color suggestions:",dict(colors),"New graphic suggestions:",dict(graphics))
    if args.cargo_only:
        print("New cargo suggestions:",dict(cargos))
        print("Cargo image observations:",dict(cargo_observations),"No reusable cache:",no_cache,"Cargo size:",args.cargo_size,"Cargo only:",args.cargo_only)
    else:print("Cargo inference paused; existing observations retained when cache is compatible.")
    if errors or (not ok and not skipped):raise SystemExit(1)

if __name__=="__main__":main()
