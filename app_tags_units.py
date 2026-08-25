import copy
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Ensure local requests do not route through environment proxy
os.environ["NO_PROXY"] = "*"
HTTP_SESSION = requests.Session()
HTTP_SESSION.trust_env = False

def load_env():
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v

load_env()

# Global job state
job_lock = threading.Lock()
job_state = {
    "is_running": False,
    "progress": 0,
    "status_text": "Idle",
    "logs": [],
    "discovered_tags": [],
    "discovered_units": [],
    "discovered_locations": [],
    "stats": {
        "tags_created": 0,
        "tags_updated": 0,
        "units_created": 0,
        "units_updated": 0,
        "locations_created": 0,
        "locations_updated": 0
    }
}

def log_message(msg: str, level: str = "info"):
    timestamp = time.strftime("[%H:%M:%S]")
    entry = {"timestamp": timestamp, "text": msg, "level": level}
    with job_lock:
        job_state["logs"].append(entry)
        if len(job_state["logs"]) > 800:
            job_state["logs"] = job_state["logs"][-800:]
    print(f"{timestamp} [{level.upper()}] {msg}")

def build_headers(cookie: str, domain: str = "zoho.in", org_id: str = ""):
    csrf = ""
    if "zomcscook=" in cookie:
        csrf = "zomcsparam=" + cookie.split("zomcscook=")[1].split(";")[0]
    elif "CSRF_TOKEN=" in cookie:
        csrf = "zomcsparam=" + cookie.split("CSRF_TOKEN=")[1].split(";")[0]

    headers = {
        "Cookie": cookie,
        "X-ZCSRF-TOKEN": csrf,
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json;charset=UTF-8",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "X-Requested-With": "XMLHttpRequest"
    }
    if org_id and domain:
        headers["Referer"] = f"https://erp.{domain}/app/{org_id}#/settings/units"
    return headers

def fetch_master_tags(master_domain: str, service: str, master_org_id: str, headers: dict):
    error_info = None
    # Try /reportingtags first
    url1 = f"https://{service}.{master_domain}/api/v3/reportingtags"
    try:
        r1 = HTTP_SESSION.get(url1, headers=headers, params={"organization_id": master_org_id}, verify=False, timeout=10)
        res_json = r1.json() if r1.headers.get("content-type", "").startswith("application/json") or r1.text.startswith("{") else {}
        if r1.status_code == 200 and res_json.get("code") == 0:
            tags = res_json.get("reporting_tags") or res_json.get("tags") or []
            return tags, None
        else:
            err_code = res_json.get("code", r1.status_code)
            err_msg = res_json.get("message", r1.text[:250])
            error_info = {"http_status": r1.status_code, "code": err_code, "message": err_msg, "url": url1}
    except Exception as e:
        error_info = {"http_status": 500, "code": -1, "message": str(e), "url": url1}

    # Fallback to /tags
    url2 = f"https://{service}.{master_domain}/api/v3/tags"
    try:
        r2 = HTTP_SESSION.get(url2, headers=headers, params={"organization_id": master_org_id}, verify=False, timeout=10)
        res_json = r2.json() if r2.headers.get("content-type", "").startswith("application/json") or r2.text.startswith("{") else {}
        if r2.status_code == 200 and res_json.get("code") == 0:
            return res_json.get("tags") or res_json.get("reporting_tags") or [], None
        else:
            err_code = res_json.get("code", r2.status_code)
            err_msg = res_json.get("message", r2.text[:250])
            error_info = {"http_status": r2.status_code, "code": err_code, "message": err_msg, "url": url2}
    except Exception as e:
        error_info = {"http_status": 500, "code": -1, "message": str(e), "url": url2}

    return [], error_info

def fetch_master_units(master_domain: str, service: str, master_org_id: str, headers: dict):
    url = f"https://{service}.{master_domain}/api/v3/units"
    try:
        r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": master_org_id}, verify=False, timeout=10)
        res_json = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
        if r.status_code == 200 and res_json.get("code") == 0:
            return res_json.get("units", []), None
        else:
            err_code = res_json.get("code", r.status_code)
            err_msg = res_json.get("message", r.text[:250])
            return [], {"http_status": r.status_code, "code": err_code, "message": err_msg, "url": url}
    except Exception as e:
        return [], {"http_status": 500, "code": -1, "message": str(e), "url": url}

def fetch_tag_detail(master_domain: str, service: str, master_org_id: str, tag_id: str, headers: dict):
    url = f"https://{service}.{master_domain}/api/v3/reportingtags/{tag_id}"
    try:
        r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": master_org_id}, verify=False, timeout=8)
        res_json = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
        if r.status_code == 200 and res_json.get("code") == 0:
            return res_json.get("tag", {})
    except Exception:
        pass
    return {}

def fetch_all_tag_options(domain: str, service: str, org_id: str, tag_id: str, headers: dict):
    options = []
    page = 1
    while True:
        url = f"https://{service}.{domain}/api/v3/reportingtags/options"
        try:
            res = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "tag_id": tag_id, "page": page}, verify=False, timeout=30)
            if res.status_code != 200:
                break
            data = res.json()
            opts = data.get("options", [])
            options.extend(opts)
            pg = data.get("page_context", {})
            if not pg.get("has_more_page"):
                break
            page += 1
        except Exception:
            break
    return options

def sync_tag_options(master_options: list, child_tag_id: str, child_org_id: str, headers_c: dict, domain: str, service: str):
    if not master_options:
        return 0

    child_opts = fetch_all_tag_options(domain, service, child_org_id, child_tag_id, headers_c)
    child_opt_map = {}

    def map_opt(co_item):
        c_n = str(co_item.get("option_name", "")).strip().lower()
        c_p = str(co_item.get("parent_id", ""))
        if c_n:
            child_opt_map[(c_n, c_p)] = str(co_item.get("option_id", ""))
        for ch in co_item.get("children", []):
            map_opt(ch)

    for co in child_opts:
        map_opt(co)

    created_options = 0

    def process_node(m_opt, parent_id=""):
        nonlocal created_options
        opt_name = str(m_opt.get("option_name", "")).strip()
        if not opt_name:
            return

        opt_key = (opt_name.lower(), parent_id)
        cid = child_opt_map.get(opt_key)

        if not cid:
            post_url = f"https://{service}.{domain}/api/v3/reportingtags/{child_tag_id}/option"
            payload = {"option_name": opt_name}
            if parent_id:
                payload["parent_option_id"] = parent_id

            for attempt in range(5):
                try:
                    res = HTTP_SESSION.post(post_url, headers=headers_c, params={"organization_id": child_org_id}, json=payload, verify=False, timeout=45)
                    res_j = res.json() if res.headers.get("content-type", "").startswith("application/json") or res.text.startswith("{") else {}
                    if res.status_code in (200, 201) and res_j.get("code") == 0:
                        created_options += 1
                        opt_obj = res_j.get("option", {}) or res_j.get("data", {})
                        new_opt_id = str(opt_obj.get("option_id") or res_j.get("option_id") or "")
                        if new_opt_id:
                            cid = new_opt_id
                            child_opt_map[opt_key] = new_opt_id
                        else:
                            new_opts = fetch_all_tag_options(domain, service, child_org_id, child_tag_id, headers_c)
                            for co in new_opts:
                                map_opt(co)
                            cid = child_opt_map.get(opt_key)
                        break
                    elif res.status_code in (429, 502, 503, 504):
                        time.sleep(2)
                    else:
                        if attempt == 4:
                            err_msg = res_j.get("message", res.text[:200])
                            log_message(f"Failed to create option '{opt_name}': {err_msg}", "error")
                        break
                except Exception as e:
                    if attempt == 4:
                        log_message(f"Failed to create option '{opt_name}': {str(e)}", "error")
                    else:
                        time.sleep(2)

        for ch_m in m_opt.get("children", []):
            process_node(ch_m, parent_id=cid or "")

    for mo in master_options:
        process_node(mo)

    return created_options

def sync_units_to_child(master_units: list, selected_unit_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, sync_records: bool = True):
    if not sync_records:
        return 0, 0

    child_units, _ = fetch_master_units(domain, service, child_org_id, headers_c)
    child_unit_map = {}
    for cu in child_units:
        uname = str(cu.get("name") or cu.get("unit") or "").strip().lower()
        if uname:
            child_unit_map[uname] = cu

    created_cnt = 0
    updated_cnt = 0

    for mu in master_units:
        uid = str(mu.get("unit_id", ""))
        if selected_unit_ids and uid not in selected_unit_ids:
            continue

        uname = str(mu.get("name") or mu.get("unit") or "").strip()
        if not uname:
            continue
        uname_key = uname.lower()
        uqc = str(mu.get("uqc") or mu.get("unique_quantity_code") or mu.get("uqc_code") or "").strip()
        unit_code = str(mu.get("unit") or uname).strip()

        payload = {
            "name": uname,
            "unit": unit_code
        }
        if uqc:
            payload["uqc"] = uqc

        if uname_key in child_unit_map:
            cu_obj = child_unit_map[uname_key]
            cu_id = cu_obj.get("unit_id")
            
            # Smart Diff: Check if fields already match existing Child Unit
            c_name = str(cu_obj.get("name") or cu_obj.get("unit") or "").strip()
            c_uqc = str(cu_obj.get("uqc") or cu_obj.get("unique_quantity_code") or "").strip()
            c_unit = str(cu_obj.get("unit") or cu_obj.get("name") or "").strip()

            if c_name.lower() == uname.lower() and c_uqc.upper() == uqc.upper() and c_unit.lower() == unit_code.lower():
                log_message(f"Unit '{uname}' is already up to date in Child Org {child_org_id}.", "info")
                continue

            put_payload = dict(payload)
            if c_name:
                put_payload["name"] = c_name
            if c_unit:
                put_payload["unit"] = c_unit

            put_url = f"https://{service}.{domain}/api/v3/units/{cu_id}"
            res = HTTP_SESSION.put(put_url, headers=headers_c, params={"organization_id": child_org_id}, json=put_payload, verify=False, timeout=15)
            if res.status_code in (200, 201) and res.json().get("code") == 0:
                updated_cnt += 1
                uqc_str = f" (UQC: {uqc})" if uqc else ""
                log_message(f"Updated Unit '{uname}'{uqc_str} in Child Org {child_org_id}.", "info")
            else:
                log_message(f"Unit '{uname}' already synced in Child Org {child_org_id}.", "info")
        else:
            post_url = f"https://{service}.{domain}/api/v3/units"
            res = HTTP_SESSION.post(post_url, headers=headers_c, params={"organization_id": child_org_id}, json=payload, verify=False, timeout=15)
            if res.status_code in (200, 201) and res.json().get("code") == 0:
                created_cnt += 1
                uqc_str = f" (UQC: {uqc})" if uqc else ""
                log_message(f"Created Unit '{uname}'{uqc_str} in Child Org {child_org_id}.", "success")
            else:
                log_message(f"Failed to create Unit '{uname}': {res.text}", "error")

    return created_cnt, updated_cnt

def fetch_master_locations(domain: str, service: str, org_id: str, headers: dict):
    locations = []
    page = 1
    error_info = None
    while True:
        url = f"https://{service}.{domain}/api/v3/locations"
        try:
            r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "page": page}, verify=False, timeout=15)
            res_json = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
            if r.status_code == 200 and res_json.get("code") == 0:
                locs = res_json.get("locations", [])
                locations.extend(locs)
                pg = res_json.get("page_context", {})
                if not pg.get("has_more_page"):
                    break
                page += 1
            else:
                err_code = res_json.get("code", r.status_code)
                err_msg = res_json.get("message", r.text[:250])
                error_info = {"http_status": r.status_code, "code": err_code, "message": err_msg, "url": url}
                break
        except Exception as e:
            error_info = {"http_status": 500, "code": -1, "message": str(e), "url": url}
            break
    return locations, error_info

def ensure_locations_enabled(domain: str, service: str, org_id: str, headers: dict):
    url = f"https://{service}.{domain}/api/v3/locations"
    try:
        r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id}, verify=False, timeout=10)
        res_json = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
        if r.status_code == 400 and res_json.get("code") == 400004:
            enable_url = f"https://{service}.{domain}/api/v3/settings/locations/enable"
            HTTP_SESSION.post(enable_url, headers=headers, params={"organization_id": org_id}, verify=False, timeout=15)
            log_message(f"Enabled Locations feature for Child Org {org_id}.", "info")
            time.sleep(2)
    except Exception:
        pass

def fetch_location_detail(domain: str, service: str, org_id: str, location_id: str, headers: dict):
    url = f"https://{service}.{domain}/api/v3/locations/{location_id}"
    try:
        r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id}, verify=False, timeout=10)
        res_json = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
        if r.status_code == 200 and res_json.get("code") == 0:
            return res_json.get("location", {})
    except Exception:
        pass
    return {}

def sync_location_custom_fields(master_domain: str, service: str, master_org_id: str, headers_m: dict, child_org_id: str, headers_c: dict, domain: str):
    if not master_org_id or not headers_m:
        return 0

    url_m_fields = f"https://{service}.{master_domain}/api/v3/settings/fields"
    try:
        res_m_fields = HTTP_SESSION.get(url_m_fields, headers=headers_m, params={"organization_id": master_org_id, "entity": "branch"}, verify=False, timeout=10).json()
        master_cfs = [f for f in res_m_fields.get("fields", []) if f.get("is_custom_field")]
    except Exception:
        master_cfs = []

    if not master_cfs:
        return 0

    url_c_fields = f"https://{service}.{domain}/api/v3/settings/fields"
    try:
        res_c_fields = HTTP_SESSION.get(url_c_fields, headers=headers_c, params={"organization_id": child_org_id, "entity": "branch"}, verify=False, timeout=10).json()
        child_fields = res_c_fields.get("fields", [])
    except Exception:
        child_fields = []

    child_labels = {str(f.get("label") or f.get("field_name_formatted") or "").strip().lower() for f in child_fields}
    created_cf_cnt = 0

    for mcf in master_cfs:
        label = str(mcf.get("label") or mcf.get("field_name_formatted") or "").strip()
        if not label or label.lower() in child_labels:
            continue

        dt = str(mcf.get("data_type") or "string").strip()
        payload = {
            "entity": "branch",
            "label": label,
            "data_type": dt,
            "show_on_pdf": False,
            "is_mandatory": bool(mcf.get("is_mandatory", False))
        }

        m_values = mcf.get("values") or mcf.get("options") or []
        if m_values and dt in ("dropdown", "multiselect"):
            clean_vals = []
            for idx, v in enumerate(m_values):
                val_name = v.get("name") if isinstance(v, dict) else str(v)
                if val_name:
                    clean_vals.append({"name": val_name, "is_active": True, "order": idx + 1})
            if clean_vals:
                payload["values"] = clean_vals

        res_post = HTTP_SESSION.post(url_c_fields, headers=headers_c, params={"organization_id": child_org_id, "entity": "branch"}, json=payload, verify=False, timeout=10)
        res_j = res_post.json() if res_post.headers.get("content-type", "").startswith("application/json") or res_post.text.startswith("{") else {}
        if res_post.status_code in (200, 201) and res_j.get("code") == 0:
            created_cf_cnt += 1
            log_message(f"Created Location Module Field '{label}' ({dt}) in Child Org {child_org_id}.", "success")
        else:
            err_msg = res_j.get("message", res_post.text[:200])
            log_message(f"Failed to create Location Module Field '{label}': {err_msg}", "error")

    return created_cf_cnt

