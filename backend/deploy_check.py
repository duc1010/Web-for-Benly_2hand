"""Read-only V5 preflight. No charge, shipment, email, or configuration mutation."""
import argparse
import ipaddress
import json
import os
import smtplib
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from backend.commerce import (
    accepting_orders, pilot_mode, pilot_emails, payos_ready, config_on,
    shipment_create_enabled, ghn_base, GHN_LIVE, GHN_TEST, parcel_info,
)
from backend.db import connect
from backend.catalog_review import local_images
from backend.mailer import mail_ready


def checked(fn):
    try:
        return bool(fn())
    except Exception:
        # Never print provider responses, headers, passwords, or customer data.
        return False


def admin_cidrs():
    nets = [ipaddress.ip_network(s.strip(), strict=False)
            for s in os.getenv("BENLY_ADMIN_CIDRS", "").split(",") if s.strip()]
    return bool(nets) and all(n.prefixlen > 0 for n in nets)


def ghn_shop_check():
    if ghn_base() not in (GHN_LIVE, GHN_TEST):
        return False
    shop = int(os.environ["GHN_SHOP_ID"])
    headers = {"Token": os.environ["GHN_TOKEN"]}
    offset = 0
    for _ in range(20):
        r = httpx.get(ghn_base()+"/v2/shop/all", headers=headers,
                      params={"offset": offset, "limit": 100}, timeout=12)
        r.raise_for_status()
        result = r.json()
        if result.get("code") != 200:
            return False
        data = result["data"]
        if any(int(s["_id"]) == shop and s.get("status") == 1 for s in data["shops"]):
            return True
        new_offset = data.get("last_offset")
        if not isinstance(new_offset, int) or new_offset <= offset:
            return False
        offset = new_offset
    return False


def smtp_check():
    mode = os.getenv("BENLY_SMTP_SECURITY", "starttls")
    if mode not in ("ssl", "starttls"):
        return False
    host, port = os.environ["BENLY_SMTP_HOST"], int(os.environ["BENLY_SMTP_PORT"])
    ctx = ssl.create_default_context()
    srv = (smtplib.SMTP_SSL(host, port, timeout=10, context=ctx) if mode == "ssl"
           else smtplib.SMTP(host, port, timeout=10))
    with srv:
        if mode == "starttls":
            srv.starttls(context=ctx)
        if os.getenv("BENLY_SMTP_USER"):
            srv.login(os.environ["BENLY_SMTP_USER"], os.environ["BENLY_SMTP_PASSWORD"])
        return True


def https_check():
    url = os.environ["BENLY_PUBLIC_URL"].rstrip("/")
    if urlsplit(url).scheme != "https":
        return False
    response = httpx.get(url+"/api/health",timeout=10)
    return response.status_code == 200 and response.json().get("version") == "5.0"


def report(providers=False):
    data = {"version": "5.0", "mode": "open" if accepting_orders() else
            "pilot" if pilot_mode() else "preview",
            "production": config_on("BENLY_PRODUCTION"),
            "secure_cookie": config_on("BENLY_SECURE_COOKIE"),
            "admin_cidrs_restricted": checked(admin_cidrs),
            "payos_keys_present": payos_ready(),
            "ghn_settings_present": bool(config_on("GHN_ENABLED") and
                os.getenv("GHN_TOKEN") and os.getenv("GHN_SHOP_ID","").isdigit()
                and ghn_base() in (GHN_LIVE, GHN_TEST)),
            "ghn_live": ghn_base() == GHN_LIVE,
            "parcel_configured": checked(lambda: parcel_info(1)),
            "smtp_settings_present": mail_ready(),
            "email_verification_required": config_on("BENLY_REQUIRE_VERIFIED_EMAIL"),
            "shipment_create_enabled": shipment_create_enabled(),
            "pilot_allowlist_present": bool(pilot_emails()),
            "wallet_enabled": config_on("BENLY_TOPUP_ENABLED"),
            "instagram_token_present": bool(os.getenv("IG_ACCESS_TOKEN"))}
    try:
        with connect() as c:
            rows = c.execute("SELECT status,media FROM products").fetchall()
            media = Path(os.getenv("MEDIA_ROOT","/data/media"))
            data["catalog"] = {
                "total": len(rows),
                "by_status": {s: sum(r["status"] == s for r in rows)
                              for s in sorted({r["status"] for r in rows})},
                "public_missing_local_image": sum(
                    r["status"] in ("available","sold","reserved") and not local_images(r,media)
                    for r in rows),
            }
            data["payments_attention"] = c.execute(
                "SELECT count(*) AS n FROM payment_intents WHERE status IN ('pending','review')"
            ).fetchone()["n"]
            data["database"] = True
    except Exception:
        data["database"] = False
    if providers:
        data["https_public_health"] = checked(https_check)
        data["ghn_shop_authenticated"] = checked(ghn_shop_check)
        data["smtp_tls_connected"] = checked(smtp_check)
    data["payos_live_verified"] = "manual signed webhook + approved payment test required"
    data["ready_to_open"] = "operator must verify payments, shipping, email, data and policies"
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--providers",action="store_true",help="Read-only GHN, TLS SMTP and HTTPS checks")
    args=parser.parse_args()
    print(json.dumps(report(args.providers),ensure_ascii=False,indent=2))
