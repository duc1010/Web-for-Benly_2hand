"""BENLY: explicit SOLD wins; merchant opt-in enables no-SOLD availability."""
from backend.parser import folded

def classify(p,allow_available=False,now=None):
    if p.get("status","review")!="review":return p["status"]
    if not str(p.get("name") or "").strip() or not p.get("price"):return "review"
    inferred=p.get("inferred_status")
    if inferred=="sold":return "sold"
    if not allow_available or inferred not in {"unknown","available"}:return "review"
    # Hold ambiguous markers, including contradictory captions.
    s=folded(p.get("caption") or "")
    if any(x in s for x in ("sold","da ban","het hang")):return "review"
    if not s.strip():return "review"
    m=p.get("measurements") or {}
    if not m.get("length_cm") or not m.get("leg_opening_cm") or not m.get("thigh_cm"):return "review"
    if not any(m.get(k) for k in ("waist_flat_cm","waist_circumference_cm","waist_unspecified_cm")):return "review"
    if not any(x.get("type")=="image" for x in p.get("media",[])):return "review"
    return "available"