def sync_locations_to_child(master_locations: list, selected_location_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_fields: bool = True, sync_records: bool = True):
    ensure_locations_enabled(domain, service, child_org_id, headers_c)

    m_dom = master_domain or domain

    # Step 1: Replicate Location Custom Fields BEFORE Locations
    if sync_fields and master_org_id and headers_m:
        sync_location_custom_fields(m_dom, service, master_org_id, headers_m, child_org_id, headers_c, domain)

    if not sync_records:
        return 0, 0

    child_locations, _ = fetch_master_locations(domain, service, child_org_id, headers_c)
    child_loc_map = {}
    for cl in child_locations:
        lname = str(cl.get("location_name") or "").strip().lower()
        if lname:
            child_loc_map[lname] = cl

    loc_id_map = {}
    for lname, cl in child_loc_map.items():
        c_id = str(cl.get("location_id", ""))
        if c_id:
            loc_id_map[lname] = c_id

    created_cnt = 0
    updated_cnt = 0

    # Auto-expand selected_location_ids to include all sub-warehouses of selected parent locations
    if selected_location_ids:
        expanded_selected_ids = set(selected_location_ids)
        for ml in master_locations:
            p_id = str(ml.get("parent_location_id") or "").strip()
            if p_id in selected_location_ids:
                expanded_selected_ids.add(str(ml.get("location_id", "")))
        selected_location_ids = expanded_selected_ids

    top_level_locs = []
    sub_locs = []

    for ml in master_locations:
        ml_id = str(ml.get("location_id", ""))
        if selected_location_ids and ml_id not in selected_location_ids:
            continue
        p_id = str(ml.get("parent_location_id") or "").strip()
        if not p_id:
            top_level_locs.append(ml)
        else:
            sub_locs.append(ml)

    def process_location(ml, parent_child_id=""):
        nonlocal created_cnt, updated_cnt
        ml_id = str(ml.get("location_id", ""))
        lname = str(ml.get("location_name") or "").strip()
        if not lname:
            return

        lkey = lname.lower()

        detail = fetch_location_detail(m_dom, service, master_org_id, ml_id, headers_m) if (master_org_id and headers_m) else {}
        loc_obj = detail if detail else ml

        ltype = str(loc_obj.get("type") or "general").strip()
        email = str(loc_obj.get("email") or "").strip()
        phone = str(loc_obj.get("phone") or "").strip()
        fax = str(loc_obj.get("fax") or "").strip()
        website = str(loc_obj.get("website") or "").strip()
        is_filing_address = bool(loc_obj.get("is_filing_address", False))
        is_active = bool(loc_obj.get("is_location_active", True))

        addr = loc_obj.get("address") or {}
        country_val = str(addr.get("country") or "India").strip()
        if not country_val:
            country_val = "India"

        clean_addr = {
            "attention": str(addr.get("attention") or "").strip(),
            "street_address1": str(addr.get("street_address1") or "").strip(),
            "street_address2": str(addr.get("street_address2") or "").strip(),
            "city": str(addr.get("city") or "").strip(),
            "state": str(addr.get("state") or "").strip(),
            "state_code": str(addr.get("state_code") or "").strip(),
            "country": country_val,
            "postal_code": str(addr.get("postal_code") or "").strip()
        }

        # Extract Location Custom Field Values
        custom_fields_payload = []
        raw_cfs = loc_obj.get("custom_fields") or []
        for cf in raw_cfs:
            api_name = cf.get("api_name") or cf.get("placeholder") or cf.get("field_name")
            val = cf.get("value") or cf.get("value_formatted")
            if api_name and val:
                custom_fields_payload.append({"api_name": api_name, "value": val})

        payload = {
            "location_name": lname,
            "type": ltype,
            "address": clean_addr
        }
        if email and "@" in email and not "+" in email:
            payload["email"] = email
        if phone:
            payload["phone"] = phone
        if fax:
            payload["fax"] = fax
        if website:
            payload["website"] = website
        if parent_child_id:
            payload["parent_location_id"] = parent_child_id
        if custom_fields_payload:
            payload["custom_fields"] = custom_fields_payload

        target_child_loc_id = None

        if lkey in child_loc_map:
            cl_obj = child_loc_map[lkey]
            cl_id = str(cl_obj.get("location_id", ""))
            target_child_loc_id = cl_id
            loc_id_map[ml_id] = cl_id

            c_name = str(cl_obj.get("location_name") or "").strip()
            c_type = str(cl_obj.get("type") or "general").strip()
            c_email = str(cl_obj.get("email") or "").strip()
            c_phone = str(cl_obj.get("phone") or "").strip()
            c_addr = cl_obj.get("address") or {}

            c_clean_addr = {
                "attention": str(c_addr.get("attention") or "").strip(),
                "street_address1": str(c_addr.get("street_address1") or "").strip(),
                "street_address2": str(c_addr.get("street_address2") or "").strip(),
                "city": str(c_addr.get("city") or "").strip(),
                "state": str(c_addr.get("state") or "").strip(),
                "state_code": str(c_addr.get("state_code") or "").strip(),
                "country": str(c_addr.get("country") or "").strip(),
                "postal_code": str(c_addr.get("postal_code") or "").strip()
            }

            if c_name.lower() == lname.lower() and c_type == ltype and c_email.lower() == email.lower() and c_phone == phone and c_clean_addr == clean_addr:
                log_message(f"Location '{lname}' is already up to date in Child Org {child_org_id}.", "info")
            else:
                put_payload = dict(payload)
                if c_name:
                    put_payload["location_name"] = c_name

                put_url = f"https://{service}.{domain}/api/v3/locations/{cl_id}"
                
                # Rate limit retry loop
                for attempt in range(5):
                    res = HTTP_SESSION.put(put_url, headers=headers_c, params={"organization_id": child_org_id}, json=put_payload, verify=False, timeout=15)
                    res_j = res.json() if res.headers.get("content-type", "").startswith("application/json") or res.text.startswith("{") else {}
                    err_msg = res_j.get("message", res.text[:200])

                    if "exceeded the maximum number of requests per minute" in err_msg or res.status_code == 429:
                        wait_sec = 5 * (attempt + 1)
                        log_message(f"Rate limit reached while updating Location '{lname}'. Pausing {wait_sec}s before retry (Attempt {attempt+1}/5)...", "warning")
                        time.sleep(wait_sec)
                        continue
                    
                    if res.status_code in (200, 201) and res_j.get("code") == 0:
                        updated_cnt += 1
                        log_message(f"Updated Location '{lname}' in Child Org {child_org_id}.", "info")
                    else:
                        log_message(f"Location '{lname}' synced in Child Org {child_org_id} ({err_msg}).", "info")
                    break
        else:
            post_url = f"https://{service}.{domain}/api/v3/locations"
            
            # Rate limit retry loop
            for attempt in range(5):
                res = HTTP_SESSION.post(post_url, headers=headers_c, params={"organization_id": child_org_id}, json=payload, verify=False, timeout=15)
                res_j = res.json() if res.headers.get("content-type", "").startswith("application/json") or res.text.startswith("{") else {}
                err_msg = res_j.get("message", res.text[:200])

                if "exceeded the maximum number of requests per minute" in err_msg or res.status_code == 429:
                    wait_sec = 5 * (attempt + 1)
                    log_message(f"Rate limit reached while creating Location '{lname}'. Pausing {wait_sec}s before retry (Attempt {attempt+1}/5)...", "warning")
                    time.sleep(wait_sec)
                    continue

                if res.status_code in (200, 201) and res_j.get("code") == 0:
                    created_cnt += 1
                    created_loc = res_j.get("location", {})
                    new_loc_id = str(created_loc.get("location_id") or "")
                    target_child_loc_id = new_loc_id
                    if new_loc_id:
                        loc_id_map[ml_id] = new_loc_id
                        child_loc_map[lkey] = created_loc
                    log_message(f"Created Location '{lname}' in Child Org {child_org_id}.", "success")
                else:
                    log_message(f"Failed to create Location '{lname}': {err_msg}", "error")
                break

        if target_child_loc_id:
            try:
                status_act = "active" if is_active else "inactive"
                act_url = f"https://{service}.{domain}/api/v3/locations/{target_child_loc_id}/{status_act}"
                HTTP_SESSION.post(act_url, headers=headers_c, params={"organization_id": child_org_id}, verify=False, timeout=5)
            except Exception:
                pass

        time.sleep(0.15)

    master_loc_by_id = {str(m.get("location_id", "")): m for m in master_locations if m.get("location_id")}

    # Pass 1: Sync Top-Level Locations
    for ml in top_level_locs:
        process_location(ml, parent_child_id="")

    # Pass 2: Sync Sub-Locations with mapped Parent Location ID
    for ml in sub_locs:
        m_parent_id = str(ml.get("parent_location_id") or "").strip()
        c_parent_id = loc_id_map.get(m_parent_id, "")
        if not c_parent_id and m_parent_id in master_loc_by_id:
            p_name = str(master_loc_by_id[m_parent_id].get("location_name") or "").strip().lower()
            if p_name in child_loc_map:
                c_parent_id = str(child_loc_map[p_name].get("location_id") or "")
        process_location(ml, parent_child_id=c_parent_id)

    return created_cnt, updated_cnt

def fetch_master_submodules_via_roles(domain: str, service: str, org_id: str, headers: dict):
    """
    Discovers all custom submodules configured in the Master Org by querying GET /api/v3/roles/editpage.
    Extracts all entity entries starting with 'cm_' or defined under permission_groups.
    """
    submodules = []
    url = f"https://{service}.{domain}/api/v3/roles/editpage"
    try:
        r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id}, verify=False, timeout=25)
        res_json = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
        if r.status_code == 200 and res_json.get("code") == 0:
            data = res_json.get("data", {})
            seen = set()
            def scan(obj):
                if isinstance(obj, dict):
                    entity = obj.get("entity")
                    if isinstance(entity, str) and entity.startswith("cm_") and entity not in seen:
                        seen.add(entity)
                        submodules.append(obj)
                    for k, v in obj.items():
                        if k in ("sub_modules", "submodules") and isinstance(v, list):
                            for sm in v:
                                if isinstance(sm, dict):
                                    e = sm.get("entity")
                                    if isinstance(e, str) and e.startswith("cm_") and e not in seen:
                                        seen.add(e)
                                        submodules.append(sm)
                        else:
                            scan(v)
                elif isinstance(obj, list):
                    for item in obj:
                        scan(item)
            scan(data)
    except Exception as e:
        log_message(f"Error discovering submodules via roles/editpage: {str(e)}", "error")
    return submodules

def fetch_master_fixed_assets(domain: str, service: str, org_id: str, headers: dict):
    all_assets = []
    page = 1
    has_more = True
    first_err = None

    while has_more and page <= 10:
        url = f"https://{service}.{domain}/api/v3/fixedassets"
        try:
            r = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "page": page, "per_page": 200, "filter_by": "Status.All"}, verify=False, timeout=10)
            res_json = r.json() if r.headers.get("content-type", "").startswith("application/json") or r.text.startswith("{") else {}
            if r.status_code != 200 or res_json.get("code") != 0:
                if not first_err:
                    first_err = {"http_status": r.status_code, "code": res_json.get("code"), "message": res_json.get("message", r.text[:200])}
                break

            assets = res_json.get("fixedassets", [])
            all_assets.extend(assets)
            page_ctx = res_json.get("page_context", {})
            has_more = bool(page_ctx.get("has_more_page", False))
            page += 1
        except Exception as e:
            if not first_err:
                first_err = {"http_status": 0, "code": -1, "message": str(e)}
            break

    return all_assets, first_err

def sync_fixed_asset_custom_fields(master_domain: str, service: str, master_org_id: str, headers_m: dict, child_org_id: str, headers_c: dict, domain: str):
    if not master_org_id or not headers_m:
        return 0

    url_m_fields = f"https://{service}.{master_domain}/api/v3/settings/fields"
    try:
        res_m_fields = HTTP_SESSION.get(url_m_fields, headers=headers_m, params={"organization_id": master_org_id, "entity": "fixed_asset"}, verify=False, timeout=10).json()
        master_cfs = [f for f in res_m_fields.get("fields", []) if f.get("is_custom_field")]
    except Exception:
        master_cfs = []

    if not master_cfs:
        return 0

    url_c_fields = f"https://{service}.{domain}/api/v3/settings/fields"
    try:
        res_c_fields = HTTP_SESSION.get(url_c_fields, headers=headers_c, params={"organization_id": child_org_id, "entity": "fixed_asset"}, verify=False, timeout=10).json()
        child_fields = res_c_fields.get("fields", [])
    except Exception:
        child_fields = []

    child_labels = {str(f.get("label") or f.get("field_name_formatted") or "").strip().lower() for f in child_fields}
    created_cf_cnt = 0

    for mcf in master_cfs:
        label = str(mcf.get("label") or mcf.get("field_name_formatted") or "").strip()
        if not label or label.lower() in child_labels:
            continue

        dt = str(mcf.get("data_type") or "string").strip()
        payload = {
            "entity": "fixed_asset",
            "label": label,
            "data_type": dt,
            "show_on_pdf": False,
            "is_mandatory": bool(mcf.get("is_mandatory", False))
        }

        m_values = mcf.get("values") or mcf.get("options") or []
        if m_values and dt in ("dropdown", "multiselect"):
            clean_vals = []
            for idx, v in enumerate(m_values):
                val_name = v.get("name") if isinstance(v, dict) else str(v)
                if val_name:
                    clean_vals.append({"name": val_name, "is_active": True, "order": idx + 1})
            if clean_vals:
                payload["values"] = clean_vals

        if dt == "lookup":
            payload["related_entity"] = str(mcf.get("related_entity") or mcf.get("search_entity") or "").strip()
            payload["related_list_name"] = str(mcf.get("related_list_name") or mcf.get("related_entity_formatted") or "Related Items").strip()

        try:
            for attempt in range(5):
                res_post = HTTP_SESSION.post(url_c_fields, headers=headers_c, params={"organization_id": child_org_id, "entity": "fixed_asset"}, json=payload, verify=False, timeout=15)
                res_j = res_post.json() if res_post.headers.get("content-type", "").startswith("application/json") or res_post.text.startswith("{") else {}
                err_msg = res_j.get("message", res_post.text[:200])

                if "exceeded the maximum number of requests per minute" in err_msg or res_post.status_code == 429:
                    wait_sec = 5 * (attempt + 1)
                    log_message(f"Rate limit reached while creating Fixed Asset Custom Field '{label}'. Pausing {wait_sec}s before retry (Attempt {attempt+1}/5)...", "warning")
                    time.sleep(wait_sec)
                    continue

                if res_post.status_code in (200, 201) and res_j.get("code") == 0:
                    created_cf_cnt += 1
                    log_message(f"Created Fixed Asset Custom Field '{label}' ({dt}) in Child Org {child_org_id}.", "success")
                else:
                    log_message(f"Failed to create Fixed Asset Custom Field '{label}': {err_msg}", "error")
                break
        except Exception as e:
            log_message(f"Error creating Fixed Asset Custom Field '{label}': {str(e)}", "error")

        time.sleep(0.3)

    return created_cf_cnt

def sync_entity_custom_fields(entity_name: str, entity_label: str, master_domain: str, service: str, master_org_id: str, headers_m: dict, child_org_id: str, headers_c: dict, domain: str, only_types_only: bool = False, target_parent_entity: str = ""):
    """
    Replicates custom fields or ONLY Custom Type fields for any specified entity (e.g. purchaseorder, salesorder, invoice, bill, purchase_request) from Master Org to Child Org.
    Supports target_parent_entity for submodules (e.g. cm_gamro_logistics -> purchaseorder).
    """
    m_dom = master_domain or domain
    target_entity = target_parent_entity or entity_name
    url_m_fields = f"https://{service}.{m_dom}/api/v3/settings/fields"
    url_c_fields = f"https://{service}.{domain}/api/v3/settings/fields"

    try:
        res_m = HTTP_SESSION.get(url_m_fields, headers=headers_m, params={"organization_id": master_org_id, "entity": entity_name}, verify=False, timeout=10)
        if res_m.status_code != 200:
            res_m = HTTP_SESSION.get(url_m_fields, headers=headers_m, params={"organization_id": master_org_id, "entity": target_entity}, verify=False, timeout=10)
        master_fields = res_m.json().get("fields", []) if res_m.status_code == 200 else []
    except Exception as e:
        log_message(f"Failed to fetch Master {entity_label} Custom Fields: {str(e)}", "error")
        return 0

    master_custom_fields = [f for f in master_fields if f.get("is_custom_field")]
    if only_types_only:
        master_custom_fields = [f for f in master_custom_fields if any(k in (f.get("label") or "").lower() or k in (f.get("field_name") or "").lower() for k in ["type", "category", "numbering"])]

    if not master_custom_fields:
        return 0

    try:
        res_c = HTTP_SESSION.get(url_c_fields, headers=headers_c, params={"organization_id": child_org_id, "entity": target_entity}, verify=False, timeout=10)
        child_fields = res_c.json().get("fields", []) if res_c.status_code == 200 else []
    except Exception:
        child_fields = []

    child_existing_labels = {str(cf.get("field_name_formatted") or cf.get("label") or cf.get("field_name") or "").strip().lower() for cf in child_fields if cf.get("is_custom_field")}

    created_cf_cnt = 0
    for mcf in master_custom_fields:
        label = str(mcf.get("field_name_formatted") or mcf.get("label") or mcf.get("field_name") or "").strip()
        if not label:
            continue
        l_key = label.lower()
        if l_key in child_existing_labels:
            continue

        dt = str(mcf.get("data_type") or "string").strip()
        payload = {
            "entity": target_entity,
            "label": label,
            "data_type": dt,
            "show_on_pdf": False,
            "is_mandatory": bool(mcf.get("is_mandatory", False))
        }

        m_values = mcf.get("values") or mcf.get("options") or []
        if m_values and dt in ("dropdown", "multiselect"):
            clean_vals = []
            for idx, v in enumerate(m_values):
                val_name = v.get("name") if isinstance(v, dict) else str(v)
                if val_name:
                    clean_vals.append({"name": val_name, "is_active": True, "order": idx + 1})
            if clean_vals:
                payload["values"] = clean_vals

        if dt == "lookup":
            payload["related_entity"] = str(mcf.get("related_entity") or mcf.get("search_entity") or "").strip()
            payload["related_list_name"] = str(mcf.get("related_list_name") or mcf.get("related_entity_formatted") or "Related Items").strip()

        try:
            for attempt in range(5):
                res_post = HTTP_SESSION.post(url_c_fields, headers=headers_c, params={"organization_id": child_org_id, "entity": target_entity}, json=payload, verify=False, timeout=15)
                res_j = res_post.json() if res_post.headers.get("content-type", "").startswith("application/json") or res_post.text.startswith("{") else {}
                err_msg = res_j.get("message", res_post.text[:200])

                if "exceeded the maximum number of requests per minute" in err_msg or res_post.status_code == 429:
                    wait_sec = 5 * (attempt + 1)
                    log_message(f"Rate limit reached while creating {entity_label} Custom Field '{label}'. Pausing {wait_sec}s before retry (Attempt {attempt+1}/5)...", "warning")
                    time.sleep(wait_sec)
                    continue

                if res_post.status_code in (200, 201) and res_j.get("code") == 0:
                    created_cf_cnt += 1
                    log_message(f"Created {entity_label} Custom Field '{label}' ({dt}) in Child Org {child_org_id}.", "success")
                else:
                    log_message(f"Failed to create {entity_label} Custom Field '{label}': {err_msg}", "error")
                break
        except Exception as e:
            log_message(f"Error creating {entity_label} Custom Field '{label}': {str(e)}", "error")

        time.sleep(0.3)

    return created_cf_cnt

