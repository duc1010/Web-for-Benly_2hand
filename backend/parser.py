"""Conservative parser: never infer availability from the absence of SOLD."""
import re
import unicodedata

def folded(text):
    return "".join(c for c in unicodedata.normalize("NFD",text.lower().replace("đ","d")) if not unicodedata.combining(c))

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
        "length_cm":r"dai quan|chieu dai|dai",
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
    condition = re.search(r"\b(?:condition|tinh trang|do moi)\s*[:=-]?\s*(\d{1,2}(?:[.,]\d+)?\s*/\s*10|\d{1,3}\s*%)",s)
    condition_text=next((m.group(1).strip()[:100] for m in re.finditer(r"(?im)^\s*(?:[^\w\n]*)(?:tình trạng|tinh trang|condition|độ mới)\s*[:=]\s*([^\n]+)",raw)), "")
    material=next((m.group(1).strip()[:300] for m in re.finditer(r"(?im)^\s*(?:[^\w\n]*)(?:chất liệu|chat lieu|material)\s*[:=]\s*([^\n]+)",raw)), "")
    # Standalone markers only, avoid 'not sold', policy and explanatory text.
    sold = bool(re.search(r"(?:^|\n)\s*[❌✖×🚫 ]*(?:sold(?:\s*out)?|da ban|het hang)\s*[❌✖×🚫 !.]*\s*(?:\n|$)",s))
    # Old captions attach the decorated SOLD marker directly to the product title.
    # Match the marker at the end of the first non-empty line, not arbitrary prose.
    title_line = next((line.strip() for line in s.splitlines() if line.strip()), "")
    sold = sold or bool(re.search(r"[❌✖×🚫]+\s*(?:sold(?:\s*out)?|da ban|het hang)\s*[❌✖×🚫]+\s*$",title_line))
    available = bool(re.search(r"(?:^|\n)\s*(?:con hang|available)\s*[✅ !.]*\s*(?:\n|$)",s))
    status = "unknown" if sold==available else ("sold" if sold else "available")
    category = next((name for name,pat in [("Shorts",r"\b(?:shorts|quan short|quan ngan)\b"),("Cargo",r"\b(?:cargo|tui hop)\b"),("Workwear",r"\bworkwear\b"),("Jeans",r"\b(?:jeans?|denim|quan bo)\b")] if re.search(pat,s)),"")
    first = next((line.strip()[:160] for line in raw.splitlines() if line.strip()),"")
    if first.strip("🔥 ✨💥"):
        first=first.strip("🔥 ✨💥").strip()
    if status=="sold":
        # Strip only the explicit decorated status suffix, not the chosen product name.
        first=re.sub(r"\s*[❌✖×🚫]+\s*(?:sold(?:\s*out)?|đã bán|hết hàng)\s*[❌✖×🚫]+\s*$","",first,flags=re.I).strip()
    return {"name":first,"category":category,"price":next(iter(prices)) if len(prices)==1 else None,
            "size":size.group(1).upper() if size else "", "measurements":measurements,
            "condition":condition.group(1) if condition else condition_text, "material":material, "inferred_status":status}
