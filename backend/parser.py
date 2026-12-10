"""Conservative parser: never infer availability from the absence of SOLD."""
import re
import unicodedata

def folded(text):
    return "".join(c for c in unicodedata.normalize("NFD",text.lower().replace("đ","d")) if not unicodedata.combining(c))

# Decorated legacy stock markers are meaningful in the product heading only.
_SOLD_MARKER = r"[❌✖×🚫]+\s*(?:s+old(?:\s+(?:out|threads))?|da ban|het hang)\s*[❌✖×🚫]+"
_HOLD_MARKER = r"[❌✖×🚫]+\s*(?:pending(?:\s+l)?|peding|tam het|da coc)\s*[❌✖×🚫]+"

def stock_head(caption):
    lines=[line.strip() for line in folded(caption or "").splitlines() if line.strip()]
    return "\n".join(lines[:2])

def held_caption(caption):
    s=folded(caption or "")
    return bool(re.search(_HOLD_MARKER,stock_head(caption)) or re.search(r"(?m)^[ \t❌✖×🚫]*(?:pending|peding|tam het|da coc)[ \t❌✖×🚫!.]*$",s))

def archive_without_price(p):
    # Do not invent a price or publish arbitrary announcements with a SOLD word.
    return p.get("price") is None and bool(p.get("measurements",{}).get("length_cm")) and bool(re.search(r"(?m)^[^\w\n]*(?:gia|za|price)[ \t]*[:=][ \t]*$",folded(p.get("caption") or "")))

def sold_heading_name(name):
    # Remove status and trailing buyer annotations from the public title.
    m=re.search(_SOLD_MARKER+"|"+_HOLD_MARKER,folded(name or ""))
    if not m:return name
    # Use raw-text match for correct offsets even with decomposed Unicode.
    raw=re.search(r"[❌✖×🚫]+\s*(?:s+[oóòôốồổỗộơớờởỡợọỏõ]ld(?:\s+(?:out|threads))?|đã bán|hết hàng|pending(?:\s+l)?|peding|tạm hết|đã cọc)\s*[❌✖×🚫]+",name,flags=re.I)
    return name[:raw.start()].strip() if raw and name[:raw.start()].strip() else name