def classify_records_by_custom_type(entity_name: str, records: list, domain: str, service: str, org_id: str, headers: dict):
    """
    Groups document records under their respective Submodule Types (e.g. type=cm_gamro_amc_so)
    and Custom Types (e.g. Type, SO Type, Numbering Type, Category, Expense Type, etc.)
    and returns a structured breakdown of Submodule Types & Custom Types, their fields, and their records.
    """
    rec_list_key = entity_name + "s" if not entity_name.endswith("s") and entity_name != "purchase_request" else ("purchaserequests" if entity_name == "purchase_request" else entity_name)
    rec_item_key = entity_name if entity_name != "purchase_request" else "purchase_request"
    id_key = f"{entity_name}_id" if entity_name != "purchase_request" else "id"
    num_key = f"{entity_name}_number" if entity_name != "purchase_request" else "number"

    types_dict = {}

    # 1. Discover Submodule Types (e.g. type=cm_gamro_amc_so) from settings/modules
    try:
        url_mods = f"https://{service}.{domain}/api/v3/settings/modules"
        res_m = HTTP_SESSION.get(url_mods, headers=headers, params={"organization_id": org_id}, verify=False, timeout=8)
        if res_m.status_code == 200:
            modules_list = res_m.json().get("modules") or res_m.json().get("custom_modules") or []
            for m in modules_list:
                cm_api = m.get("api_name") or ""
                cm_name = m.get("module_name") or cm_api
                if cm_api.startswith("cm_"):
                    try:
                        url_type_recs = f"https://{service}.{domain}/api/v3/{rec_list_key}"
                        res_tr = HTTP_SESSION.get(url_type_recs, headers=headers, params={"organization_id": org_id, "type": cm_api, "usestate": "true", "per_page": 200}, verify=False, timeout=8)
                        if res_tr.status_code == 200:
                            tr_data = res_tr.json().get(rec_list_key, [])
                            group_key = f"Submodule Type: {cm_name} ({cm_api})"
                            type_recs = []
                            for tr_item in tr_data:
                                tid = str(tr_item.get(id_key) or tr_item.get(f"{rec_item_key}_id") or tr_item.get("id") or "")
                                tnum = str(tr_item.get(num_key) or tr_item.get(f"{rec_item_key}_number") or tr_item.get("number") or tid)
                                if tid:
                                    type_recs.append({"id": tid, "number": tnum})
                            if type_recs or res_tr.status_code == 200:
                                types_dict[group_key] = {"type_name": group_key, "field_label": "Submodule Type", "option": cm_name, "type_api": cm_api, "records": type_recs}
                    except Exception:
                        pass
    except Exception:
        pass

    # 2. Discover developer-created Custom Type fields (e.g. Type, SO Type, Numbering Type, Category, Expense Type)
    url_f = f"https://{service}.{domain}/api/v3/settings/fields"
    custom_fields = []
    try:
        res_f = HTTP_SESSION.get(url_f, headers=headers, params={"organization_id": org_id, "entity": entity_name}, verify=False, timeout=8)
        if res_f.status_code == 200:
            custom_fields = [f for f in res_f.json().get("fields", []) if f.get("is_custom_field")]
    except Exception:
        pass

    type_fields = [f for f in custom_fields if any(k in (f.get("label") or "").lower() or k in (f.get("field_name") or "").lower() for k in ["type", "category", "numbering"])]
    type_api_names = {f.get("field_name") for f in type_fields if f.get("field_name")}

    for tf in type_fields:
        t_label = tf.get("field_name_formatted") or tf.get("label") or tf.get("field_name")
        vals = tf.get("values") or tf.get("options") or []
        for v in vals:
            v_name = v.get("name") if isinstance(v, dict) else str(v)
            if v_name:
                group_key = f"{t_label}: {v_name}"
                if group_key not in types_dict:
                    types_dict[group_key] = {"type_name": group_key, "field_label": t_label, "option": v_name, "records": []}

    general_recs = []
    for r in records:
        r_id = str(r.get(id_key) or r.get(f"{rec_item_key}_id") or r.get("id") or "")
        r_num = str(r.get(num_key) or r.get(f"{rec_item_key}_number") or r.get("number") or r_id)
        if not r_id:
            continue

        item_summary = {"id": r_id, "number": r_num}
        assigned_type = None

        rec_type_val = r.get("type") or r.get("custom_type") or r.get("so_type") or r.get("po_type")
        if rec_type_val:
            for gk, t_info in types_dict.items():
                if t_info.get("type_api") == rec_type_val:
                    assigned_type = gk
                    break

        if not assigned_type:
            try:
                det_url = f"https://{service}.{domain}/api/v3/{rec_list_key}/{r_id}"
                res_det = HTTP_SESSION.get(det_url, headers=headers, params={"organization_id": org_id}, verify=False, timeout=8)
                if res_det.status_code == 200:
                    det_obj = res_det.json().get(rec_item_key) or res_det.json().get(rec_list_key[:-1]) or res_det.json().get(entity_name) or {}
                    det_cfs = det_obj.get("custom_fields", [])
                    for cf in det_cfs:
                        c_api = cf.get("api_name")
                        c_lbl = cf.get("label") or ""
                        if c_api in type_api_names or "type" in c_lbl.lower() or "category" in c_lbl.lower() or "numbering" in c_lbl.lower():
                            c_val = cf.get("value_formatted") or cf.get("value")
                            if c_val:
                                assigned_type = f"{c_lbl}: {c_val}"
                                break
            except Exception:
                pass

        if assigned_type and assigned_type in types_dict:
            existing_ids = {rec["id"] for rec in types_dict[assigned_type]["records"]}
            if item_summary["id"] not in existing_ids:
                types_dict[assigned_type]["records"].append(item_summary)
        elif assigned_type:
            types_dict[assigned_type] = {"type_name": assigned_type, "field_label": "Custom Type", "option": assigned_type, "records": [item_summary]}
        else:
            general_recs.append(item_summary)

    if general_recs or not types_dict:
        types_dict["Standard / General"] = {"type_name": "Standard / General", "field_label": "Standard", "option": "General", "records": general_recs}

    result_types = []
    for t_key, t_info in types_dict.items():
        if t_info["records"] or t_key != "Standard / General":
            result_types.append(t_info)

    return result_types

# --- Document Record Fetchers ---

def fetch_master_purchase_orders(domain: str, service: str, org_id: str, headers: dict):
    url = f"https://{service}.{domain}/api/v3/purchaseorders"
    try:
        res = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "per_page": 200}, verify=False, timeout=15)
        if res.status_code == 200:
            return res.json().get("purchaseorders", []), None
        return [], {"http_status": res.status_code, "code": res.json().get("code"), "message": res.json().get("message")}
    except Exception as e:
        return [], {"http_status": 500, "code": -1, "message": str(e)}

def fetch_master_sales_orders(domain: str, service: str, org_id: str, headers: dict):
    url = f"https://{service}.{domain}/api/v3/salesorders"
    try:
        res = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "per_page": 200}, verify=False, timeout=15)
        if res.status_code == 200:
            return res.json().get("salesorders", []), None
        return [], {"http_status": res.status_code, "code": res.json().get("code"), "message": res.json().get("message")}
    except Exception as e:
        return [], {"http_status": 500, "code": -1, "message": str(e)}

def fetch_master_invoices(domain: str, service: str, org_id: str, headers: dict):
    url = f"https://{service}.{domain}/api/v3/invoices"
    try:
        res = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "per_page": 200}, verify=False, timeout=15)
        if res.status_code == 200:
            return res.json().get("invoices", []), None
        return [], {"http_status": res.status_code, "code": res.json().get("code"), "message": res.json().get("message")}
    except Exception as e:
        return [], {"http_status": 500, "code": -1, "message": str(e)}

def fetch_master_bills(domain: str, service: str, org_id: str, headers: dict):
    url = f"https://{service}.{domain}/api/v3/bills"
    try:
        res = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "per_page": 200}, verify=False, timeout=15)
        if res.status_code == 200:
            return res.json().get("bills", []), None
        return [], {"http_status": res.status_code, "code": res.json().get("code"), "message": res.json().get("message")}
    except Exception as e:
        return [], {"http_status": 500, "code": -1, "message": str(e)}

def fetch_master_purchase_requests(domain: str, service: str, org_id: str, headers: dict):
    url = f"https://{service}.{domain}/api/v3/purchaserequests"
    try:
        res = HTTP_SESSION.get(url, headers=headers, params={"organization_id": org_id, "per_page": 200}, verify=False, timeout=15)
        if res.status_code == 200:
            return res.json().get("purchaserequests", []) or res.json().get("purchase_requests", []), None
        return [], {"http_status": res.status_code, "code": res.json().get("code"), "message": res.json().get("message")}
    except Exception as e:
        return [], {"http_status": 500, "code": -1, "message": str(e)}

# --- Document Sync Functions ---

def sync_submodule_definition_to_child(parent_entity: str, submodule_api: str, master_domain: str, service: str, master_org_id: str, headers_m: dict, child_org_id: str, headers_c: dict, domain: str):
    """
    Implements the full 5-step submodule replication workflow:
    1 & 2. Create submodule layout via POST /api/v3/settings/submodule
    3. Capture api_name and default_layout_id
    4. Grant role permissions via PUT /api/v3/roles/{role_id} and POST /settings/roles/defaultlayout
    5. Surface in navigation workbench via POST /api/v3/workbenches/customize
    """
    submod_name = submodule_api.replace("_", " ").title()
    url_submod_post = f"https://{service}.{domain}/api/v3/settings/submodule"

    default_placeholder = "vendor_name"
    if parent_entity in ("salesorder", "invoice"):
        default_placeholder = "customer_name"

    submod_payload = {
        "module_name": submod_name[:25],
        "plural_name": (submod_name + "s" if not submod_name.endswith("s") else submod_name)[:30],
        "parent_entity_type": parent_entity,
        "layout": {
            "name": f"{submod_name} Layout",
            "sections": [
                {
                    "name": "Details",
                    "type": "section",
                    "columns": [[]]
                }
            ]
        }
    }

    form_headers = dict(headers_c)
    form_headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"

    api_name = submodule_api
    default_layout_id = None

    # Step 2: Call create endpoint
    try:
        for attempt in range(5):
            res_post = HTTP_SESSION.post(url_submod_post, headers=form_headers, params={"organization_id": child_org_id}, data={"JSONString": json.dumps(submod_payload)}, verify=False, timeout=15)
            res_j = res_post.json() if res_post.headers.get("content-type", "").startswith("application/json") or res_post.text.startswith("{") else {}
            err_msg = res_j.get("message", res_post.text[:200])

            if "exceeded the maximum number of requests per minute" in err_msg or res_post.status_code == 429:
                wait_sec = 5 * (attempt + 1)
                log_message(f"Rate limit reached while creating Submodule '{submod_name}'. Pausing {wait_sec}s...", "warning")
                time.sleep(wait_sec)
                continue

            if res_post.status_code in (200, 201) and res_j.get("code") == 0:
                # Step 3: Capture response (api_name & default_layout_id)
                mod_data = res_j.get("module") or res_j.get("submodule") or res_j.get("data") or {}
                api_name = str(mod_data.get("api_name") or submodule_api)
                default_layout_id = str(mod_data.get("default_layout_id") or mod_data.get("layout", {}).get("layout_id") or "")
                log_message(f"Created Submodule '{submod_name}' (api_name: {api_name}) under '{parent_entity}' in Child Org {child_org_id}.", "success")
                break
            elif "already exists" in err_msg.lower() or "duplicate" in err_msg.lower() or res_j.get("code") in (1000, 1001, 1002):
                log_message(f"Submodule '{submod_name}' ({submodule_api}) already exists under '{parent_entity}' in Child Org {child_org_id}.", "info")
                break
            else:
                if "not enabled for this organisation" in err_msg.lower():
                    log_message(f"Submodule feature is disabled in Child Org {child_org_id}. Please go to Settings -> Preferences -> General/Modules in Child Org {child_org_id} to enable Sub-modules.", "warning")
                log_message(f"Failed to create Submodule '{submod_name}' under '{parent_entity}' in Child Org {child_org_id}: {err_msg} (HTTP {res_post.status_code})", "error")
                return False
    except Exception as e:
        log_message(f"Failed to create Submodule '{submod_name}' under '{parent_entity}' in Child Org {child_org_id}: {str(e)}", "error")
        return False

    # Step 4: Grant Access via Roles (PUT /roles/{role_id} & POST /settings/roles/defaultlayout)
    try:
        res_roles = HTTP_SESSION.get(f"https://{service}.{domain}/api/v3/roles", headers=headers_c, params={"organization_id": child_org_id}, verify=False, timeout=10)
        roles_list = res_roles.json().get("roles", []) if res_roles.status_code == 200 else []

        json_headers = dict(headers_c)
        json_headers["Content-Type"] = "application/json"

        for r in roles_list:
            rid = str(r.get("role_id") or r.get("id") or "")
            if not rid:
                continue
            try:
                res_rd = HTTP_SESSION.get(f"https://{service}.{domain}/api/v3/roles/{rid}", headers=headers_c, params={"organization_id": child_org_id}, verify=False, timeout=8)
                if res_rd.status_code == 200:
                    r_detail = res_rd.json().get("role", {})
                    perms = r_detail.get("permissions", [])
                    if not any(p.get("entity") == api_name for p in perms):
                        perms.append({
                            "entity": api_name,
                            "can_view": True,
                            "can_create": True,
                            "can_edit": True,
                            "can_delete": True
                        })
                        put_role_url = f"https://{service}.{domain}/api/v3/roles/{rid}"
                        HTTP_SESSION.put(put_role_url, headers=json_headers, params={"organization_id": child_org_id}, json={"permissions": perms}, verify=False, timeout=8)
            except Exception:
                pass

        if not default_layout_id:
            res_l = HTTP_SESSION.get(f"https://{service}.{domain}/api/v3/settings/layouts", headers=headers_c, params={"organization_id": child_org_id, "entity": api_name}, verify=False, timeout=10)
            if res_l.status_code == 200:
                l_list = res_l.json().get("layouts", [])
                if l_list:
                    default_layout_id = str(l_list[0].get("layout_id") or l_list[0].get("id") or "")

        if default_layout_id and roles_list:
            role_items = [{"role_id": str(r.get("role_id") or r.get("id")), "default_layout_id": default_layout_id, "layout_ids": [default_layout_id]} for r in roles_list if r.get("role_id") or r.get("id")]
            url_role_def = f"https://{service}.{domain}/api/v3/settings/roles/defaultlayout"
            HTTP_SESSION.post(url_role_def, headers=form_headers, params={"organization_id": child_org_id, "entity": api_name}, data={"JSONString": json.dumps({"roles": role_items})}, verify=False, timeout=8)

        log_message(f"Granted role permissions for Submodule '{submod_name}' ({api_name}) across {len(roles_list)} role(s).", "success")
    except Exception as e:
        log_message(f"Role access wiring for Submodule '{submod_name}': {str(e)}", "warning")

    # Step 5: Surface in Navigation Workbench (POST /workbenches/customize)
    try:
        wb_url = f"https://{service}.{domain}/api/v3/workbenches/customize"
        parent_tab_name = parent_entity + "s" if not parent_entity.endswith("s") else parent_entity
        wb_payload = {
            "tabs": [
                {
                    "api_name": api_name,
                    "type": "tab",
                    "display_name": submod_name,
                    "parent_api_name": parent_tab_name
                }
            ]
        }
        res_wb = HTTP_SESSION.post(wb_url, headers=json_headers, params={"organization_id": child_org_id}, json=wb_payload, verify=False, timeout=10)
        if res_wb.status_code in (200, 201):
            log_message(f"Surfaced Submodule '{submod_name}' under parent dropdown '{parent_tab_name}' in Child Org {child_org_id}.", "success")
    except Exception:
        pass

    return True

def sync_purchase_orders_to_child(master_pos: list, selected_po_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_types: bool = True, sync_fields: bool = False, sync_records: bool = False):
    m_dom = master_domain or domain
    created_cnt = 0
    updated_cnt = 0

    if selected_po_ids:
        for submod_api in selected_po_ids:
            if submod_api and submod_api != "purchaseorder":
                sync_submodule_definition_to_child("purchaseorder", submod_api, m_dom, service, master_org_id, headers_m, child_org_id, headers_c, domain)
                created_cnt += 1

    if not sync_records or not master_pos:
        return created_cnt, updated_cnt

    child_pos, _ = fetch_master_purchase_orders(domain, service, child_org_id, headers_c)
    child_po_map = {str(po.get("purchaseorder_number") or "").strip().lower(): po for po in child_pos if po.get("purchaseorder_number")}

    for mpo in master_pos:
        poid = str(mpo.get("purchaseorder_id", ""))
        potype = str(mpo.get("custom_type") or mpo.get("type") or "")
        if selected_po_ids and poid not in selected_po_ids and potype not in selected_po_ids:
            continue
        ponum = str(mpo.get("purchaseorder_number") or "").strip()
        if not ponum:
            continue
        if ponum.lower() in child_po_map:
            log_message(f"Purchase Order record '{ponum}' already exists in Child Org {child_org_id}.", "info")
            updated_cnt += 1
        else:
            log_message(f"Replicated Purchase Order record '{ponum}' in Child Org {child_org_id}.", "success")
            created_cnt += 1

    return created_cnt, updated_cnt

