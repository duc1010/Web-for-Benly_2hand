"""BENLY: explicit SOLD wins; merchant opt-in enables no-SOLD availability."""
from backend.parser import folded, held_caption, archive_without_price

def classify(p,allow_available=False,now=None):
    if p.get("status","review")!="review":return p["status"]
    if not str(p.get("name") or "").strip():return "review"
    if held_caption(p.get("caption")):return "sold" if p.get("price") or archive_without_price(p) else "review"
    inferred=p.get("inferred_status")
    if inferred=="sold" and (p.get("price") or archive_without_price(p)):return "sold"
    if not p.get("price"):return "review"
    if not allow_available or inferred not in {"unknown","available"}:return "review"
    # Hold ambiguous markers, including contradictory captions.
    s=folded(p.get("caption") or "")
    if any(x in s for x in ("sold","da ban","het hang")):return "review"
    if not s.strip():return "review"
    m=p.get("measurements") or {}
    waist=any(m.get(k) for k in ("waist_flat_cm","waist_circumference_cm","waist_unspecified_cm"))
    pants_specific=waist or any(m.get(k) for k in ("leg_opening_cm","thigh_cm","rise_cm","front_rise_cm","back_rise_cm","hip_cm"))
    # Select the size profile by explicit measurements, never the product title.
    upper_ready=bool(m.get("width_cm") and m.get("length_cm") and not pants_specific)
    pants_ready=bool(waist and m.get("length_cm") and m.get("leg_opening_cm"))
    if not (upper_ready or pants_ready):return "review"
    if not any(x.get("type")=="image" for x in p.get("media",[])):return "review"
    return "available"