def extract(caption):
    raw = caption or ""
    s = folded(raw)
    # Price requires a currency marker, or an explicit price label.
    prices = set()
    for m in re.finditer(r"(?<![\w\d])(\d{2,4})(?:[.,](\d{1,2}))?\s*k\b",s):
        prices.add(int(float(m.group(1)+("."+m.group(2) if m.group(2) else ""))*1000))
    for m in re.finditer(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})+|\d{5,8})\s*(?:vnd|d\b)",s):
        prices.add(int(re.sub(r"\D","",m.group(1))))
    for m in re.finditer(r"(?:gia|za|price)\s*[:=-]?\s*(\d{1,3}(?:[.,]\d{3})+|\d{5,8})(?!\d)",s):
        prices.add(int(re.sub(r"\D","",m.group(1))))
    # BENLY captions use a labelled shorthand: "Giá: 280" means 280,000 VND.
    # Require the entire price line to avoid interpreting measurements or arbitrary numbers.
    for m in re.finditer(r"(?m)^[ \t💸💰🏷️•|·\-]*\b(?:gia|za|price)\s*[:=]\s*(\d{2,3})\s*(?:[ \t]*$)",s):
        prices.add(int(m.group(1))*1000)
    prices = {p for p in prices if 1000 <= p <= 100000000}
    size = re.search(r"\bsize\s*[:=-]?\s*(\d{2}(?!\d)|xxl|xl|xs|s|m|l)\b",s)
    measurements = {}
    for key,labels in {
        "waist_flat_cm":r"ngang eo|eo ngang",
        "waist_circumference_cm":r"vong eo",
        "waist_unspecified_cm":r"eo",
        "length_cm":r"dai quan|dai ao|chieu dai|dai",
        "leg_opening_cm":r"rong ong|ong quan|ong",
        "thigh_cm":r"rong dui|dui",
        "rise_cm":r"day quan|day",
        "front_rise_cm":r"cap truoc",
        "back_rise_cm":r"cap sau",
        "hip_cm":r"vong mong|mong",
    }.items():
        pattern = (r"(?<!ngang )(?<!vong )\beo\b(?!\s+ngang)(?:[ \t]+chun\b)?" if key=="waist_unspecified_cm" else r"\b(?:"+labels+r")\b")
        values = re.findall(pattern+r"\s*[:=-]?\s*(\d{1,3}(?:[.,]\d+)?)(?:\s*[-–—~]\s*(\d{1,3}(?:[.,]\d+)?))?\s*(?:cm\b)?",s)
        if len(set(values))==1:
            low,high=values[0]
            n=float(low.replace(",","."))
            if high:
                upper=float(high.replace(",","."))
                if 0<n<=upper<=250: measurements[key]=f"{n:g}–{upper:g}"
            elif 0<n<=250: measurements[key]=n
    # BENLY upper garments use Ngang and Dai, not Ngang eo.
    # Require an explicit width label on a measurement line/pipe segment.
    widths=re.findall(r"(?:^|[\n|/])[\t •\-]*ngang(?:[ \t]+ao)?(?:[ \t]*[:=][ \t]*|[ \t]+)(\d{1,3}(?:[.,]\d+)?)(?:[ \t]*[-–—~][ \t]*(\d{1,3}(?:[.,]\d+)?))?[ \t]*(?:cm\b)?[ \t]*(?=[|/\n]|$)",s)
    if len(set(widths))==1:
        low,high=widths[0]
        a=float(low.replace(",","."))
        b=float(high.replace(",",".")) if high else a
        if 0<a<=b<=250:
            measurements["width_cm"]=f"{a:g}–{b:g}" if high else a
    condition = re.search(r"\b(?:condition|tinh trang|do moi)\s*[:=-]?\s*(\d{1,2}(?:[.,]\d+)?\s*/\s*10|\d{1,3}\s*%)",s)
    condition_text=next((m.group(1).strip()[:100] for m in re.finditer(r"(?im)^\s*(?:[^\w\n]*)(?:tình trạng|tinh trang|condition|độ mới)\s*[:=]\s*([^\n]+)",raw)), "")
    material=next((m.group(1).strip()[:300] for m in re.finditer(r"(?im)^\s*(?:[^\w\n]*)(?:chất liệu|chat lieu|material)\s*[:=]\s*([^\n]+)",raw)), "")
    # Standalone markers only, avoid 'not sold', policy and explanatory text.
    sold = bool(re.search(r"(?:^|\n)\s*[❌✖×🚫 ]*(?:sold(?:\s*out)?|da ban|het hang)\s*[❌✖×🚫 !.]*\s*(?:\n|$)",s))
    # Old captions attach the decorated SOLD marker directly to the product title.
    # Match the marker at the end of the first non-empty line, not arbitrary prose.
    heading=stock_head(raw)
    sold = sold or bool(re.search(_SOLD_MARKER,heading))
    held=held_caption(raw)
    available = bool(re.search(r"(?:^|\n)\s*(?:con hang|available)\s*[✅ !.]*\s*(?:\n|$)",s))
    # Merchant policy: hold/deposit/temporary unavailability is SOLD in the catalog.
    status = "sold" if held else ("unknown" if sold==available else ("sold" if sold else "available"))
    category = next((name for name,pat in [("Shorts",r"\b(?:shorts|quan short|quan ngan)\b"),("Cargo",r"\b(?:cargo|tui hop)\b"),("Workwear",r"\bworkwear\b"),("Jeans",r"\b(?:jeans?|denim|quan bo)\b")] if re.search(pat,s)),"")
    first = next((line.strip()[:160] for line in raw.splitlines() if line.strip()),"")
    if first.strip("🔥 ✨💥"):
        first=first.strip("🔥 ✨💥").strip()
    if status=="sold":
        # Strip only the explicit decorated status suffix, not the chosen product name.
        first=sold_heading_name(first)
    return {"name":first,"category":category,"price":next(iter(prices)) if len(prices)==1 else None,
            "size":size.group(1).upper() if size else "", "measurements":measurements,
            "condition":condition.group(1) if condition else condition_text, "material":material, "inferred_status":status}


def catalog_measurements(row):
    """Recover explicit upper-garment measurements for legacy published rows.
    Read-only projection; do not alter stored facts or infer from product names.
    """
    original=row.get("measurements") or {}
    if not isinstance(original,dict):return {}
    result=dict(original)
    if row.get("source_type") not in ("graph","export") or row.get("status") not in ("sold","available"):
        return result
    pants_keys=("waist_flat_cm","waist_circumference_cm","waist_unspecified_cm",
                "leg_opening_cm","thigh_cm","rise_cm","front_rise_cm","back_rise_cm","hip_cm")
    if any(result.get(k) is not None for k in pants_keys):return result
    if result.get("width_cm") is not None and result.get("length_cm") is not None:return result
    parsed=extract(row.get("caption") or "")["measurements"]
    if any(parsed.get(k) is not None for k in pants_keys):return result
    if parsed.get("width_cm") is None or parsed.get("length_cm") is None:return result
    for key in ("width_cm","length_cm"):
        if result.get(key) is None:result[key]=parsed[key]
    return result