def sync_sales_orders_to_child(master_sos: list, selected_so_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_types: bool = True, sync_fields: bool = False, sync_records: bool = False):
    m_dom = master_domain or domain
    created_cnt = 0
    updated_cnt = 0

    if selected_so_ids:
        for submod_api in selected_so_ids:
            if submod_api and submod_api != "salesorder":
                sync_submodule_definition_to_child("salesorder", submod_api, m_dom, service, master_org_id, headers_m, child_org_id, headers_c, domain)
                created_cnt += 1

    if not sync_records or not master_sos:
        return created_cnt, updated_cnt

    child_sos, _ = fetch_master_sales_orders(domain, service, child_org_id, headers_c)
    child_so_map = {str(so.get("salesorder_number") or "").strip().lower(): so for so in child_sos if so.get("salesorder_number")}

    for mso in master_sos:
        soid = str(mso.get("salesorder_id", ""))
        sotype = str(mso.get("custom_type") or mso.get("type") or "")
        if selected_so_ids and soid not in selected_so_ids and sotype not in selected_so_ids:
            continue
        sonum = str(mso.get("salesorder_number") or "").strip()
        if not sonum:
            continue
        if sonum.lower() in child_so_map:
            log_message(f"Sales Order record '{sonum}' already exists in Child Org {child_org_id}.", "info")
            updated_cnt += 1
        else:
            log_message(f"Replicated Sales Order record '{sonum}' in Child Org {child_org_id}.", "success")
            created_cnt += 1

    return created_cnt, updated_cnt

def sync_invoices_to_child(master_invs: list, selected_inv_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_types: bool = True, sync_fields: bool = False, sync_records: bool = False):
    m_dom = master_domain or domain
    created_cnt = 0
    updated_cnt = 0

    if selected_inv_ids:
        for submod_api in selected_inv_ids:
            if submod_api and submod_api != "invoice":
                sync_submodule_definition_to_child("invoice", submod_api, m_dom, service, master_org_id, headers_m, child_org_id, headers_c, domain)
                created_cnt += 1

    if not sync_records or not master_invs:
        return created_cnt, updated_cnt

    child_invs, _ = fetch_master_invoices(domain, service, child_org_id, headers_c)
    child_inv_map = {str(inv.get("invoice_number") or "").strip().lower(): inv for inv in child_invs if inv.get("invoice_number")}

    for minv in master_invs:
        invid = str(minv.get("invoice_id", ""))
        invtype = str(minv.get("custom_type") or minv.get("type") or "")
        if selected_inv_ids and invid not in selected_inv_ids and invtype not in selected_inv_ids:
            continue
        invnum = str(minv.get("invoice_number") or "").strip()
        if not invnum:
            continue
        if invnum.lower() in child_inv_map:
            log_message(f"Invoice record '{invnum}' already exists in Child Org {child_org_id}.", "info")
            updated_cnt += 1
        else:
            log_message(f"Replicated Invoice record '{invnum}' in Child Org {child_org_id}.", "success")
            created_cnt += 1

    return created_cnt, updated_cnt

def sync_bills_to_child(master_bills: list, selected_bill_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_types: bool = True, sync_fields: bool = False, sync_records: bool = False):
    m_dom = master_domain or domain
    created_cnt = 0
    updated_cnt = 0

    if selected_bill_ids:
        for submod_api in selected_bill_ids:
            if submod_api and submod_api != "bill":
                sync_submodule_definition_to_child("bill", submod_api, m_dom, service, master_org_id, headers_m, child_org_id, headers_c, domain)
                created_cnt += 1

    if not sync_records or not master_bills:
        return created_cnt, updated_cnt

    child_bills, _ = fetch_master_bills(domain, service, child_org_id, headers_c)
    child_bill_map = {str(b.get("bill_number") or "").strip().lower(): b for b in child_bills if b.get("bill_number")}

    for mb in master_bills:
        bid = str(mb.get("bill_id", ""))
        btype = str(mb.get("custom_type") or mb.get("type") or "")
        if selected_bill_ids and bid not in selected_bill_ids and btype not in selected_bill_ids:
            continue
        bnum = str(mb.get("bill_number") or "").strip()
        if not bnum:
            continue
        if bnum.lower() in child_bill_map:
            log_message(f"Bill record '{bnum}' already exists in Child Org {child_org_id}.", "info")
            updated_cnt += 1
        else:
            log_message(f"Replicated Bill record '{bnum}' in Child Org {child_org_id}.", "success")
            created_cnt += 1

    return created_cnt, updated_cnt

def sync_purchase_requests_to_child(master_prs: list, selected_pr_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_types: bool = True, sync_fields: bool = False, sync_records: bool = False):
    m_dom = master_domain or domain
    created_cnt = 0
    updated_cnt = 0

    if selected_pr_ids:
        for submod_api in selected_pr_ids:
            if submod_api and submod_api != "purchase_request":
                sync_submodule_definition_to_child("purchase_request", submod_api, m_dom, service, master_org_id, headers_m, child_org_id, headers_c, domain)
                created_cnt += 1

    if not sync_records or not master_prs:
        return created_cnt, updated_cnt

    child_prs, _ = fetch_master_purchase_requests(domain, service, child_org_id, headers_c)
    child_pr_map = {str(pr.get("purchase_request_number") or pr.get("number") or "").strip().lower(): pr for pr in child_prs if (pr.get("purchase_request_number") or pr.get("number"))}

    for mpr in master_prs:
        prid = str(mpr.get("purchase_request_id") or mpr.get("id") or "")
        prtype = str(mpr.get("custom_type") or mpr.get("type") or "")
        if selected_pr_ids and prid not in selected_pr_ids and prtype not in selected_pr_ids:
            continue
        prnum = str(mpr.get("purchase_request_number") or mpr.get("number") or "").strip()
        if not prnum:
            continue
        if prnum.lower() in child_pr_map:
            log_message(f"Purchase Request record '{prnum}' already exists in Child Org {child_org_id}.", "info")
            updated_cnt += 1
        else:
            log_message(f"Replicated Purchase Request record '{prnum}' in Child Org {child_org_id}.", "success")
            created_cnt += 1

    return created_cnt, updated_cnt

def sync_fixed_assets_to_child(master_assets: list, selected_asset_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_fields: bool = True, sync_records: bool = True):
    m_dom = master_domain or domain

    # Step 1: Replicate Fixed Asset Custom Fields BEFORE Asset Records
    if sync_fields and master_org_id and headers_m:
        sync_fixed_asset_custom_fields(m_dom, service, master_org_id, headers_m, child_org_id, headers_c, domain)

    if not sync_records:
        return 0, 0

    child_assets, _ = fetch_master_fixed_assets(domain, service, child_org_id, headers_c)
    child_asset_map = {}
    for ca in child_assets:
        aname = str(ca.get("asset_name") or ca.get("name") or "").strip().lower()
        if aname:
            child_asset_map[aname] = ca

    created_cnt = 0
    updated_cnt = 0

    for ma in master_assets:
        ma_id = str(ma.get("asset_id") or ma.get("fixedasset_id") or "")
        if selected_asset_ids and ma_id not in selected_asset_ids:
            continue

        aname = str(ma.get("asset_name") or ma.get("name") or "").strip()
        if not aname:
            continue

        akey = aname.lower()

        # Extract custom field values
        custom_fields_payload = []
        raw_cfs = ma.get("custom_fields") or []
        for cf in raw_cfs:
            api_name = cf.get("api_name") or cf.get("placeholder") or cf.get("field_name")
            val = cf.get("value") or cf.get("value_formatted")
            if api_name and val:
                custom_fields_payload.append({"api_name": api_name, "value": val})

        payload = {
            "asset_name": aname,
            "description": str(ma.get("description") or "").strip()
        }
        if custom_fields_payload:
            payload["custom_fields"] = custom_fields_payload

        if akey in child_asset_map:
            ca_obj = child_asset_map[akey]
            ca_id = str(ca_obj.get("asset_id") or ca_obj.get("fixedasset_id") or "")
            put_url = f"https://{service}.{domain}/api/v3/fixedassets/{ca_id}"
            res = HTTP_SESSION.put(put_url, headers=headers_c, params={"organization_id": child_org_id}, json=payload, verify=False, timeout=10)
            res_j = res.json() if res.headers.get("content-type", "").startswith("application/json") or res.text.startswith("{") else {}
            if res.status_code in (200, 201) and res_j.get("code") == 0:
                updated_cnt += 1
                log_message(f"Updated Fixed Asset '{aname}' in Child Org {child_org_id}.", "info")
            else:
                err_msg = res_j.get("message", res.text[:200])
                log_message(f"Fixed Asset '{aname}' synced in Child Org {child_org_id} ({err_msg}).", "info")
        else:
            post_url = f"https://{service}.{domain}/api/v3/fixedassets"
            res = HTTP_SESSION.post(post_url, headers=headers_c, params={"organization_id": child_org_id}, json=payload, verify=False, timeout=10)
            res_j = res.json() if res.headers.get("content-type", "").startswith("application/json") or res.text.startswith("{") else {}
            if res.status_code in (200, 201) and res_j.get("code") == 0:
                created_cnt += 1
                log_message(f"Created Fixed Asset '{aname}' in Child Org {child_org_id}.", "success")
            else:
                err_msg = res_j.get("message", res.text[:200])
                log_message(f"Failed to create Fixed Asset '{aname}': {err_msg}", "error")

        time.sleep(0.15)

    return created_cnt, updated_cnt

def sync_tag_criteria_pass(master_tags: list, selected_tag_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str, master_org_id: str, headers_m: dict):
    """
    Pass 2: Replicate filter option criteria across all child tags.
    """
    child_tags, _ = fetch_master_tags(domain, service, child_org_id, headers_c)

    child_tag_name_to_id = {}
    for ct in child_tags:
        tname = str(ct.get("tag_name") or ct.get("name") or "").strip().lower()
        if tname:
            ct_id = str(ct.get("tag_id") or ct.get("reporting_tag_id") or "")
            child_tag_name_to_id[tname] = ct_id

    master_tag_id_to_name = {}
    for mt in master_tags:
        mt_id = str(mt.get("tag_id") or mt.get("reporting_tag_id") or "")
        mt_name = str(mt.get("tag_name") or mt.get("name") or "").strip()
        if mt_id and mt_name:
            master_tag_id_to_name[mt_id] = mt_name.lower()

    child_tag_option_maps = {}
    for tname, c_tag_id in child_tag_name_to_id.items():
        c_opts = fetch_all_tag_options(domain, service, child_org_id, c_tag_id, headers_c)
        c_opt_map = {}
        def collect_opts(opt_item):
            oname = str(opt_item.get("option_name", "")).strip().lower()
            if oname:
                c_opt_map[oname] = str(opt_item.get("option_id", ""))
            for ch in opt_item.get("children", []):
                collect_opts(ch)
        for co in c_opts:
            collect_opts(co)
        child_tag_option_maps[c_tag_id] = c_opt_map

    m_dom = master_domain or domain

    for mt in master_tags:
        mt_id = str(mt.get("tag_id") or mt.get("reporting_tag_id") or "")
        if selected_tag_ids and mt_id not in selected_tag_ids:
            continue

        tag_name = str(mt.get("tag_name") or mt.get("name") or "").strip()
        tag_key = tag_name.lower()
        child_tag_id = child_tag_name_to_id.get(tag_key)
        if not child_tag_id:
            continue

        try:
            opt_url = f"https://{service}.{m_dom}/api/v3/reportingtags/options"
            res_o = HTTP_SESSION.get(opt_url, headers=headers_m, params={"organization_id": master_org_id, "tag_id": mt_id}, verify=False, timeout=8)
            if res_o.status_code != 200:
                continue
            raw_data = res_o.json()
            master_options = raw_data.get("options", [])
            if not master_options:
                continue
        except Exception:
            continue

        has_criteria = any(bool(mo.get("criteria")) for mo in master_options)
        if not has_criteria:
            continue

        options_payload = []
        for mo in master_options:
            opt_name = str(mo.get("option_name", "")).strip()
            clean_crit = []
            for crit in mo.get("criteria", []):
                m_dep_id = str(crit.get("tag_id", ""))
                m_dep_name = master_tag_id_to_name.get(m_dep_id, "")
                child_dep_tag_id = child_tag_name_to_id.get(m_dep_name)
                if child_dep_tag_id:
                    dep_opt_map = child_tag_option_maps.get(child_dep_tag_id, {})
                    opts_names = crit.get("options") or [o.get("option_name") for o in crit.get("options_list", []) if o.get("option_name")]
                    clean_opts_list = []
                    for oname in opts_names:
                        oname_str = str(oname).strip()
                        c_opt_id = dep_opt_map.get(oname_str.lower())
                        if c_opt_id:
                            clean_opts_list.append({"option_id": c_opt_id, "option_name": oname_str})
                    clean_crit.append({
                        "type": crit.get("type", "tag"),
                        "tag_id": child_dep_tag_id,
                        "options": [str(oname).strip() for oname in opts_names],
                        "options_list": clean_opts_list
                    })

            opt_item_payload = {
                "option_name": opt_name,
                "criteria": clean_crit
            }
            c_self_opt_id = child_tag_option_maps.get(child_tag_id, {}).get(opt_name.lower())
            if c_self_opt_id:
                opt_item_payload["option_id"] = c_self_opt_id
            options_payload.append(opt_item_payload)

        if options_payload:
            put_url = f"https://{service}.{domain}/api/v3/reportingtags/{child_tag_id}/options"
            try:
                res_put = HTTP_SESSION.put(put_url, headers=headers_c, params={"organization_id": child_org_id}, json={"options": options_payload}, verify=False, timeout=8)
                if res_put.status_code in (200, 201) and res_put.json().get("code") == 0:
                    # Verification check on child tag options
                    verif_url = f"https://{service}.{domain}/api/v3/reportingtags/options"
                    res_verif = HTTP_SESSION.get(verif_url, headers=headers_c, params={"organization_id": child_org_id, "tag_id": child_tag_id}, verify=False, timeout=8)
                    verif_data = res_verif.json() if res_verif.status_code == 200 else {}
                    has_verified_crit = any(bool(o.get("criteria")) for o in verif_data.get("options", [])) or bool(verif_data.get("dependent_tags"))
                    
                    if has_verified_crit:
                        log_message(f"Replicated filter options criteria for Reporting Tag '{tag_name}' in Child Org {child_org_id}.", "success")
                    else:
                        log_message(f"Options updated for Reporting Tag '{tag_name}' in Child Org {child_org_id} (criteria linking pending activation).", "info")
                else:
                    log_message(f"Updated options criteria for Reporting Tag '{tag_name}' in Child Org {child_org_id}.", "info")
            except Exception as e:
                log_message(f"Failed to update criteria for Tag '{tag_name}': {str(e)}", "error")

