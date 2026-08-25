#!/usr/bin/env python3
"""
CLI script for replicating Reporting Tags and Unit of Measurements across Zoho Organizations.
Uses configuration from test.json or .env.
"""

import json
import os
import sys
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

os.environ["NO_PROXY"] = "*"
HTTP_SESSION = requests.Session()
HTTP_SESSION.trust_env = False

def build_headers(cookie: str):
    csrf = ""
    if "zomcscook=" in cookie:
        csrf = "zomcsparam=" + cookie.split("zomcscook=")[1].split(";")[0]
    elif "CSRF_TOKEN=" in cookie:
        csrf = "zomcsparam=" + cookie.split("CSRF_TOKEN=")[1].split(";")[0]

    return {
        "Cookie": cookie,
        "X-ZCSRF-TOKEN": csrf,
        "Accept": "application/json",
        "Content-Type": "application/json;charset=UTF-8"
    }

def fetch_tags(domain, service, org_id, headers):
    url1 = f"https://{service}.{domain}/api/v3/reportingtags"
    try:
        r1 = HTTP_SESSION.get(url1, headers=headers, params={"organization_id": org_id}, verify=False, timeout=10)
        if r1.status_code == 200 and r1.json().get("code") == 0:
            return r1.json().get("reporting_tags") or r1.json().get("tags") or []
    except Exception:
        pass

    url2 = f"https://{service}.{domain}/api/v3/tags"
    try:
        r2 = HTTP_SESSION.get(url2, headers=headers, params={"organization_id": org_id}, verify=False, timeout=10)
        if r2.status_code == 200 and r2.json().get("code") == 0:
            return r2.json().get("tags") or r2.json().get("reporting_tags") or []
    except Exception:
        pass

    return []

def fetch_units(domain, service, org_id, headers):
    url = f"https://{service}.{domain}/api/v3/units"
    try:
        r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id}, verify=False, timeout=10)
        if r.status_code == 200 and r.json().get("code") == 0:
            return r.json().get("units", [])
    except Exception:
        pass
    return []

def run_replication():
    config_file = "test.json"
    if not os.path.exists(config_file):
        print(f"Error: Config file '{config_file}' not found.")
        sys.exit(1)

    with open(config_file, "r", encoding="utf-8") as f:
        config = json.load(f)

    master_domain = config.get("master_domain", "localzoho.com")
    child_domain = config.get("child_domain", "") or master_domain
    service = config.get("service", "erp")
    master_org = config.get("master_org_id", "")
    master_cookie = config.get("master_cookie", "")
    child_cookie = config.get("child_cookie", "") or master_cookie
    child_orgs = config.get("child_org_ids", [])

    headers_m = build_headers(master_cookie)
    headers_c = build_headers(child_cookie)

    print("=== STARTING REPORTING TAGS & UNITS REPLICATION ===")
    print(f"Master Org: {master_org} ({master_domain})")
    print(f"Child Orgs: {child_orgs} ({child_domain})")

    master_tags = fetch_tags(master_domain, service, master_org, headers_m)
    master_units = fetch_units(master_domain, service, master_org, headers_m)

    print(f"\nDiscovered {len(master_units)} Units of Measurement and {len(master_tags)} Reporting Tags in Master Org.")

    for child_org in child_orgs:
        print(f"\n>>> Syncing to Child Org {child_org} ({child_domain})...")

        # 1. Units of Measurement
        child_units = fetch_units(child_domain, service, child_org, headers_c)
        child_unit_map = {str(u.get("name") or u.get("unit") or "").strip().lower(): u for u in child_units}

        for mu in master_units:
            uname = str(mu.get("name") or mu.get("unit") or "").strip()
            if not uname: continue
            ukey = uname.lower()
            payload = {"name": uname, "unit": mu.get("unit") or uname}
            if mu.get("uqc"): payload["uqc"] = mu["uqc"]

            if ukey in child_unit_map:
                cu_id = child_unit_map[ukey].get("unit_id")
                r = HTTP_SESSION.put(f"https://{service}.{child_domain}/api/v3/units/{cu_id}", headers=headers_c, params={"organization_id": child_org}, json=payload, verify=False)
                print(f"  [Unit] Updated '{uname}' -> {r.status_code}")
            else:
                r = HTTP_SESSION.post(f"https://{service}.{child_domain}/api/v3/units", headers=headers_c, params={"organization_id": child_org}, json=payload, verify=False)
                print(f"  [Unit] Created '{uname}' -> {r.status_code}")

        # 2. Reporting Tags
        child_tags = fetch_tags(child_domain, service, child_org, headers_c)
        child_tag_map = {str(t.get("tag_name") or t.get("name") or "").strip().lower(): t for t in child_tags}

        for mt in master_tags:
            tname = str(mt.get("tag_name") or mt.get("name") or "").strip()
            if not tname: continue
            tkey = tname.lower()
            m_opts = mt.get("tag_options") or mt.get("options") or []
            m_ents = mt.get("entities") or []

            clean_opts = [{"option_name": str(o.get("option_name") or o.get("name") or "").strip()} for o in m_opts if str(o.get("option_name") or o.get("name") or "").strip()]
            clean_ents = [{"entity_name": str(e.get("entity_name") or e.get("name") or "").strip(), "is_enabled": e.get("is_enabled", True)} for e in m_ents if str(e.get("entity_name") or e.get("name") or "").strip()]

            payload = {
                "tag_name": tname,
                "tag_options": clean_opts,
                "entities": clean_ents or [{"entity_name": "invoice", "is_enabled": True}, {"entity_name": "bill", "is_enabled": True}]
            }

            if tkey in child_tag_map:
                ct_id = child_tag_map[tkey].get("tag_id") or child_tag_map[tkey].get("reporting_tag_id")
                r = HTTP_SESSION.put(f"https://{service}.{child_domain}/api/v3/reportingtags/{ct_id}", headers=headers_c, params={"organization_id": child_org}, json=payload, verify=False)
                print(f"  [Tag] Updated '{tname}' -> {r.status_code}")
            else:
                r = HTTP_SESSION.post(f"https://{service}.{child_domain}/api/v3/reportingtags", headers=headers_c, params={"organization_id": child_org}, json=payload, verify=False)
                print(f"  [Tag] Created '{tname}' -> {r.status_code}")

    print("\n=== REPLICATION COMPLETE ===")

if __name__ == "__main__":
    run_replication()
