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
    for m in re.finditer(r"(?:gia|price)\s*[:=-]?\s*(\d{1,3}(?:[.,]\d{3})+|\d{5,8})(?!\d)",s):
        prices.add(int(re.sub(r"\D","",m.group(1))))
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
        "hip_cm":r"vong mong|mong",
    }.items():
        pattern = (r"(?<!ngang )(?<!vong )\beo\b(?!\s+ngang)" if key=="waist_unspecified_cm" else r"\b(?:"+labels+r")\b")
        values = re.findall(pattern+r"\s*[:=-]?\s*(\d{1,3}(?:[.,]\d+)?)\s*(?:cm\b)?",s)
        if len(set(values))==1:
            n=float(values[0].replace(",","."))
            if 0<n<=250: measurements[key]=n
    condition = re.search(r"\b(?:condition|tinh trang|do moi)\s*[:=-]?\s*(\d{1,2}(?:[.,]\d+)?\s*/\s*10|\d{1,3}\s*%)",s)
    # Standalone markers only, avoid 'not sold', policy and explanatory text.
    sold = bool(re.search(r"(?:^|\n)\s*[❌✖×🚫 ]*(?:sold(?:\s*out)?|da ban|het hang)\s*[❌✖×🚫 !.]*\s*(?:\n|$)",s))
    available = bool(re.search(r"(?:^|\n)\s*(?:con hang|available)\s*[✅ !.]*\s*(?:\n|$)",s))
    status = "unknown" if sold==available else ("sold" if sold else "available")
    category = next((name for name,pat in [("Shorts",r"\b(?:shorts|quan short|quan ngan)\b"),("Cargo",r"\b(?:cargo|tui hop)\b"),("Workwear",r"\bworkwear\b"),("Jeans",r"\b(?:jeans?|denim|quan bo)\b")] if re.search(pat,s)),"")
    first = next((line.strip()[:160] for line in raw.splitlines() if line.strip()),"")
    return {"name":first,"category":category,"price":next(iter(prices)) if len(prices)==1 else None,
            "size":size.group(1).upper() if size else "", "measurements":measurements,
            "condition":condition.group(1) if condition else "", "inferred_status":status}