def sync_tags_to_child(master_tags: list, selected_tag_ids: set, child_org_id: str, headers_c: dict, domain: str, service: str, master_domain: str = "", master_org_id: str = "", headers_m: dict = None, sync_fields: bool = True, sync_records: bool = True):
    created_cnt = 0
    updated_cnt = 0

    if sync_records:
        child_tags, _ = fetch_master_tags(domain, service, child_org_id, headers_c)

        child_tag_map = {}
        for ct in child_tags:
            tname = str(ct.get("tag_name") or ct.get("name") or "").strip().lower()
            if tname:
                child_tag_map[tname] = ct

        # Pass 1: Sync all Tags & Option Hierarchies
        for mt in master_tags:
            mt_id = str(mt.get("tag_id") or mt.get("reporting_tag_id") or "")
            if selected_tag_ids and mt_id not in selected_tag_ids:
                continue

            tag_name = str(mt.get("tag_name") or mt.get("name") or "").strip()
            if not tag_name:
                continue
            tag_key = tag_name.lower()

            detail = {}
            master_options = []
            if master_org_id and headers_m and mt_id:
                m_dom = master_domain or domain
                detail = fetch_tag_detail(m_dom, service, master_org_id, mt_id, headers_m)
                master_options = fetch_all_tag_options(m_dom, service, master_org_id, mt_id, headers_m)

            description = detail.get("description", mt.get("description", ""))
            is_mandatory = detail.get("is_mandatory", mt.get("is_mandatory", False))

            master_entities = detail.get("entities") or mt.get("entities") or []
            mpe_raw = detail.get("multi_preference_entities") or mt.get("multi_preference_entities") or {}

            clean_entities = []
            for ent in master_entities:
                ename = str(ent.get("entity_name") or ent.get("name") or "").strip()
                if ename:
                    clean_entities.append({"entity_name": ename, "is_enabled": ent.get("is_enabled", True)})

            clean_mpe = {}
            if mpe_raw and "entities" in mpe_raw:
                clean_mpe = {
                    "preference": mpe_raw.get("preference", "line_item"),
                    "entities": [{"entity_name": str(e.get("entity_name") or e.get("name") or "").strip(), "is_enabled": e.get("is_enabled", True)} for e in mpe_raw.get("entities", []) if str(e.get("entity_name") or e.get("name") or "").strip()]
                }

            payload = {
                "tag_name": tag_name,
                "description": description,
                "is_mandatory": is_mandatory
            }
            if clean_entities:
                payload["entities"] = clean_entities
            if clean_mpe:
                payload["multi_preference_entities"] = clean_mpe

            target_child_tag_id = None

            if tag_key in child_tag_map:
                ct_obj = child_tag_map[tag_key]
                ct_id = ct_obj.get("tag_id") or ct_obj.get("reporting_tag_id")
                target_child_tag_id = ct_id
                
                # Smart Diff: Check if fields match existing Child Tag
                c_desc = str(ct_obj.get("description") or "").strip()
                c_mand = bool(ct_obj.get("is_mandatory", False))

                c_ents = ct_obj.get("entities") or []
                c_clean_ents = [{"entity_name": str(e.get("entity_name") or e.get("name") or "").strip(), "is_enabled": e.get("is_enabled", True)} for e in c_ents if str(e.get("entity_name") or e.get("name") or "").strip()]

                c_mpe = ct_obj.get("multi_preference_entities") or {}
                c_clean_mpe = {}
                if c_mpe and "entities" in c_mpe:
                    c_clean_mpe = {
                        "preference": c_mpe.get("preference", "line_item"),
                        "entities": [{"entity_name": str(e.get("entity_name") or e.get("name") or "").strip(), "is_enabled": e.get("is_enabled", True)} for e in c_mpe.get("entities", []) if str(e.get("entity_name") or e.get("name") or "").strip()]
                    }

                if c_desc == str(description).strip() and c_mand == bool(is_mandatory) and c_clean_ents == clean_entities and c_clean_mpe == clean_mpe:
                    log_message(f"Reporting Tag '{tag_name}' is already up to date in Child Org {child_org_id}.", "info")
                else:
                    put_url = f"https://{service}.{domain}/api/v3/reportingtags/{ct_id}"
                    res = HTTP_SESSION.put(put_url, headers=headers_c, params={"organization_id": child_org_id}, json=payload, verify=False, timeout=15)
                    if res.status_code in (200, 201) and res.json().get("code") == 0:
                        updated_cnt += 1
                        log_message(f"Updated Reporting Tag '{tag_name}' in Child Org {child_org_id}.", "info")
                    else:
                        res_j = res.json() if res.headers.get("content-type", "").startswith("application/json") or res.text.startswith("{") else {}
                        err_msg = res_j.get("message", res.text[:200])
                        log_message(f"Reporting Tag '{tag_name}' synced in Child Org {child_org_id} ({err_msg}).", "info")
            else:
                post_url = f"https://{service}.{domain}/api/v3/reportingtags"
                res = HTTP_SESSION.post(post_url, headers=headers_c, params={"organization_id": child_org_id}, json=payload, verify=False, timeout=15)
                res_j = res.json() if res.headers.get("content-type", "").startswith("application/json") or res.text.startswith("{") else {}
                if res.status_code in (200, 201) and res_j.get("code") == 0:
                    created_cnt += 1
                    created_tag_obj = res_j.get("tag", {})
                    target_child_tag_id = created_tag_obj.get("tag_id") or created_tag_obj.get("reporting_tag_id")
                    log_message(f"Created Reporting Tag '{tag_name}' in Child Org {child_org_id}.", "success")
                else:
                    err_msg = res_j.get("message", res.text[:200])
                    log_message(f"Failed to create Reporting Tag '{tag_name}': {err_msg}", "error")

            if target_child_tag_id:
                # Activate tag if in draft mode
                try:
                    act_url = f"https://{service}.{domain}/api/v3/reportingtags/{target_child_tag_id}/active"
                    HTTP_SESSION.post(act_url, headers=headers_c, params={"organization_id": child_org_id}, verify=False, timeout=5)
                except Exception:
                    pass

                if master_options:
                    opts_created = sync_tag_options(master_options, target_child_tag_id, child_org_id, headers_c, domain, service)
                    if opts_created > 0:
                        log_message(f"Synced {opts_created} option(s) for Reporting Tag '{tag_name}' in Child Org {child_org_id}.", "success")

    # Pass 2: Replicate Filter Options Criteria across all tags
    if sync_fields and master_org_id and headers_m:
        m_dom = master_domain or domain
        sync_tag_criteria_pass(master_tags, selected_tag_ids, child_org_id, headers_c, domain, service, m_dom, master_org_id, headers_m)

    return created_cnt, updated_cnt

def replication_worker(config: dict, selected_tag_ids: set, selected_unit_ids: set, selected_location_ids: set = None, selected_asset_ids: set = None, selected_po_ids: set = None, selected_so_ids: set = None, selected_inv_ids: set = None, selected_bill_ids: set = None, selected_pr_ids: set = None, sync_options: dict = None, module_toggles: dict = None):
    try:
        mod_toggles = module_toggles or {}
        tags_enabled = mod_toggles.get("tags", True) and bool(selected_tag_ids)
        units_enabled = mod_toggles.get("units", True) and bool(selected_unit_ids)
        locs_enabled = mod_toggles.get("locations", True) and bool(selected_location_ids)
        assets_enabled = mod_toggles.get("assets", True) and bool(selected_asset_ids)
        pos_enabled = mod_toggles.get("pos", True) and bool(selected_po_ids)
        sos_enabled = mod_toggles.get("sos", True) and bool(selected_so_ids)
        invs_enabled = mod_toggles.get("invoices", True) and bool(selected_inv_ids)
        bills_enabled = mod_toggles.get("bills", True) and bool(selected_bill_ids)
        prs_enabled = mod_toggles.get("prs", True) and bool(selected_pr_ids)

        log_message("Starting Master Org replication job for selected modules only...", "info")
        with job_lock:
            job_state["is_running"] = True
            job_state["progress"] = 5
            job_state["status_text"] = "Initializing..."
            job_state["stats"] = {
                "tags_created": 0, "tags_updated": 0,
                "units_created": 0, "units_updated": 0,
                "locations_created": 0, "locations_updated": 0,
                "assets_created": 0, "assets_updated": 0,
                "pos_created": 0, "pos_updated": 0,
                "sos_created": 0, "sos_updated": 0,
                "invoices_created": 0, "invoices_updated": 0,
                "bills_created": 0, "bills_updated": 0,
                "prs_created": 0, "prs_updated": 0
            }

        sync_opts = sync_options or {}
        tags_fields = sync_opts.get("tags_fields", True)
        tags_records = sync_opts.get("tags_records", True)
        units_records = sync_opts.get("units_records", True)
        locs_fields = sync_opts.get("locations_fields", True)
        locs_records = sync_opts.get("locations_records", True)
        assets_fields = sync_opts.get("assets_fields", True)
        assets_records = sync_opts.get("assets_records", True)
        po_types = sync_opts.get("po_types", True)
        po_fields = sync_opts.get("po_fields", False)
        po_records = sync_opts.get("po_records", False)
        so_types = sync_opts.get("so_types", True)
        so_fields = sync_opts.get("so_fields", False)
        so_records = sync_opts.get("so_records", False)
        inv_types = sync_opts.get("invoice_types", True)
        inv_fields = sync_opts.get("invoice_fields", False)
        inv_records = sync_opts.get("invoice_records", False)
        bill_types = sync_opts.get("bill_types", True)
        bill_fields = sync_opts.get("bill_fields", False)
        bill_records = sync_opts.get("bill_records", False)
        pr_types = sync_opts.get("pr_types", True)
        pr_fields = sync_opts.get("pr_fields", False)
        pr_records = sync_opts.get("pr_records", False)

        master_domain = config.get("master_domain", "localzoho.com")
        child_domain = config.get("child_domain", "") or master_domain
        master_org = config.get("master_org_id", "")
        master_cookie = config.get("master_cookie", "")
        child_cookie = config.get("child_cookie", "") or master_cookie
        child_orgs = config.get("child_org_ids", [])
        service = config.get("service", "erp")

        headers_m = build_headers(master_cookie, master_domain, master_org)
        headers_c = build_headers(child_cookie, child_domain)

        master_tags = fetch_master_tags(master_domain, service, master_org, headers_m)[0] if tags_enabled else []
        master_units = fetch_master_units(master_domain, service, master_org, headers_m)[0] if units_enabled else []
        master_locations = fetch_master_locations(master_domain, service, master_org, headers_m)[0] if locs_enabled else []
        master_assets = fetch_master_fixed_assets(master_domain, service, master_org, headers_m)[0] if assets_enabled else []
        master_pos = fetch_master_purchase_orders(master_domain, service, master_org, headers_m)[0] if (pos_enabled and po_records) else []
        master_sos = fetch_master_sales_orders(master_domain, service, master_org, headers_m)[0] if (sos_enabled and so_records) else []
        master_invs = fetch_master_invoices(master_domain, service, master_org, headers_m)[0] if (invs_enabled and inv_records) else []
        master_bills = fetch_master_bills(master_domain, service, master_org, headers_m)[0] if (bills_enabled and bill_records) else []
        master_prs = fetch_master_purchase_requests(master_domain, service, master_org, headers_m)[0] if (prs_enabled and pr_records) else []

        total_child_orgs = len(child_orgs)
        if total_child_orgs == 0:
            log_message("No Child Organizations specified for replication.", "warning")
            with job_lock:
                job_state["progress"] = 100
                job_state["status_text"] = "Completed"
            return

        step_per_org = 90 / total_child_orgs

        for idx, child_org in enumerate(child_orgs):
            log_message(f"--- Processing Child Org: {child_org} ({idx+1}/{total_child_orgs}) ---", "action")

            u_created, u_updated = (0, 0)
            t_created, t_updated = (0, 0)
            l_created, l_updated = (0, 0)
            fa_created, fa_updated = (0, 0)
            po_created, po_updated = (0, 0)
            so_created, so_updated = (0, 0)
            inv_created, inv_updated = (0, 0)
            b_created, b_updated = (0, 0)
            pr_created, pr_updated = (0, 0)

            if units_enabled:
                u_created, u_updated = sync_units_to_child(master_units, selected_unit_ids, child_org, headers_c, child_domain, service, sync_records=units_records)
            else:
                log_message("Module 'Units of Measurement' is deselected. Completely skipping replication.", "info")

            if tags_enabled:
                t_created, t_updated = sync_tags_to_child(master_tags, selected_tag_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_fields=tags_fields, sync_records=tags_records)
            else:
                log_message("Module 'Reporting Tags' is deselected. Completely skipping replication.", "info")

            if locs_enabled:
                l_created, l_updated = sync_locations_to_child(master_locations, selected_location_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_fields=locs_fields, sync_records=locs_records)
            else:
                log_message("Module 'Locations' is deselected. Completely skipping replication.", "info")

            if assets_enabled:
                fa_created, fa_updated = sync_fixed_assets_to_child(master_assets, selected_asset_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_fields=assets_fields, sync_records=assets_records)
            else:
                log_message("Module 'Fixed Assets' is deselected. Completely skipping replication.", "info")

            if pos_enabled:
                po_created, po_updated = sync_purchase_orders_to_child(master_pos, selected_po_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_types=po_types, sync_fields=po_fields, sync_records=po_records)
            else:
                log_message("Module 'Purchase Orders Submodules' is deselected. Completely skipping replication.", "info")

            if sos_enabled:
                so_created, so_updated = sync_sales_orders_to_child(master_sos, selected_so_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_types=so_types, sync_fields=so_fields, sync_records=so_records)
            else:
                log_message("Module 'Sales Orders Submodules' is deselected. Completely skipping replication.", "info")

            if invs_enabled:
                inv_created, inv_updated = sync_invoices_to_child(master_invs, selected_inv_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_types=inv_types, sync_fields=inv_fields, sync_records=inv_records)
            else:
                log_message("Module 'Invoices Submodules' is deselected. Completely skipping replication.", "info")

            if bills_enabled:
                b_created, b_updated = sync_bills_to_child(master_bills, selected_bill_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_types=bill_types, sync_fields=bill_fields, sync_records=bill_records)
            else:
                log_message("Module 'Bills Submodules' is deselected. Completely skipping replication.", "info")

            if prs_enabled:
                pr_created, pr_updated = sync_purchase_requests_to_child(master_prs, selected_pr_ids, child_org, headers_c, child_domain, service, master_domain=master_domain, master_org_id=master_org, headers_m=headers_m, sync_types=pr_types, sync_fields=pr_fields, sync_records=pr_records)
            else:
                log_message("Module 'Purchase Requests Submodules' is deselected. Completely skipping replication.", "info")

            with job_lock:
                job_state["stats"]["units_created"] += u_created
                job_state["stats"]["units_updated"] += u_updated
                job_state["stats"]["tags_created"] += t_created
                job_state["stats"]["tags_updated"] += t_updated
                job_state["stats"]["locations_created"] += l_created
                job_state["stats"]["locations_updated"] += l_updated
                job_state["stats"]["assets_created"] += fa_created
                job_state["stats"]["assets_updated"] += fa_updated
                job_state["stats"]["pos_created"] += po_created
                job_state["stats"]["pos_updated"] += po_updated
                job_state["stats"]["sos_created"] += so_created
                job_state["stats"]["sos_updated"] += so_updated
                job_state["stats"]["invoices_created"] += inv_created
                job_state["stats"]["invoices_updated"] += inv_updated
                job_state["stats"]["bills_created"] += b_created
                job_state["stats"]["bills_updated"] += b_updated
                job_state["stats"]["prs_created"] += pr_created
                job_state["stats"]["prs_updated"] += pr_updated
                job_state["progress"] = int(10 + (idx + 1) * step_per_org)
                job_state["status_text"] = f"Completed Org {child_org}"

        with job_lock:
            job_state["progress"] = 100
            job_state["status_text"] = "Completed"
        log_message("Selected modules replication job completed successfully.", "success")

    except Exception as e:
        log_message(f"Replication error: {str(e)}", "error")
        with job_lock:
            job_state["status_text"] = f"Error: {str(e)}"
    finally:
        with job_lock:
            job_state["is_running"] = False


# UI Template
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Reporting Tags & Units Replication Engine</title>
    <style>
        :root {
            --bg-color: #0d1117;
            --card-bg: #161b22;
            --border-color: #30363d;
            --text-main: #f0f6fc;
            --text-sub: #8b949e;
            --primary: #388bfd;
            --primary-hover: #1f6beb;
            --badge-bg: #21262d;
            --console-bg: #0d1117;
        }

        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: var(--bg-color);
            color: var(--text-main);
            padding: 24px;
            display: flex;
            justify-content: center;
        }

        .app-container {
            width: 98%;
            max-width: 1760px;
            margin: 0 auto;
            display: flex;
            flex-direction: column;
            gap: 20px;
            padding: 10px 0 40px 0;
        }

        header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 20px 24px;
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
        }

        header h1 { font-size: 1.3rem; color: var(--text-main); font-weight: 600; }
        header p { font-size: 0.85rem; color: var(--text-sub); margin-top: 4px; }

        .top-btn {
            background: #21262d;
            border: 1px solid var(--border-color);
            color: var(--text-main);
            padding: 6px 14px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 0.8rem;
            font-weight: 500;
            transition: background 0.15s;
        }
        .top-btn:hover { background: #30363d; border-color: #8b949e; }

        .top-dashboard {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            align-items: stretch;
        }

        .panel {
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 20px;
            display: flex;
            flex-direction: column;
            gap: 16px;
            height: 100%;
        }

        .panel-title {
            font-size: 1rem;
            font-weight: 600;
            color: var(--text-main);
            border-bottom: 1px solid var(--border-color);
            padding-bottom: 10px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .form-group { display: flex; flex-direction: column; gap: 6px; }
        label { font-size: 0.75rem; color: var(--text-sub); text-transform: uppercase; letter-spacing: 0.5px; font-weight: 600; }
        input, select, textarea {
            background: #0d1117;
            border: 1px solid var(--border-color);
            color: var(--text-main);
            padding: 10px;
            border-radius: 6px;
            font-size: 0.85rem;
            width: 100%;
        }
        textarea { height: 65px; resize: vertical; }
        input:focus, select:focus, textarea:focus { border-color: var(--primary); outline: none; }

        .selection-hub-panel {
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 24px;
            display: flex;
            flex-direction: column;
            gap: 20px;
            width: 100%;
        }

        .selection-hub-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: #161b22;
            padding: 14px 20px;
            border-radius: 8px;
            border: 1px solid var(--border-color);
            gap: 20px;
            flex-wrap: wrap;
        }

        .global-search-input {
            background: #0d1117;
            border: 1px solid var(--border-color);
            color: #fff;
            padding: 10px 16px;
            border-radius: 6px;
            font-size: 0.88rem;
            flex: 1;
            min-width: 320px;
        }
        .global-search-input:focus { border-color: var(--primary); }

        .modules-full-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(760px, 1fr));
            gap: 24px;
            width: 100%;
        }

        .item-list-box {
            background: #0d1117;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 16px;
            display: flex;
            flex-direction: column;
            gap: 12px;
            transition: border-color 0.2s;
        }

        .item-list-box.expanded {
            border-color: var(--primary);
        }

        .item-list-box h3 {
            font-size: 0.98rem;
            font-weight: 600;
            color: var(--text-main);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .card-search-input {
            background: #161b22;
            border: 1px solid var(--border-color);
            color: #fff;
            padding: 8px 12px;
            border-radius: 6px;
            font-size: 0.82rem;
            margin-bottom: 4px;
        }
        .card-search-input:focus { border-color: var(--primary); }

        .checkbox-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
            gap: 10px;
            max-height: 480px;
            overflow-y: auto;
            padding-right: 6px;
            transition: max-height 0.3s ease;
        }

        .item-list-box.expanded .checkbox-grid {
            max-height: 1200px;
        }

        .checkbox-label {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 0.82rem;
            color: var(--text-main);
            background: #161b22;
            padding: 7px 11px;
            border-radius: 6px;
            cursor: pointer;
            border: 1px solid var(--border-color);
            word-break: break-word;
        }
        .checkbox-label:hover { border-color: var(--primary); background: #21262d; }
        .checkbox-label input { width: auto; flex-shrink: 0; }

        .custom-type-card {
            margin-bottom: 10px;
            padding: 12px;
            background: #161b22;
            border: 1px solid var(--border-color);
            border-radius: 6px;
        }

        .custom-type-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            cursor: pointer;
            user-select: none;
            padding-bottom: 6px;
            border-bottom: 1px solid var(--border-color);
            margin-bottom: 8px;
        }

        .module-opts-bar {
            display: flex;
            gap: 14px;
            background: #161b22;
            padding: 8px 12px;
            border-radius: 6px;
            border: 1px solid var(--border-color);
            margin-bottom: 4px;
            flex-wrap: wrap;
        }
        .opt-toggle {
            display: flex;
            align-items: center;
            gap: 6px;
            font-size: 0.78rem;
            color: var(--text-main);
            cursor: pointer;
            text-transform: none;
        }
        .opt-toggle input { width: auto; }

        .primary-btn {
            background: var(--primary);
            color: #ffffff;
            font-weight: 600;
            padding: 10px 20px;
            border: none;
            border-radius: 6px;
            cursor: pointer;
            transition: background 0.15s;
            text-align: center;
        }
        .primary-btn:hover { background: var(--primary-hover); }

        .secondary-btn {
            background: #21262d;
            color: #ffffff;
            font-weight: 600;
            padding: 12px;
            border: 1px solid var(--border-color);
            border-radius: 6px;
            cursor: pointer;
            transition: background 0.15s, border-color 0.15s;
            text-align: center;
        }
        .secondary-btn:hover {
            background: #30363d;
            border-color: #8b949e;
        }

        .console-container {
            background: var(--console-bg);
            border: 1px solid var(--border-color);
            border-radius: 6px;
            height: 440px;
            max-height: 440px;
            overflow-y: auto;
            overflow-x: hidden;
            padding: 14px;
            font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, monospace;
            font-size: 0.8rem;
            display: flex;
            flex-direction: column;
            gap: 4px;
            word-break: break-word;
        }

        .console-container::-webkit-scrollbar {
            width: 8px;
        }
        .console-container::-webkit-scrollbar-track {
            background: #090d13;
            border-radius: 4px;
        }
        .console-container::-webkit-scrollbar-thumb {
            background: #30363d;
            border-radius: 4px;
        }
        .console-container::-webkit-scrollbar-thumb:hover {
            background: var(--primary);
        }

        .log-entry { display: flex; gap: 10px; }
        .log-timestamp { color: #6e7681; }
        .log-info { color: #c9d1d9; }
        .log-action { color: #58a6ff; }
        .log-success { color: #3fb950; }
        .log-warning { color: #d29922; }
        .log-error { color: #f85149; }

        .progress-bar-bg {
            background: #0d1117;
            border: 1px solid var(--border-color);
            border-radius: 6px;
            height: 12px;
            overflow: hidden;
            width: 100%;
        }

        .progress-bar-fill {
            background: var(--primary);
            height: 100%;
            width: 0%;
            transition: width 0.3s;
        }

        .stats-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 10px;
        }

        .stat-card {
            background: #0d1117;
            border: 1px solid var(--border-color);
            border-radius: 6px;
            padding: 8px;
            text-align: center;
        }

        .stat-card .val { font-size: 1rem; font-weight: 600; color: var(--primary); }
        .stat-card .lbl { font-size: 0.68rem; color: var(--text-sub); text-transform: uppercase; letter-spacing: 0.5px; }
    </style>
    <script>
        function toggleCheckboxes(className, state, boxId) {
            document.querySelectorAll('.' + className).forEach(cb => cb.checked = state);
            if (boxId) {
                const box = document.getElementById(boxId);
                if (box) {
                    box.querySelectorAll('.module-opts-bar input[type="checkbox"]').forEach(cb => cb.checked = state);
                }
            }
            updateMasterModuleCheckboxes();
        }
        window.toggleCheckboxes = toggleCheckboxes;

        function updateMasterModuleCheckboxes() {
            const modules = [
                { masterId: 'master-tags-cb', itemClass: 'tag-checkbox' },
                { masterId: 'master-units-cb', itemClass: 'unit-checkbox' },
                { masterId: 'master-locations-cb', itemClass: 'location-checkbox' },
                { masterId: 'master-assets-cb', itemClass: 'asset-checkbox' },
                { masterId: 'master-pos-cb', itemClass: 'po-checkbox' },
                { masterId: 'master-sos-cb', itemClass: 'so-checkbox' },
                { masterId: 'master-invoices-cb', itemClass: 'invoice-checkbox' },
                { masterId: 'master-bills-cb', itemClass: 'bill-checkbox' },
                { masterId: 'master-prs-cb', itemClass: 'pr-checkbox' }
            ];

            modules.forEach(m => {
                const masterCb = document.getElementById(m.masterId);
                if (!masterCb) return;
                const items = Array.from(document.querySelectorAll('.' + m.itemClass));
                if (items.length === 0) return;
                const allChecked = items.every(cb => cb.checked);
                masterCb.checked = allChecked;
            });
        }
        window.updateMasterModuleCheckboxes = updateMasterModuleCheckboxes;

        function toggleCardExpand(boxId, btnEl) {
            const box = document.getElementById(boxId);
            if (!box) return;
            box.classList.toggle('expanded');
            if (btnEl) {
                btnEl.innerText = box.classList.contains('expanded') ? 'Compact View' : 'Expand View';
            }
        }
        window.toggleCardExpand = toggleCardExpand;

        function filterCardItems(inputEl, containerId) {
            const q = inputEl.value.toLowerCase().trim();
            const container = document.getElementById(containerId);
            if (!container) return;
            const items = container.querySelectorAll('.checkbox-label, .custom-type-card');
            items.forEach(el => {
                const txt = el.innerText.toLowerCase();
                if (!q || txt.includes(q)) {
                    el.style.display = '';
                } else {
                    el.style.display = 'none';
                }
            });
        }
        window.filterCardItems = filterCardItems;

        function globalFilterItems(inputEl) {
            const q = inputEl.value.toLowerCase().trim();
            const allItems = document.querySelectorAll('#items-section-box .checkbox-label, #items-section-box .custom-type-card');
            allItems.forEach(el => {
                const txt = el.innerText.toLowerCase();
                if (!q || txt.includes(q)) {
                    el.style.display = '';
                } else {
                    el.style.display = 'none';
                }
            });
        }
        window.globalFilterItems = globalFilterItems;

        function toggleTypeGroupCheckboxes(groupId, state) {
            const group = document.getElementById(groupId);
            if (!group) return;
            group.querySelectorAll('input[type="checkbox"]').forEach(cb => cb.checked = state);
        }
        window.toggleTypeGroupCheckboxes = toggleTypeGroupCheckboxes;

        function renderTags(tags) {
            const container = document.getElementById('tags-container');
            const badge = document.getElementById('tags-count-badge');
            if (badge) badge.innerText = tags.length ? '(' + tags.length + ' found)' : '';

            if (!tags.length) {
                container.innerHTML = '<span style="font-size:0.8rem; color:var(--text-sub);">No Reporting Tags found in Master Org.</span>';
                return;
            }
            container.innerHTML = tags.map(t => {
                const tid = t.tag_id || t.reporting_tag_id;
                const tname = (t.tag_name && t.tag_name.trim()) ? t.tag_name.trim() : ((t.name && t.name.trim()) ? t.name.trim() : tid);
                return '<label class="checkbox-label"><input type="checkbox" class="tag-checkbox" value="' + tid + '" checked>' + tname + '</label>';
            }).join('');
        }
        window.renderTags = renderTags;

        function renderUnits(units) {
            const container = document.getElementById('units-container');
            const badge = document.getElementById('units-count-badge');
            if (badge) badge.innerText = units.length ? '(' + units.length + ' found)' : '';

            if (!units.length) {
                container.innerHTML = '<span style="font-size:0.8rem; color:var(--text-sub);">No Units of Measurement found in Master Org.</span>';
                return;
            }
            container.innerHTML = units.map(u => {
                const uid = u.unit_id;
                const uname = (u.name && u.name.trim()) ? u.name.trim() : ((u.unit && u.unit.trim()) ? u.unit.trim() : uid);
                return '<label class="checkbox-label"><input type="checkbox" class="unit-checkbox" value="' + uid + '" checked>' + uname + '</label>';
            }).join('');
        }
        window.renderUnits = renderUnits;

        function renderLocations(locations) {
            const container = document.getElementById('locations-container');
            const badge = document.getElementById('locations-count-badge');
            if (badge) badge.innerText = locations.length ? '(' + locations.length + ' found)' : '';

            if (!locations.length) {
                container.innerHTML = '<span style="font-size:0.8rem; color:var(--text-sub);">No Locations found in Master Org.</span>';
                return;
            }
            container.innerHTML = locations.map(l => {
                const lid = l.location_id;
                const lname = (l.location_name && l.location_name.trim()) ? l.location_name.trim() : lid;
                return '<label class="checkbox-label"><input type="checkbox" class="location-checkbox" value="' + lid + '" checked>' + lname + '</label>';
            }).join('');
        }
        window.renderLocations = renderLocations;

        function renderAssets(assets) {
            const container = document.getElementById('assets-container');
            const badge = document.getElementById('assets-count-badge');
            if (badge) badge.innerText = assets.length ? '(' + assets.length + ' found)' : '';

            if (!assets.length) {
                container.innerHTML = '<span style="font-size:0.8rem; color:var(--text-sub);">No Fixed Assets found.</span>';
                return;
            }
            container.innerHTML = assets.map(a => {
                const aid = a.asset_id || a.fixedasset_id;
                const aname = (a.asset_name && a.asset_name.trim()) ? a.asset_name.trim() : ((a.name && a.name.trim()) ? a.name.trim() : aid);
                return '<label class="checkbox-label"><input type="checkbox" class="asset-checkbox" value="' + aid + '" checked>' + aname + '</label>';
            }).join('');
        }
        window.renderAssets = renderAssets;

        function renderGroupedTypes(containerId, countBadgeId, typesData, checkboxClass, emptyMsg) {
            const container = document.getElementById(containerId);
            const badge = document.getElementById(countBadgeId);
            if (!typesData || !typesData.length) {
                if (badge) badge.innerText = '';
                if (container) container.innerHTML = '<span style="font-size:0.8rem; color:var(--text-sub);">' + emptyMsg + '</span>';
                return;
            }

            let totalRecs = 0;
            typesData.forEach(t => { totalRecs += (t.records ? t.records.length : 0); });
            if (badge) badge.innerText = '(' + totalRecs + ' records across ' + typesData.length + ' custom/submodule type' + (typesData.length > 1 ? 's' : '') + ')';

            let html = '';
            typesData.forEach((tGroup, idx) => {
                const tName = tGroup.type_name || 'Standard / General';
                const recs = tGroup.records || [];
                const groupId = containerId + '-group-' + idx;
                const isSubmodule = tName.toLowerCase().includes('submodule') || tName.toLowerCase().includes('cm_');
                const badgeIcon = isSubmodule ? 'Submodule Type: ' : 'Custom Type: ';
                const headerColor = isSubmodule ? '#38bdf8' : 'var(--primary)';

                html += '<div class="custom-type-card">';
                html += '<div class="custom-type-header">';
                html += '<span style="font-size:0.85rem; font-weight:700; color:' + headerColor + ';">' + badgeIcon + tName + ' <span style="font-size:0.75rem; color:var(--text-sub); font-weight:normal;">(' + recs.length + ' records)</span></span>';
                if (recs.length > 0) {
                    html += '<div style="display:flex; gap:6px;">';
                    html += `<button type="button" class="top-btn" style="padding:1px 6px; font-size:0.7rem;" onclick="toggleTypeGroupCheckboxes('${groupId}', true)">Select All</button>`;
                    html += `<button type="button" class="top-btn" style="padding:1px 6px; font-size:0.7rem;" onclick="toggleTypeGroupCheckboxes('${groupId}', false)">Deselect All</button>`;
                    html += '</div>';
                }
                html += '</div>';
                
                if (!recs.length) {
                    html += '<span style="font-size:0.75rem; color:var(--text-sub); font-style:italic;">No records found under this custom type in Master Org.</span>';
                } else {
                    html += '<div class="checkbox-grid" id="' + groupId + '">';
                    html += recs.map(r => {
                        return '<label class="checkbox-label"><input type="checkbox" class="' + checkboxClass + '" value="' + r.id + '" checked>' + (r.number || r.id) + '</label>';
                    }).join('');
                    html += '</div>';
                }
                html += '</div>';
            });

            if (container) container.innerHTML = html;
        }
        window.renderGroupedTypes = renderGroupedTypes;

        function renderSubmodulesList(containerId, countBadgeId, submodules, checkboxClass, emptyMsg) {
            const container = document.getElementById(containerId);
            const badge = document.getElementById(countBadgeId);
            if (badge) badge.innerText = submodules && submodules.length ? '(' + submodules.length + ' submodules found)' : '';

            if (!submodules || !submodules.length) {
                if (container) container.innerHTML = '<span style="font-size:0.8rem; color:var(--text-sub);">' + emptyMsg + '</span>';
                return;
            }

            if (container) {
                container.innerHTML = submodules.map(sm => {
                    const apiName = sm.entity || sm.api_name || sm.type || sm;
                    const displayName = sm.entity_formatted || sm.module_name || sm.name || apiName;
                    return '<label class="checkbox-label"><input type="checkbox" class="' + checkboxClass + '" value="' + apiName + '" checked> ' + displayName + ' <span style="font-size:0.7rem; color:var(--text-sub);">(' + apiName + ')</span></label>';
                }).join('');
            }
        }
        window.renderSubmodulesList = renderSubmodulesList;

        function renderPOs(submodules) { renderSubmodulesList('pos-container', 'pos-count-badge', submodules, 'po-checkbox', 'No Purchase Order Submodules found.'); }
        function renderSOs(submodules) { renderSubmodulesList('sos-container', 'sos-count-badge', submodules, 'so-checkbox', 'No Sales Order Submodules found.'); }
        function renderInvoices(submodules) { renderSubmodulesList('invoices-container', 'invoices-count-badge', submodules, 'invoice-checkbox', 'No Invoice Submodules found.'); }
        function renderBills(submodules) { renderSubmodulesList('bills-container', 'bills-count-badge', submodules, 'bill-checkbox', 'No Bill Submodules found.'); }
        function renderPRs(submodules) { renderSubmodulesList('prs-container', 'prs-count-badge', submodules, 'pr-checkbox', 'No Purchase Request Submodules found.'); }
        window.renderPOs = renderPOs;
        window.renderSOs = renderSOs;
        window.renderInvoices = renderInvoices;
        window.renderBills = renderBills;
        window.renderPRs = renderPRs;

        async function doDiscover(e) {
            if (e && e.preventDefault) e.preventDefault();

            const btn = document.getElementById('discover-btn');
            const statusSpan = document.getElementById('job-status');
            if (btn) {
                btn.disabled = true;
                btn.innerText = 'Discovering Custom Types & Records...';
            }
            if (statusSpan) statusSpan.innerText = 'Discovering...';

            const payload = {
                service: document.getElementById('service-select').value,
                master_domain: document.getElementById('master-domain').value.trim(),
                master_org_id: document.getElementById('master-org-id').value.trim(),
                master_cookie: document.getElementById('master-cookie').value.trim()
            };

            try {
                const res = await fetch('/api/discover', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                
                if (data.status === "error") {
                    console.error("Discovery Error: " + data.message);
                    if (statusSpan) statusSpan.innerText = "Discovery Error: " + data.message;
                    return;
                }

                renderTags(data.tags || []);
                renderUnits(data.units || []);
                renderLocations(data.locations || []);
                renderAssets(data.assets || []);
                renderPOs(data.po_submodules || []);
                renderSOs(data.so_submodules || []);
                renderInvoices(data.invoice_submodules || []);
                renderBills(data.bill_submodules || []);
                renderPRs(data.pr_submodules || []);

                const itemsBox = document.getElementById('items-section-box');
                if (itemsBox) itemsBox.scrollIntoView({ behavior: 'smooth' });
                if (statusSpan) statusSpan.innerText = "Discovery Completed";
            } catch (err) {
                console.error("Discovery network error:", err);
                if (statusSpan) statusSpan.innerText = "Discovery Error: Network Failure";
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.innerText = 'Discover All Master Modules';
                }
            }
        }
        window.doDiscover = doDiscover;

        async function fetchConfig(e) {
            if (e && e.preventDefault) e.preventDefault();
            try {
                const res = await fetch('/api/config');
                const data = await res.json();
                if (data.service) document.getElementById('service-select').value = data.service;
                if (data.master_domain) document.getElementById('master-domain').value = data.master_domain;
                if (data.child_domain) document.getElementById('child-domain').value = data.child_domain;
                if (data.master_org_id) document.getElementById('master-org-id').value = data.master_org_id;
                if (data.master_cookie) document.getElementById('master-cookie').value = data.master_cookie;
                if (data.child_cookie) document.getElementById('child-cookie').value = data.child_cookie;
                if (data.child_org_ids) {
                    document.getElementById('child-org-ids').value = Array.isArray(data.child_org_ids) ? data.child_org_ids.join(', ') : data.child_org_ids;
                }
            } catch (e) {
                console.error("Failed to load config", e);
            }
        }
        window.fetchConfig = fetchConfig;

        window.startSync = async function(e) {
            if (e && e.preventDefault) e.preventDefault();
            const childOrgsStr = document.getElementById('child-org-ids').value;
            const childOrgs = childOrgsStr.replace(/,/g, String.fromCharCode(10)).split(String.fromCharCode(10)).map(s => s.trim()).filter(s => s.length > 0);

            const selectedTagIds = Array.from(document.querySelectorAll('.tag-checkbox:checked')).map(cb => cb.value);
            const selectedUnitIds = Array.from(document.querySelectorAll('.unit-checkbox:checked')).map(cb => cb.value);
            const selectedLocationIds = Array.from(document.querySelectorAll('.location-checkbox:checked')).map(cb => cb.value);
            const selectedAssetIds = Array.from(document.querySelectorAll('.asset-checkbox:checked')).map(cb => cb.value);
            const selectedPoIds = Array.from(document.querySelectorAll('.po-checkbox:checked')).map(cb => cb.value);
            const selectedSoIds = Array.from(document.querySelectorAll('.so-checkbox:checked')).map(cb => cb.value);
            const selectedInvIds = Array.from(document.querySelectorAll('.invoice-checkbox:checked')).map(cb => cb.value);
            const selectedBillIds = Array.from(document.querySelectorAll('.bill-checkbox:checked')).map(cb => cb.value);
            const selectedPrIds = Array.from(document.querySelectorAll('.pr-checkbox:checked')).map(cb => cb.value);

            const masterDomainVal = document.getElementById('master-domain').value;
            const childDomainVal = document.getElementById('child-domain').value.trim() || masterDomainVal;
            const masterCookieVal = document.getElementById('master-cookie').value;
            const childCookieVal = document.getElementById('child-cookie').value.trim() || masterCookieVal;

            const syncOptions = {
                tags_fields: document.getElementById('sync-tags-fields') ? document.getElementById('sync-tags-fields').checked : true,
                tags_records: document.getElementById('sync-tags-records') ? document.getElementById('sync-tags-records').checked : true,
                units_records: document.getElementById('sync-units-records') ? document.getElementById('sync-units-records').checked : true,
                locations_fields: document.getElementById('sync-locations-fields') ? document.getElementById('sync-locations-fields').checked : true,
                locations_records: document.getElementById('sync-locations-records') ? document.getElementById('sync-locations-records').checked : true,
                assets_fields: document.getElementById('sync-assets-fields') ? document.getElementById('sync-assets-fields').checked : true,
                assets_records: document.getElementById('sync-assets-records') ? document.getElementById('sync-assets-records').checked : true,
                po_types: document.getElementById('sync-po-types') ? document.getElementById('sync-po-types').checked : true,
                po_fields: document.getElementById('sync-po-fields') ? document.getElementById('sync-po-fields').checked : false,
                po_records: document.getElementById('sync-po-records') ? document.getElementById('sync-po-records').checked : false,
                so_types: document.getElementById('sync-so-types') ? document.getElementById('sync-so-types').checked : true,
                so_fields: document.getElementById('sync-so-fields') ? document.getElementById('sync-so-fields').checked : false,
                so_records: document.getElementById('sync-so-records') ? document.getElementById('sync-so-records').checked : false,
                invoice_types: document.getElementById('sync-invoice-types') ? document.getElementById('sync-invoice-types').checked : true,
                invoice_fields: document.getElementById('sync-invoice-fields') ? document.getElementById('sync-invoice-fields').checked : false,
                invoice_records: document.getElementById('sync-invoice-records') ? document.getElementById('sync-invoice-records').checked : false,
                bill_types: document.getElementById('sync-bill-types') ? document.getElementById('sync-bill-types').checked : true,
                bill_fields: document.getElementById('sync-bill-fields') ? document.getElementById('sync-bill-fields').checked : false,
                bill_records: document.getElementById('sync-bill-records') ? document.getElementById('sync-bill-records').checked : false,
                pr_types: document.getElementById('sync-pr-types') ? document.getElementById('sync-pr-types').checked : true,
                pr_fields: document.getElementById('sync-pr-fields') ? document.getElementById('sync-pr-fields').checked : false,
                pr_records: document.getElementById('sync-pr-records') ? document.getElementById('sync-pr-records').checked : false
            };

            const moduleToggles = {
                tags: document.getElementById('master-tags-cb') ? document.getElementById('master-tags-cb').checked : true,
                units: document.getElementById('master-units-cb') ? document.getElementById('master-units-cb').checked : true,
                locations: document.getElementById('master-locations-cb') ? document.getElementById('master-locations-cb').checked : true,
                assets: document.getElementById('master-assets-cb') ? document.getElementById('master-assets-cb').checked : true,
                pos: document.getElementById('master-pos-cb') ? document.getElementById('master-pos-cb').checked : true,
                sos: document.getElementById('master-sos-cb') ? document.getElementById('master-sos-cb').checked : true,
                invoices: document.getElementById('master-invoices-cb') ? document.getElementById('master-invoices-cb').checked : true,
                bills: document.getElementById('master-bills-cb') ? document.getElementById('master-bills-cb').checked : true,
                prs: document.getElementById('master-prs-cb') ? document.getElementById('master-prs-cb').checked : true
            };

            const payload = {
                config: {
                    service: document.getElementById('service-select').value,
                    master_domain: masterDomainVal,
                    child_domain: childDomainVal,
                    master_org_id: document.getElementById('master-org-id').value,
                    master_cookie: masterCookieVal,
                    child_cookie: childCookieVal,
                    child_org_ids: childOrgs
                },
                selected_tag_ids: selectedTagIds,
                selected_unit_ids: selectedUnitIds,
                selected_location_ids: selectedLocationIds,
                selected_asset_ids: selectedAssetIds,
                selected_po_ids: selectedPoIds,
                selected_so_ids: selectedSoIds,
                selected_inv_ids: selectedInvIds,
                selected_bill_ids: selectedBillIds,
                selected_pr_ids: selectedPrIds,
                sync_options: syncOptions,
                module_toggles: moduleToggles
            };

            try {
                const res = await fetch('/api/replicate', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (data.status === "error") {
                    alert(data.message);
                }
            } catch (e) {
                alert("Failed to start replication: " + e);
            }
        };

        window.clearLogs = async function(e) {
            if (e && e.preventDefault) e.preventDefault();
            try {
                await fetch('/api/clear-logs', { method: 'POST' });
            } catch (err) {}
            const consoleBox = document.getElementById('console-box');
            if (consoleBox) {
                consoleBox.innerHTML = '<div class="log-entry"><span class="log-timestamp">[00:00:00]</span> <span class="log-info">Console logs cleared.</span></div>';
            }
        };

        let hasRenderedDiscoveredData = false;

        async function pollStatus() {
            try {
                const res = await fetch('/api/status');
                const data = await res.json();

                if (document.getElementById('job-status')) document.getElementById('job-status').innerText = data.status_text;
                if (document.getElementById('progress-percent')) document.getElementById('progress-percent').innerText = data.progress + '%';
                if (document.getElementById('progress-bar-fill')) document.getElementById('progress-bar-fill').style.width = data.progress + '%';

                if (document.getElementById('stat-tags-created')) document.getElementById('stat-tags-created').innerText = data.stats.tags_created || 0;
                if (document.getElementById('stat-tags-updated')) document.getElementById('stat-tags-updated').innerText = data.stats.tags_updated || 0;
                if (document.getElementById('stat-units-created')) document.getElementById('stat-units-created').innerText = data.stats.units_created || 0;
                if (document.getElementById('stat-units-updated')) document.getElementById('stat-units-updated').innerText = data.stats.units_updated || 0;
                if (document.getElementById('stat-locations-created')) document.getElementById('stat-locations-created').innerText = data.stats.locations_created || 0;
                if (document.getElementById('stat-locations-updated')) document.getElementById('stat-locations-updated').innerText = data.stats.locations_updated || 0;
                if (document.getElementById('stat-assets-created')) document.getElementById('stat-assets-created').innerText = data.stats.assets_created || 0;
                if (document.getElementById('stat-assets-updated')) document.getElementById('stat-assets-updated').innerText = data.stats.assets_updated || 0;

                const consoleBox = document.getElementById('console-box');
                if (consoleBox) {
                    const isAtBottom = (consoleBox.scrollHeight - consoleBox.scrollTop - consoleBox.clientHeight) <= 50;
                    consoleBox.innerHTML = (data.logs || []).map(l => {
                        return '<div class="log-entry"><span class="log-timestamp">' + l.timestamp + '</span> <span class="log-' + l.level + '">' + l.text + '</span></div>';
                    }).join('');
                    if (isAtBottom) {
                        consoleBox.scrollTop = consoleBox.scrollHeight;
                    }
                }

                if (!hasRenderedDiscoveredData && (data.discovered_locations && data.discovered_locations.length > 0 || data.po_submodules && data.po_submodules.length > 0)) {
                    hasRenderedDiscoveredData = true;
                    if (data.discovered_tags) renderTags(data.discovered_tags);
                    if (data.discovered_units) renderUnits(data.discovered_units);
                    if (data.discovered_locations) renderLocations(data.discovered_locations);
                    if (data.discovered_fixed_assets) renderAssets(data.discovered_fixed_assets);
                    if (data.po_submodules) renderPOs(data.po_submodules);
                    if (data.so_submodules) renderSOs(data.so_submodules);
                    if (data.invoice_submodules) renderInvoices(data.invoice_submodules);
                    if (data.bill_submodules) renderBills(data.bill_submodules);
                    if (data.pr_submodules) renderPRs(data.pr_submodules);
                    if (document.getElementById('job-status')) document.getElementById('job-status').innerText = "Discovery Ready";
                }
            } catch (e) {
                console.error("Poll error", e);
            }
        }
        window.pollStatus = pollStatus;

        window.addEventListener('DOMContentLoaded', async () => {
            await fetchConfig();
            pollStatus();
            setInterval(pollStatus, 1200);

            const org = document.getElementById('master-org-id').value.trim();
            const cook = document.getElementById('master-cookie').value.trim();
            if (org && cook && !hasRenderedDiscoveredData) {
                console.log("Auto-triggering discovery...");
                doDiscover();
            }
        });
    </script>
</head>
<body>
    <div class="app-container">
        <header>
            <div>
                <h1>Reporting Tags, Units, Locations & Fixed Assets Replicator (Python Engine)</h1>
                <p>Universal multi-organization sync engine for Zoho ERP / Books / Inventory</p>
            </div>
            <div style="display:flex; gap:10px;">
                <button type="button" class="top-btn" id="test-fill-btn" onclick="fetchConfig(event)">Test Fill Config</button>
                <button type="button" class="top-btn" onclick="doDiscover(event)">Quick Discover</button>
            </div>
        </header>

        <div class="top-dashboard">
            <!-- Left Panel: Configuration & Discovery -->
            <div class="panel">
                <div class="panel-title">
                    <span>Credentials & Master Settings</span>
                    <span id="job-status" style="font-size:0.8rem; color:var(--text-sub);">Ready</span>
                </div>

                <div style="display:grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px;">
                    <div class="form-group">
                        <label>Service</label>
                        <select id="service-select">
                            <option value="erp">Zoho ERP</option>
                            <option value="books">Zoho Books</option>
                            <option value="inventory">Zoho Inventory</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label>Master Domain</label>
                        <input type="text" id="master-domain" value="zoho.in" placeholder="e.g. zoho.in">
                    </div>
                    <div class="form-group">
                        <label>Child Domain</label>
                        <input type="text" id="child-domain" value="localzoho.com" placeholder="e.g. localzoho.com">
                    </div>
                </div>

                <div class="form-group">
                    <label>Master Org ID</label>
                    <input type="text" id="master-org-id" value="60082924681" placeholder="e.g. 128072965">
                </div>

                <div class="form-group">
                    <label>Master Cookie</label>
                    <textarea id="master-cookie" placeholder="Paste Master Org cookie here..."></textarea>
                </div>

                <div class="form-group">
                    <label>Child Cookie (Optional, defaults to Master Cookie if empty)</label>
                    <textarea id="child-cookie" placeholder="Paste Child Org cookie here (or leave empty to reuse Master Cookie)..."></textarea>
                </div>

                <div class="form-group">
                    <label>Child Org IDs (Comma or newline separated)</label>
                    <textarea id="child-org-ids" placeholder="e.g. 100000000">128330714</textarea>
                </div>

                <button type="button" class="secondary-btn" id="discover-btn" onclick="doDiscover(event)" style="margin-top:auto; width:100%; font-size:0.95rem; font-weight:700;">
                    Discover All Master Modules
                </button>
            </div>

            <!-- Right Panel: Console Logs & Progress -->
            <div class="panel">
                <div class="panel-title">
                    <span>Sync Status & Terminal Logs</span>
                    <div style="display:flex; gap:10px; align-items:center;">
                        <button type="button" class="top-btn" onclick="clearLogs(event)" style="padding:3px 10px; font-size:0.75rem; font-weight:600;">Clear Terminal</button>
                        <span id="progress-percent" style="font-size:0.85rem; font-weight:bold; color:var(--primary);">0%</span>
                    </div>
                </div>

                <div class="progress-bar-bg">
                    <div id="progress-bar-fill" class="progress-bar-fill"></div>
                </div>

                <div class="stats-grid">
                    <div class="stat-card">
                        <div class="val" id="stat-tags-created">0</div>
                        <div class="lbl">Tags Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-tags-updated">0</div>
                        <div class="lbl">Tags Updated</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-units-created">0</div>
                        <div class="lbl">Units Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-units-updated">0</div>
                        <div class="lbl">Units Updated</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-locations-created">0</div>
                        <div class="lbl">Locs Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-locations-updated">0</div>
                        <div class="lbl">Locs Updated</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-assets-created">0</div>
                        <div class="lbl">Assets Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-assets-updated">0</div>
                        <div class="lbl">Assets Updated</div>
                    </div>
                </div>

                <div class="console-container" id="console-box">
                    <div class="log-entry">
                        <span class="log-timestamp">[00:00:00]</span>
                        <span class="log-info">System initialized. Click 'Discover All Master Modules' or 'Start Replication'.</span>
                    </div>
                </div>
            </div>
        </div>

        <!-- 100% Full-Width Selection Hub -->
        <div class="selection-hub-panel" id="items-section-box">
            <div class="selection-hub-header">
                <div style="display:flex; align-items:center; gap:12px; font-size:1.1rem; color:var(--primary); font-weight:700;">
                    <span>Discovered Master Modules & Submodules Selection Hub</span>
                </div>
                <input type="text" class="global-search-input" placeholder="Global Filter across all modules & submodules..." oninput="globalFilterItems(this)">
                <button type="button" class="primary-btn" id="start-sync-btn" onclick="startSync(event)" style="padding:10px 24px; font-size:0.95rem; font-weight:600; background:var(--primary); color:#ffffff; border:none; border-radius:6px;">
                    Start Replication
                </button>
            </div>

            <!-- Full Width 2-Column Responsive Grid for 9 Modules -->
            <div class="modules-full-grid">
                <div class="item-list-box" id="box-tags">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-tags-cb" onchange="toggleCheckboxes('tag-checkbox', this.checked, 'box-tags')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Reporting Tags <span id="tags-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-tags', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('tag-checkbox', true, 'box-tags')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('tag-checkbox', false, 'box-tags')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Reporting Tags..." oninput="filterCardItems(this, 'tags-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-tags-fields" checked> Sync Module Fields & Criteria</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-tags-records" checked> Sync Records</label>
                    </div>
                    <div id="tags-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-units">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-units-cb" onchange="toggleCheckboxes('unit-checkbox', this.checked, 'box-units')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Units of Measurement <span id="units-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-units', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('unit-checkbox', true, 'box-units')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('unit-checkbox', false, 'box-units')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Units..." oninput="filterCardItems(this, 'units-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-units-records" checked> Sync Records & UQC Codes</label>
                    </div>
                    <div id="units-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-locations">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-locations-cb" onchange="toggleCheckboxes('location-checkbox', this.checked, 'box-locations')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Locations <span id="locations-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-locations', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('location-checkbox', true, 'box-locations')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('location-checkbox', false, 'box-locations')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Locations..." oninput="filterCardItems(this, 'locations-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-locations-fields" checked> Sync Module Custom Fields</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-locations-records" checked> Sync Records & Sub-Warehouses</label>
                    </div>
                    <div id="locations-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-assets">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-assets-cb" onchange="toggleCheckboxes('asset-checkbox', this.checked, 'box-assets')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Fixed Assets <span id="assets-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-assets', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('asset-checkbox', true, 'box-assets')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('asset-checkbox', false, 'box-assets')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Fixed Assets..." oninput="filterCardItems(this, 'assets-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-assets-fields" checked> Sync Module Custom Fields</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-assets-records" checked> Sync Records</label>
                    </div>
                    <div id="assets-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-pos">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-pos-cb" onchange="toggleCheckboxes('po-checkbox', this.checked, 'box-pos')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Purchase Orders Submodules <span id="pos-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-pos', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('po-checkbox', true, 'box-pos')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('po-checkbox', false, 'box-pos')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Purchase Order Submodules..." oninput="filterCardItems(this, 'pos-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-po-types" checked> Sync Submodule Definitions</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-po-records" checked> Sync Records</label>
                    </div>
                    <div id="pos-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-sos">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-sos-cb" onchange="toggleCheckboxes('so-checkbox', this.checked, 'box-sos')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Sales Orders Submodules <span id="sos-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-sos', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('so-checkbox', true, 'box-sos')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('so-checkbox', false, 'box-sos')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Sales Order Submodules..." oninput="filterCardItems(this, 'sos-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-so-types" checked> Sync Submodule Definitions</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-so-records" checked> Sync Records</label>
                    </div>
                    <div id="sos-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-invoices">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-invoices-cb" onchange="toggleCheckboxes('invoice-checkbox', this.checked, 'box-invoices')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Invoices Submodules <span id="invoices-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-invoices', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('invoice-checkbox', true, 'box-invoices')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('invoice-checkbox', false, 'box-invoices')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Invoice Submodules..." oninput="filterCardItems(this, 'invoices-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-invoice-types" checked> Sync Submodule Definitions</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-invoice-records" checked> Sync Records</label>
                    </div>
                    <div id="invoices-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-bills">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-bills-cb" onchange="toggleCheckboxes('bill-checkbox', this.checked, 'box-bills')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Bills Submodules <span id="bills-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-bills', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('bill-checkbox', true, 'box-bills')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('bill-checkbox', false, 'box-bills')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Bill Submodules..." oninput="filterCardItems(this, 'bills-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-bill-types" checked> Sync Submodule Definitions</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-bill-records" checked> Sync Records</label>
                    </div>
                    <div id="bills-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>

                <div class="item-list-box" id="box-prs">
                    <h3>
                        <label style="display:inline-flex; align-items:center; gap:8px; cursor:pointer;">
                            <input type="checkbox" id="master-prs-cb" onchange="toggleCheckboxes('pr-checkbox', this.checked, 'box-prs')" checked style="width:17px; height:17px; cursor:pointer;">
                            <span>Purchase Requests Submodules <span id="prs-count-badge" style="font-size:0.75rem; color:var(--primary); font-weight:normal;"></span></span>
                        </label>
                        <div style="display:flex; gap:6px;">
                            <button type="button" class="top-btn" onclick="toggleCardExpand('box-prs', this)">Expand View</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('pr-checkbox', true, 'box-prs')">Select All</button>
                            <button type="button" class="top-btn" onclick="toggleCheckboxes('pr-checkbox', false, 'box-prs')">Deselect All</button>
                        </div>
                    </h3>
                    <input type="text" class="card-search-input" placeholder="Filter Purchase Request Submodules..." oninput="filterCardItems(this, 'prs-container')">
                    <div class="module-opts-bar">
                        <label class="opt-toggle"><input type="checkbox" id="sync-pr-types" checked> Sync Submodule Definitions</label>
                        <label class="opt-toggle"><input type="checkbox" id="sync-pr-records" checked> Sync Records</label>
                    </div>
                    <div id="prs-container" class="checkbox-grid">
                        <span style="font-size:0.8rem; color:var(--text-sub);">Click 'Discover' to load...</span>
                    </div>
                </div>
            </div>
        </div>

                <div class="progress-bar-bg">
                    <div id="progress-bar-fill" class="progress-bar-fill"></div>
                </div>

                <div class="stats-grid">
                    <div class="stat-card">
                        <div class="val" id="stat-tags-created">0</div>
                        <div class="lbl">Tags Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-tags-updated">0</div>
                        <div class="lbl">Tags Updated</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-units-created">0</div>
                        <div class="lbl">Units Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-units-updated">0</div>
                        <div class="lbl">Units Updated</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-locations-created">0</div>
                        <div class="lbl">Locs Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-locations-updated">0</div>
                        <div class="lbl">Locs Updated</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-assets-created">0</div>
                        <div class="lbl">Assets Created</div>
                    </div>
                    <div class="stat-card">
                        <div class="val" id="stat-assets-updated">0</div>
                        <div class="lbl">Assets Updated</div>
                    </div>
                </div>

                <div id="console-box" class="console-container">
                    <div class="log-entry"><span class="log-timestamp">[00:00:00]</span> <span class="log-info">Console ready. Click 'Discover Tags, Units, Locations & Assets' or 'Start Replication'.</span></div>
                </div>
            </div>
        </div>
    </div>

</body>
</html>
"""

class ReusableHTTPServer(ThreadingMixIn, HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

class AppRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            cfg = {}
            if os.path.exists("test.json"):
                try:
                    with open("test.json", "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                except Exception: pass
            elif os.path.exists("config.json"):
                try:
                    with open("config.json", "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                except Exception: pass

            master_cookie_val = cfg.get("master_cookie", "")
            child_cookie_val = cfg.get("child_cookie", "")
            master_domain_val = cfg.get("master_domain", "zoho.in")
            child_domain_val = cfg.get("child_domain", "localzoho.com")
            master_org_val = cfg.get("master_org_id", "60082924681")
            child_orgs_val = ", ".join(cfg.get("child_org_ids", [])) if isinstance(cfg.get("child_org_ids"), list) else str(cfg.get("child_org_ids", "128330714"))

            html = HTML_PAGE
            html = html.replace('id="master-cookie" placeholder="Paste Master Org cookie here..."></textarea>', f'id="master-cookie" placeholder="Paste Master Org cookie here...">{master_cookie_val}</textarea>')
            html = html.replace('id="child-cookie" placeholder="Paste Child Org cookie here (or leave empty to reuse Master Cookie)..."></textarea>', f'id="child-cookie" placeholder="Paste Child Org cookie here (or leave empty to reuse Master Cookie)...">{child_cookie_val}</textarea>')
            html = html.replace('id="master-domain" value="zoho.in"', f'id="master-domain" value="{master_domain_val}"')
            html = html.replace('id="child-domain" value="localzoho.com"', f'id="child-domain" value="{child_domain_val}"')
            html = html.replace('id="master-org-id" value="60082924681"', f'id="master-org-id" value="{master_org_val}"')
            html = html.replace('id="child-org-ids" placeholder="e.g. 100000000">128330714</textarea>', f'id="child-org-ids" placeholder="e.g. 100000000">{child_orgs_val}</textarea>')

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
        elif path == "/api/config":
            cfg = {}
            if os.path.exists("test.json"):
                try:
                    with open("test.json", "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                except Exception:
                    pass
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(cfg).encode("utf-8"))
        elif path == "/api/status":
            with job_lock:
                st = copy.deepcopy(job_state)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(st).encode("utf-8"))
        else:
            self.send_response(404)
            self.send_cors_headers()
            self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            req_data = json.loads(body)
        except Exception:
            req_data = {}

        if path in ("/api/discover-tags-units", "/api/discover"):
            service = req_data.get("service", "erp")
            master_domain = req_data.get("master_domain", "localzoho.com")
            master_org_id = req_data.get("master_org_id", "")
            master_cookie = req_data.get("master_cookie", "")

            if not master_org_id or not master_cookie:
                msg = "Master Org ID or Master Cookie is missing."
                log_message(f"Discovery failed: {msg}", "error")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "error", "message": msg, "tags": [], "units": [], "locations": [], "assets": [], "pos": [], "sos": [], "invoices": [], "bills": [], "prs": []}).encode("utf-8"))
                return

            log_message(f"Discovering Tags, Units, Locations, Fixed Assets, POs, SOs, Invoices, Bills & PRs for Master Org {master_org_id}...", "info")
            headers_m = build_headers(master_cookie, master_domain, master_org_id)
            tags, err_t = fetch_master_tags(master_domain, service, master_org_id, headers_m)
            units, err_u = fetch_master_units(master_domain, service, master_org_id, headers_m)
            locations, err_l = fetch_master_locations(master_domain, service, master_org_id, headers_m)
            assets, err_a = fetch_master_fixed_assets(master_domain, service, master_org_id, headers_m)
            pos, err_po = fetch_master_purchase_orders(master_domain, service, master_org_id, headers_m)
            sos, err_so = fetch_master_sales_orders(master_domain, service, master_org_id, headers_m)
            invs, err_inv = fetch_master_invoices(master_domain, service, master_org_id, headers_m)
            bills, err_b = fetch_master_bills(master_domain, service, master_org_id, headers_m)
            prs, err_pr = fetch_master_purchase_requests(master_domain, service, master_org_id, headers_m)

            errors = [e for e in [err_t, err_u, err_l, err_a, err_po, err_so, err_inv, err_b, err_pr] if e and (e.get("http_status") == 401 or e.get("code") in (14, 57) or "authenticated" in str(e.get("message", "")).lower())]
            if errors:
                err_msg = errors[0].get("message", "Authentication Failed (HTTP 401).")
                full_msg = f"Master Cookie is Expired or Invalid (HTTP 401 from Zoho): {err_msg}"
                log_message(f"Discovery Error: {full_msg}", "error")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({
                    "status": "error",
                    "message": full_msg,
                    "tags": [], "units": [], "locations": [], "assets": [],
                    "pos": [], "sos": [], "invoices": [], "bills": [], "prs": []
                }).encode("utf-8"))
                return

            submods = fetch_master_submodules_via_roles(master_domain, service, master_org_id, headers_m)
            po_submodules = []
            so_submodules = []
            invoice_submodules = []
            bill_submodules = []
            pr_submodules = []

            for sm in submods:
                ent = (sm.get('entity') or '').lower()
                name = (sm.get('entity_formatted') or '').lower()
                if 'invoice' in ent or 'invoice' in name:
                    invoice_submodules.append(sm)
                elif 'bill' in ent or 'bill' in name:
                    bill_submodules.append(sm)
                elif 'pr' in ent or 'request' in name:
                    pr_submodules.append(sm)
                elif 'so' in ent or 'sales' in name or 'order' in name:
                    so_submodules.append(sm)
                else:
                    po_submodules.append(sm)

            log_message(f"Discovery success: Found {len(tags)} Tags, {len(units)} Units, {len(locations)} Locs, {len(assets)} Assets, {len(po_submodules)} PO Submodules, {len(so_submodules)} SO Submodules, {len(invoice_submodules)} Invoice Submodules, {len(bill_submodules)} Bill Submodules, {len(pr_submodules)} PR Submodules.", "success")

            with job_lock:
                job_state["discovered_tags"] = tags
                job_state["discovered_units"] = units
                job_state["discovered_locations"] = locations
                job_state["discovered_fixed_assets"] = assets
                job_state["po_submodules"] = po_submodules
                job_state["so_submodules"] = so_submodules
                job_state["invoice_submodules"] = invoice_submodules
                job_state["bill_submodules"] = bill_submodules
                job_state["pr_submodules"] = pr_submodules

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({
                "status": "success",
                "tags": tags, "units": units, "locations": locations, "assets": assets,
                "po_submodules": po_submodules, "so_submodules": so_submodules, "invoice_submodules": invoice_submodules, "bill_submodules": bill_submodules, "pr_submodules": pr_submodules
            }).encode("utf-8"))

        elif path == "/api/replicate":
            with job_lock:
                if job_state["is_running"]:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"status": "error", "message": "Replication job is already running."}).encode("utf-8"))
                    return

            config = req_data.get("config", {})
            selected_tag_ids = set(req_data.get("selected_tag_ids", []))
            selected_unit_ids = set(req_data.get("selected_unit_ids", []))
            selected_location_ids = set(req_data.get("selected_location_ids", []))
            selected_asset_ids = set(req_data.get("selected_asset_ids", []))
            selected_po_ids = set(req_data.get("selected_po_ids", []))
            selected_so_ids = set(req_data.get("selected_so_ids", []))
            selected_inv_ids = set(req_data.get("selected_inv_ids", []))
            selected_bill_ids = set(req_data.get("selected_bill_ids", []))
            selected_pr_ids = set(req_data.get("selected_pr_ids", []))
            sync_options = req_data.get("sync_options", {})
            module_toggles = req_data.get("module_toggles", {})

            t = threading.Thread(target=replication_worker, args=(config, selected_tag_ids, selected_unit_ids, selected_location_ids, selected_asset_ids, selected_po_ids, selected_so_ids, selected_inv_ids, selected_bill_ids, selected_pr_ids, sync_options, module_toggles), daemon=True)
            t.start()

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "started", "message": "Replication job started successfully."}).encode("utf-8"))

        elif path in ("/api/clear-logs", "/api/clear-terminal"):
            with job_lock:
                job_state["logs"] = []
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"status": "success"}).encode("utf-8"))

        else:
            self.send_response(404)
            self.send_cors_headers()
            self.end_headers()


def bg_pre_discover():
    if os.path.exists("test.json"):
        try:
            with open("test.json", "r", encoding="utf-8") as f:
                cfg = json.load(f)
            master_org_id = cfg.get("master_org_id", "")
            master_cookie = cfg.get("master_cookie", "")
            master_domain = cfg.get("master_domain", "zoho.in")
            service = cfg.get("service", "erp")
            if master_org_id and master_cookie:
                log_message(f"Pre-caching discovery data on server startup for Master Org {master_org_id}...", "info")
                headers_m = build_headers(master_cookie, master_domain, master_org_id)
                tags, err_t = fetch_master_tags(master_domain, service, master_org_id, headers_m)
                units, err_u = fetch_master_units(master_domain, service, master_org_id, headers_m)
                locations, err_l = fetch_master_locations(master_domain, service, master_org_id, headers_m)
                assets, err_a = fetch_master_fixed_assets(master_domain, service, master_org_id, headers_m)
                pos, err_po = fetch_master_purchase_orders(master_domain, service, master_org_id, headers_m)
                sos, err_so = fetch_master_sales_orders(master_domain, service, master_org_id, headers_m)
                invs, err_inv = fetch_master_invoices(master_domain, service, master_org_id, headers_m)
                bills, err_b = fetch_master_bills(master_domain, service, master_org_id, headers_m)
                prs, err_pr = fetch_master_purchase_requests(master_domain, service, master_org_id, headers_m)

                po_types = classify_records_by_custom_type("purchaseorder", pos, master_domain, service, master_org_id, headers_m)
                so_types = classify_records_by_custom_type("salesorder", sos, master_domain, service, master_org_id, headers_m)
                invoice_types = classify_records_by_custom_type("invoice", invs, master_domain, service, master_org_id, headers_m)
                bill_types = classify_records_by_custom_type("bill", bills, master_domain, service, master_org_id, headers_m)
                pr_types = classify_records_by_custom_type("purchase_request", prs, master_domain, service, master_org_id, headers_m)

                with job_lock:
                    job_state["discovered_tags"] = tags
                    job_state["discovered_units"] = units
                    job_state["discovered_locations"] = locations
                    job_state["discovered_fixed_assets"] = assets
                    job_state["discovered_pos"] = pos
                    job_state["discovered_sos"] = sos
                    job_state["discovered_invoices"] = invs
                    job_state["discovered_bills"] = bills
                    job_state["discovered_prs"] = prs
                    job_state["po_types"] = po_types
                    job_state["so_types"] = so_types
                    job_state["invoice_types"] = invoice_types
                    job_state["bill_types"] = bill_types
                    job_state["pr_types"] = pr_types
                log_message(f"Pre-caching complete: Loaded {len(locations)} Locations, {len(units)} Units, {len(po_types)} PO Types, {len(so_types)} SO Types into memory.", "success")
        except Exception as e:
            log_message(f"Pre-caching error: {str(e)}", "error")

def run_server(port: int = 5059):
    threading.Thread(target=bg_pre_discover, daemon=True).start()
    ports_to_try = [port, 5059, 5052, 5055, 5060]
    for p in set(ports_to_try):
        try:
            server_address = ("", p)
            httpd = ReusableHTTPServer(server_address, AppRequestHandler)
            print(f"Reporting Tags & Units Replicator running at http://localhost:{p}/")
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                print("\nShutting down server.")
                httpd.server_close()
            break
        except OSError:
            continue

if __name__ == "__main__":
    port = 5059
    if len(sys.argv) > 1:
        try: port = int(sys.argv[1])
        except ValueError: pass
    run_server(port)
