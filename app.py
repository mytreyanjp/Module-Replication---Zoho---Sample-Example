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

# ==========================================
# STANDARD DEFAULT MODULES REGISTRY
# ==========================================

STANDARD_MODULES = [
    # Sales & Customers
    {"name": "Customer", "entity": "customer", "line_item_entity": None},
    {"name": "Contact", "entity": "contact", "line_item_entity": None},
    {"name": "Estimate", "entity": "estimate", "line_item_entity": "estimate_item"},
    {"name": "Sales Order", "entity": "salesorder", "line_item_entity": "salesorder_item"},
    {"name": "Invoice", "entity": "invoice", "line_item_entity": "invoice_item"},
    {"name": "Recurring Invoice", "entity": "recurring_invoice", "line_item_entity": "recurring_invoice_item"},
    {"name": "Credit Note", "entity": "creditnote", "line_item_entity": "creditnote_item"},
    {"name": "Sales Return", "entity": "salesreturn", "line_item_entity": "salesreturn_item"},
    {"name": "Delivery Challan", "entity": "delivery_challan", "line_item_entity": "delivery_challan_item"},
    {"name": "Package", "entity": "package", "line_item_entity": "package_item"},
    {"name": "Shipment Order", "entity": "shipment_order", "line_item_entity": None},
    {"name": "Retainer Invoice", "entity": "retainer_invoice", "line_item_entity": "retainer_invoice_item"},
    {"name": "Customer Payment", "entity": "customer_payment", "line_item_entity": None},
    {"name": "Payment", "entity": "payment", "line_item_entity": None},
    {"name": "Sales Receipt", "entity": "sales_receipt", "line_item_entity": "sales_receipt_item"},
    {"name": "Quote", "entity": "quote", "line_item_entity": None},

    # Purchases & Vendors
    {"name": "Vendor", "entity": "vendor", "line_item_entity": None},
    {"name": "Vendor Credit", "entity": "vendor_credit", "line_item_entity": "vendor_credit_item"},
    {"name": "Expense", "entity": "expense", "line_item_entity": None},
    {"name": "Recurring Expense", "entity": "recurring_expense", "line_item_entity": None},
    {"name": "Purchase Order", "entity": "purchaseorder", "line_item_entity": "purchaseorder_item"},
    {"name": "Bill", "entity": "bill", "line_item_entity": "bill_item"},
    {"name": "Recurring Bill", "entity": "recurring_bill", "line_item_entity": "recurring_bill_item"},
    {"name": "Purchase Receive", "entity": "purchase_receive", "line_item_entity": "purchase_receive_item"},
    {"name": "Vendor Payment", "entity": "vendor_payment", "line_item_entity": None},
    {"name": "Debit Note", "entity": "debit_note", "line_item_entity": "debit_note_item"},
    {"name": "Purchase Request", "entity": "purchase_request", "line_item_entity": None},
    {"name": "RFQ", "entity": "rfq", "line_item_entity": None},

    # Inventory, Operations & Manufacturing
    {"name": "Item", "entity": "item", "line_item_entity": None},
    {"name": "Composite Item", "entity": "composite_item", "line_item_entity": None},
    {"name": "Item Group", "entity": "item_group", "line_item_entity": None},
    {"name": "Pricebook", "entity": "pricebook", "line_item_entity": None},
    {"name": "Inventory Adjustment", "entity": "inventory_adjustment", "line_item_entity": "inventory_adjustment_item"},
    {"name": "Transfer Order", "entity": "transfer_order", "line_item_entity": "transfer_order_item"},
    {"name": "Bill of Materials", "entity": "bill_of_materials", "line_item_entity": "bill_of_materials_item"},
    {"name": "Work Order", "entity": "work_order", "line_item_entity": "work_order_item"},
    {"name": "Manufacturing Order", "entity": "manufacturing_order", "line_item_entity": None},
    {"name": "Production Order", "entity": "production_order", "line_item_entity": None},
    {"name": "Batch", "entity": "batch", "line_item_entity": None},
    {"name": "Serial Number", "entity": "serial_number", "line_item_entity": None},
    {"name": "Warehouse", "entity": "warehouse", "line_item_entity": None},

    # Projects & Time Tracking
    {"name": "Project", "entity": "project", "line_item_entity": None},
    {"name": "Task", "entity": "task", "line_item_entity": None},
    {"name": "Timesheet", "entity": "timesheet", "line_item_entity": None},
    {"name": "Time Entry", "entity": "time_entry", "line_item_entity": None},

    # Accountant & Banking
    {"name": "Chart of Accounts / Account", "entity": "account", "line_item_entity": None},
    {"name": "Journal", "entity": "journal", "line_item_entity": None},
    {"name": "Budget", "entity": "budget", "line_item_entity": None},
    {"name": "Fixed Asset", "entity": "fixed_asset", "line_item_entity": None},
    {"name": "Bank Account", "entity": "bank_account", "line_item_entity": None},
    {"name": "Banking", "entity": "banking", "line_item_entity": None},
    {"name": "Bank Rule", "entity": "bank_rule", "line_item_entity": None},
    {"name": "Currency", "entity": "currency", "line_item_entity": None},
    {"name": "Tax", "entity": "tax", "line_item_entity": None},
    {"name": "Branch", "entity": "branch", "line_item_entity": None},
]

job_state = {
    "is_running": False,
    "progress": 0,
    "status_text": "Idle",
    "stats": {"modules_created": 0, "fields_created": 0, "fields_updated": 0, "layouts_synced": 0},
    "logs": []
}

job_lock = threading.Lock()
CONFIG_FILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
TEST_FILE_PATH_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test.json")
TEST_FILE_PATH_RAW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test")


def log_message(msg: str, level: str = "info"):
    timestamp = time.strftime("%H:%M:%S")
    entry = {"time": timestamp, "msg": msg, "level": level}
    with job_lock:
        job_state["logs"].append(entry)
        if len(job_state["logs"]) > 2000:
            job_state["logs"].pop(0)
    print(f"[{timestamp}] [{level.upper()}] {msg}")


def get_auth_headers(cookie: str, csrf_token: str, service: str = "") -> dict:
    cookie_str = (cookie or "").strip()
    headers = {
        "Cookie": cookie_str,
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json;charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
    }

    csrf = (csrf_token or "").strip()
    if not csrf:
        for k in ["zomcscook", "CSRF_TOKEN", "CT_CSRF_TOKEN", "zbcscook", "_zcsr_token"]:
            if f"{k}=" in cookie_str:
                match = re.search(rf"{k}=([^;]+)", cookie_str)
                if match:
                    val = match.group(1).strip()
                    prefix = "zomcsparam=" if (service.lower() == "erp" or k == "zomcscook") else "zbcsparam="
                    csrf = f"{prefix}{val}"
                    break

    if csrf:
        if "=" in csrf:
            headers["X-ZCSRF-TOKEN"] = csrf
        else:
            prefix = "zomcsparam=" if service.lower() == "erp" else "zbcsparam="
            headers["X-ZCSRF-TOKEN"] = f"{prefix}{csrf}"

    return headers


def get_master_custom_modules(headers_m: dict, org_id: str, endpoints_m: dict) -> list:
    params = {"organization_id": org_id}
    resp = HTTP_SESSION.get(endpoints_m["modules"], headers=headers_m, params=params, verify=False, timeout=5)
    if resp.status_code != 200:
        log_message(f"Status {resp.status_code} discovering modules: {resp.text[:120]}", "warning")
        return []
    data = resp.json()
    return data.get("modules") or data.get("custom_modules") or []


def get_custom_fields_for_entity(endpoints: dict, headers: dict, params: dict, entity: str, is_custom_module: bool = False) -> list:
    p = dict(params)
    p["entity"] = entity
    try:
        resp = HTTP_SESSION.get(endpoints["fields"], headers=headers, params=p, verify=False, timeout=4)
        if resp.status_code != 200:
            return []
        data = resp.json()
        fields = data.get("customfields") or data.get("fields") or []
        custom_only = []
        for f in fields:
            is_cf = f.get("is_custom_field", False)
            fname = (f.get("field_name") or f.get("api_name") or "").strip().lower()
            if is_custom_module:
                if fname == "record_name" and not is_cf:
                    continue
                custom_only.append(f)
            else:
                if is_cf or fname.startswith("cf_") or f.get("customfield_id"):
                    custom_only.append(f)
        return custom_only
    except Exception:
        return []


def discover_master_modules_summary(service: str, domain: str, master_org: str, master_cookie: str, master_csrf: str) -> dict:
    master_base_url = f"https://{service}.{domain}/api/v3"
    endpoints_m = {
        "modules": f"{master_base_url}/settings/modules",
        "fields": f"{master_base_url}/settings/fields",
        "layouts": f"{master_base_url}/settings/layouts",
    }
    headers_m = get_auth_headers(master_cookie, master_csrf, service=service)
    params_m = {"organization_id": master_org}

    # 1. Fetch Custom Modules
    custom_mods_raw = get_master_custom_modules(headers_m, master_org, endpoints_m)
    custom_modules_list = []
    for cm in custom_mods_raw:
        cm_api = cm.get("api_name")
        cm_name = cm.get("module_name") or cm.get("singular_name") or cm_api
        flds = get_custom_fields_for_entity(endpoints_m, headers_m, params_m, cm_api, is_custom_module=True)
        custom_modules_list.append({
            "name": cm_name,
            "api_name": cm_api,
            "module_id": str(cm.get("module_id") or ""),
            "is_custom": True,
            "custom_fields_count": len(flds)
        })

    # 2. Probe Standard Modules concurrently
    from concurrent.futures import ThreadPoolExecutor

    def probe_std(sm):
        ent = sm["entity"]
        try:
            flds = get_custom_fields_for_entity(endpoints_m, headers_m, params_m, ent, is_custom_module=False)
            line_item_ent = sm.get("line_item_entity")
            line_flds = []
            if line_item_ent:
                line_flds = get_custom_fields_for_entity(endpoints_m, headers_m, params_m, line_item_ent, is_custom_module=False)
            total_cf = len(flds) + len(line_flds)
            return {
                "name": sm["name"],
                "entity": ent,
                "line_item_entity": line_item_ent,
                "is_custom": False,
                "custom_fields_count": total_cf,
                "header_fields_count": len(flds),
                "line_fields_count": len(line_flds)
            }
        except Exception:
            return {
                "name": sm["name"],
                "entity": ent,
                "line_item_entity": sm.get("line_item_entity"),
                "is_custom": False,
                "custom_fields_count": 0
            }

    with ThreadPoolExecutor(max_workers=10) as executor:
        standard_modules_list = list(executor.map(probe_std, STANDARD_MODULES))

    return {
        "status": "success",
        "custom_modules": custom_modules_list,
        "standard_modules": standard_modules_list
    }


def ensure_child_module(master_module: dict, headers_c: dict, child_org_id: str, endpoints_c: dict) -> tuple:
    params = {"organization_id": child_org_id}
    master_api = (master_module.get("api_name") or "").strip().lower()
    master_name = (master_module.get("module_name") or "").strip().lower()
    master_plural = (master_module.get("plural_name") or "").strip().lower()

    resp = HTTP_SESSION.get(endpoints_c["modules"], headers=headers_c, params=params, verify=False, timeout=6)
    if resp.status_code == 200:
        existing = resp.json().get("modules") or resp.json().get("custom_modules") or []
        for cm in existing:
            cm_api = (cm.get("api_name") or "").strip().lower()
            cm_name = (cm.get("module_name") or "").strip().lower()
            cm_plural = (cm.get("plural_name") or "").strip().lower()

            if (cm_api == master_api or 
                cm_name == master_name or 
                cm_plural == master_plural or
                cm_api.rstrip("s") == master_api.rstrip("s") or
                cm_name.rstrip("s") == master_name.rstrip("s")):
                log_message(f"Module '{master_module.get('module_name')}' exists in Child Org.", "info")
                return str(cm.get("module_id")), cm.get("api_name")

    singular_name = master_module.get("module_name") or master_module.get("singular_name")
    plural_name = master_module.get("plural_name") or singular_name

    clean_module = {"module_name": singular_name, "plural_name": plural_name}
    if master_module.get("description"):
        clean_module["description"] = master_module.get("description").strip()

    log_message(f"Creating module '{singular_name}' in Child Org {child_org_id}...", "action")
    create_resp = HTTP_SESSION.post(endpoints_c["modules"], headers=headers_c, params=params, json=clean_module, verify=False, timeout=8)
    if create_resp.status_code not in (200, 201) or create_resp.json().get("code") != 0:
        clean_module["module_name"] = singular_name.rstrip("s")
        create_resp = HTTP_SESSION.post(endpoints_c["modules"], headers=headers_c, params=params, json=clean_module, verify=False, timeout=8)

    if create_resp.status_code not in (200, 201) or create_resp.json().get("code") != 0:
        raise Exception(f"Failed to create module '{singular_name}': {create_resp.text}")

    with job_lock:
        job_state["stats"]["modules_created"] += 1

    res_data = create_resp.json().get("data") or create_resp.json().get("custom_module") or create_resp.json().get("module") or create_resp.json()
    log_message(f"Created custom module '{singular_name}'.", "success")
    return str(res_data.get("module_id") or res_data.get("custom_module_id", "")), res_data.get("api_name")


def fetch_master_layout_meta(master_entity: str, headers_m: dict, master_org_id: str, endpoints_m: dict) -> dict:
    params = {"organization_id": master_org_id, "entity": master_entity}
    meta = {"fields": {}, "table_sections": [], "raw_layout": {}}

    resp = HTTP_SESSION.get(endpoints_m["layouts"], headers=headers_m, params=params, verify=False, timeout=6)
    if resp.status_code != 200 or not resp.json().get("layouts"):
        return meta

    layout_id = resp.json()["layouts"][0].get("layout_id")
    detail_resp = HTTP_SESSION.get(f"{endpoints_m['layouts']}/{layout_id}", headers=headers_m, params=params, verify=False, timeout=6)
    if detail_resp.status_code != 200:
        return meta

    layout = detail_resp.json().get("layout", {})
    meta["raw_layout"] = layout

    for sec in layout.get("sections", []):
        sec_type = sec.get("type", "section")
        if sec_type == "table":
            meta["table_sections"].append(sec)
            t_details = sec.get("table_details", {})
            for t_fld in t_details.get("table_fields", []):
                fid = str(t_fld.get("customfield_id") or t_fld.get("field_id", ""))
                fname = (t_fld.get("field_name") or t_fld.get("api_name") or "").strip().lower()
                flbl = (t_fld.get("label") or t_fld.get("field_name_formatted") or "").strip().lower()
                if fid: meta["fields"][fid] = t_fld
                if fname: meta["fields"][fname] = t_fld
                if flbl: meta["fields"][flbl] = t_fld

        for col in sec.get("columns", []):
            for f in col:
                if isinstance(f, dict):
                    fid = str(f.get("customfield_id") or f.get("field_id", ""))
                    fname = (f.get("field_name") or f.get("api_name") or "").strip().lower()
                    flbl = (f.get("label") or f.get("field_name_formatted") or "").strip().lower()
                    if fid: meta["fields"][fid] = f
                    if fname: meta["fields"][fname] = f
                    if flbl: meta["fields"][flbl] = f

    return meta


def build_strict_create_payload(field_dict: dict, child_entity: str, layout_meta: dict) -> dict:
    lbl = field_dict.get("field_name_formatted") or field_dict.get("label") or field_dict.get("field_name")
    dt = field_dict.get("data_type", "string")

    fid = str(field_dict.get("field_id") or field_dict.get("customfield_id", ""))
    fname = (field_dict.get("field_name") or field_dict.get("api_name") or "").strip().lower()
    flbl = (lbl or "").strip().lower()
    f_meta = layout_meta.get("fields", {}).get(fid) or layout_meta.get("fields", {}).get(fname) or layout_meta.get("fields", {}).get(flbl) or {}

    payload = {
        "label": str(lbl),
        "data_type": dt,
        "entity": child_entity,
        "show_on_pdf": field_dict.get("show_on_pdf", True),
    }

    if field_dict.get("help_text"): payload["help_text"] = field_dict["help_text"]
    if field_dict.get("is_mandatory") is not None: payload["is_mandatory"] = field_dict["is_mandatory"]

    if dt == "autonumber":
        prefix = f_meta.get("autonumber_prefix") or field_dict.get("autonumber_prefix") or ""
        start = f_meta.get("autonumber_start") or field_dict.get("autonumber_start") or f_meta.get("field_preferences", {}).get("autonumber_start")
        suffix = f_meta.get("autonumber_suffix") or field_dict.get("autonumber_suffix") or ""
        if not start:
            val = str(field_dict.get("value") or f_meta.get("value") or "")
            match = re.search(r"(\d+)$", val)
            if match:
                start = match.group(1)
                if not prefix: prefix = val[:match.start()]
            else:
                start = "0001"
        payload["autonumber_prefix"] = str(prefix)
        payload["autonumber_start"] = str(start)
        payload["autonumber_suffix"] = str(suffix)
    elif dt in ("dropdown", "multiselect"):
        for k in ["customfield_values", "values", "options"]:
            if field_dict.get(k): payload[k] = field_dict[k]; break
    elif dt in ("attachment", "image"):
        payload["show_on_pdf"] = False
    elif dt in ("decimal", "amount", "percent", "currency"):
        prec = field_dict.get("decimal_places") or field_dict.get("decimal_precision") or f_meta.get("field_preferences", {}).get("decimal_precision")
        if prec is not None: payload["decimal_places"] = prec
    elif dt in ("check_box", "boolean"):
        if "default_value" in field_dict: payload["default_value"] = field_dict["default_value"]
    elif dt == "lookup":
        rel_ent = (field_dict.get("related_entity") or 
                   field_dict.get("parent_entity") or 
                   field_dict.get("rel_entity") or 
                   field_dict.get("relation_entity") or 
                   field_dict.get("rel_module") or 
                   field_dict.get("lookup_entity") or 
                   field_dict.get("target_entity") or 
                   f_meta.get("related_entity") or 
                   f_meta.get("parent_entity") or 
                   f_meta.get("relation_entity") or 
                   field_dict.get("field_preferences", {}).get("related_entity") or 
                   field_dict.get("field_preferences", {}).get("parent_entity"))

        rel_list = (field_dict.get("related_list_name") or 
                    field_dict.get("relation_list_name") or 
                    field_dict.get("related_list_label") or 
                    f_meta.get("related_list_name") or 
                    f_meta.get("relation_list_name") or 
                    f_meta.get("related_list_label") or 
                    field_dict.get("field_preferences", {}).get("related_list_name"))

        if not rel_list:
            clean_entity_label = (layout_meta.get("entity_formatted") or child_entity.replace("cm_", "").replace("_", " ").title())
            rel_list = f"{clean_entity_label}s" if not clean_entity_label.endswith("s") else clean_entity_label

        if rel_ent:
            p_ent = str(rel_ent).strip().lower()
            if p_ent in ("customer", "customers", "client", "clients"): p_ent = "customer"
            elif p_ent in ("vendor", "vendors", "supplier", "suppliers"): p_ent = "vendor"
            elif p_ent in ("salesorder", "salesorders", "sales_order", "sales_orders"): p_ent = "salesorder"
            elif p_ent in ("purchaseorder", "purchaseorders", "purchase_order", "purchase_orders"): p_ent = "purchaseorder"
            elif p_ent in ("warehouse", "warehouses"): p_ent = "warehouse"
            elif p_ent in ("user", "users", "staff", "employee", "employees"): p_ent = "users"
            elif p_ent in ("item", "items"): p_ent = "item"
            elif p_ent in ("estimate", "estimates", "quote", "quotes"): p_ent = "estimate"
            elif p_ent in ("invoice", "invoices"): p_ent = "invoice"
            payload["related_entity"] = p_ent

        if rel_list:
            payload["related_list_name"] = str(rel_list).strip()

    return payload


def build_strict_update_payload(field_dict: dict, child_entity: str, layout_meta: dict) -> dict:
    lbl = field_dict.get("field_name_formatted") or field_dict.get("label") or field_dict.get("field_name")
    dt = field_dict.get("data_type", "string")

    fid = str(field_dict.get("field_id") or field_dict.get("customfield_id", ""))
    fname = (field_dict.get("field_name") or field_dict.get("api_name") or "").strip().lower()
    flbl = (lbl or "").strip().lower()
    f_meta = layout_meta.get("fields", {}).get(fid) or layout_meta.get("fields", {}).get(fname) or layout_meta.get("fields", {}).get(flbl) or {}

    payload = {"label": str(lbl), "show_on_pdf": field_dict.get("show_on_pdf", True)}
    if dt in ("attachment", "image"): payload["show_on_pdf"] = False
    if field_dict.get("help_text"): payload["help_text"] = field_dict["help_text"]
    if field_dict.get("is_mandatory") is not None: payload["is_mandatory"] = field_dict["is_mandatory"]

    if dt == "autonumber":
        prefix = f_meta.get("autonumber_prefix") or field_dict.get("autonumber_prefix") or ""
        start = f_meta.get("autonumber_start") or field_dict.get("autonumber_start") or f_meta.get("field_preferences", {}).get("autonumber_start")
        suffix = f_meta.get("autonumber_suffix") or field_dict.get("autonumber_suffix") or ""
        if not start:
            val = str(field_dict.get("value") or f_meta.get("value") or "")
            match = re.search(r"(\d+)$", val)
            if match:
                start = match.group(1)
                if not prefix: prefix = val[:match.start()]
            else:
                start = "0001"
        payload["autonumber_prefix"] = str(prefix)
        payload["autonumber_start"] = str(start)
        payload["autonumber_suffix"] = str(suffix)
    elif dt == "lookup":
        rel_ent = field_dict.get("related_entity") or field_dict.get("parent_entity") or f_meta.get("related_entity")
        rel_list = field_dict.get("related_list_name") or f_meta.get("related_list_name")
        if rel_ent:
            p_ent = str(rel_ent).strip().lower()
            if p_ent in ("customer", "customers", "client", "clients"): p_ent = "customer"
            elif p_ent in ("vendor", "vendors", "supplier", "suppliers"): p_ent = "vendor"
            elif p_ent in ("salesorder", "salesorders", "sales_order", "sales_orders"): p_ent = "salesorder"
            elif p_ent in ("purchaseorder", "purchaseorders", "purchase_order", "purchase_orders"): p_ent = "purchaseorder"
            elif p_ent in ("warehouse", "warehouses"): p_ent = "warehouse"
            elif p_ent in ("user", "users", "staff", "employee", "employees"): p_ent = "users"
            elif p_ent in ("item", "items"): p_ent = "item"
            elif p_ent in ("estimate", "estimates", "quote", "quotes"): p_ent = "estimate"
            elif p_ent in ("invoice", "invoices"): p_ent = "invoice"
            payload["related_entity"] = p_ent
        if rel_list:
            payload["related_list_name"] = str(rel_list).strip()

    for k in ["customfield_values", "values", "options"]:
        if field_dict.get(k): payload[k] = field_dict[k]; break

    return payload


def sync_fields_and_build_map(master_entity: str, child_entity: str, headers_m: dict, headers_c: dict, master_org_id: str, child_org_id: str, layout_meta: dict, endpoints_m: dict, endpoints_c: dict, is_custom_module: bool = True) -> tuple:
    field_id_map = {}
    table_id_map = {}

    params_m = {"organization_id": master_org_id, "entity": master_entity}
    params_c = {"organization_id": child_org_id, "entity": child_entity}

    m_resp = HTTP_SESSION.get(endpoints_m["fields"], headers=headers_m, params=params_m, verify=False, timeout=6)
    if m_resp.status_code != 200:
        return field_id_map, table_id_map

    master_fields = m_resp.json().get("customfields") or m_resp.json().get("fields") or []
    custom_only_fields = []
    for mf in master_fields:
        is_cf = mf.get("is_custom_field", False)
        fname = (mf.get("field_name") or mf.get("api_name") or "").strip().lower()
        if is_custom_module:
            if fname == "record_name" and not is_cf: continue
            custom_only_fields.append(mf)
        else:
            if is_cf or fname.startswith("cf_") or mf.get("customfield_id"):
                custom_only_fields.append(mf)

    if not custom_only_fields:
        return field_id_map, table_id_map

    log_message(f"Found {len(custom_only_fields)} custom field(s) for '{master_entity}'.", "info")

    c_resp = HTTP_SESSION.get(endpoints_c["fields"], headers=headers_c, params=params_c, verify=False, timeout=6)
    child_fields = (c_resp.json().get("customfields") or c_resp.json().get("fields") or []) if c_resp.status_code == 200 else []

    child_field_lookup = {}
    for cf in child_fields:
        lbl = (cf.get("field_name_formatted") or cf.get("label") or "").strip().lower()
        fname = (cf.get("field_name") or cf.get("api_name") or "").strip().lower()
        if lbl: child_field_lookup[lbl] = cf
        if fname: child_field_lookup[fname] = cf

    for m_field in custom_only_fields:
        master_id = str(m_field.get("field_id") or m_field.get("customfield_id", ""))
        label = (m_field.get("field_name_formatted") or m_field.get("label") or "").strip()
        fname = (m_field.get("field_name") or m_field.get("api_name") or "").strip()
        data_type = m_field.get("data_type")

        child_match = child_field_lookup.get(label.lower()) or child_field_lookup.get(fname.lower())

        if child_match:
            child_field_id = str(child_match.get("field_id") or child_match.get("customfield_id"))
            field_id_map[master_id] = child_field_id

            if data_type == "table":
                table_id_map[master_id] = child_field_id
                continue

            put_url = f"{endpoints_c['fields']}/{child_field_id}"
            clean_upd = build_strict_update_payload(m_field, child_entity, layout_meta)

            log_message(f"Updating field '{label}' in Child Org...", "info")
            put_res = HTTP_SESSION.put(put_url, headers=headers_c, params={"organization_id": child_org_id}, json=clean_upd, verify=False, timeout=8)
            if put_res.status_code in (200, 201) and put_res.json().get("code") == 0:
                with job_lock: job_state["stats"]["fields_updated"] += 1
        else:
            if data_type == "table":
                continue

            log_message(f"Creating field '{label}' ({data_type}) in Child Org...", "action")
            clean_crt = build_strict_create_payload(m_field, child_entity, layout_meta)
            post_res = HTTP_SESSION.post(endpoints_c["fields"], headers=headers_c, params={"organization_id": child_org_id}, json=clean_crt, verify=False, timeout=8)

            if post_res.status_code in (200, 201) and post_res.json().get("code") == 0:
                res_json = post_res.json()
                res_data = res_json.get("data") or res_json.get("customfield") or res_json.get("field") or res_json
                new_child_id = str(res_data.get("customfield_id") or res_data.get("field_id", ""))
                if new_child_id and master_id: field_id_map[master_id] = new_child_id
                with job_lock: job_state["stats"]["fields_created"] += 1
                log_message(f"Created field '{label}'.", "success")
            else:
                # Retry with stripped minimal payload if extra keys or unexpected params caused failure
                min_payload = {"label": str(label), "data_type": data_type, "entity": child_entity, "show_on_pdf": clean_crt.get("show_on_pdf", True)}
                if data_type in ("dropdown", "multiselect") and clean_crt.get("customfield_values"):
                    min_payload["customfield_values"] = clean_crt["customfield_values"]
                if data_type == "autonumber":
                    for k in ["autonumber_prefix", "autonumber_start", "autonumber_suffix"]:
                        if clean_crt.get(k): min_payload[k] = clean_crt[k]
                if data_type == "lookup":
                    if clean_crt.get("related_entity"): min_payload["related_entity"] = clean_crt["related_entity"]
                    if clean_crt.get("related_list_name"): min_payload["related_list_name"] = clean_crt["related_list_name"]

                retry_res = HTTP_SESSION.post(endpoints_c["fields"], headers=headers_c, params={"organization_id": child_org_id}, json=min_payload, verify=False, timeout=8)
                if retry_res.status_code in (200, 201) and retry_res.json().get("code") == 0:
                    r_data = retry_res.json().get("data") or retry_res.json().get("customfield") or retry_res.json().get("field") or retry_res.json()
                    new_child_id = str(r_data.get("customfield_id") or r_data.get("field_id", ""))
                    if new_child_id and master_id: field_id_map[master_id] = new_child_id
                    with job_lock: job_state["stats"]["fields_created"] += 1
                    log_message(f"Created field '{label}'.", "success")
                else:
                    err_json = retry_res.json() if ("{" in retry_res.text and retry_res.text.strip().startswith("{")) else (post_res.json() if ("{" in post_res.text and post_res.text.strip().startswith("{")) else {})
                    err_code = err_json.get("code")
                    if err_code == 120113:
                        log_message(f"Field limit reached for '{label}' ({data_type}) in Child Org (Organization plan quota limit exceeded).", "warning")
                    elif err_code == 120128:
                        target_mod = clean_crt.get("related_entity", "unknown")
                        log_message(f"Cannot create lookup '{label}': Target module '{target_mod}' does not exist in Child Org. Please select and replicate '{target_mod}' first.", "warning")
                    else:
                        log_message(f"Failed to create field '{label}': {post_res.text}", "error")

    # Subform / Table Subfields
    for t_sec in layout_meta.get("table_sections", []):
        t_details = t_sec.get("table_details", {})
        sub_entity = t_details.get("table_module_name")
        if sub_entity:
            sub_m_resp = HTTP_SESSION.get(endpoints_m["fields"], headers=headers_m, params={"organization_id": master_org_id, "entity": sub_entity}, verify=False, timeout=6)
            if sub_m_resp.status_code == 200:
                sub_master_fields = sub_m_resp.json().get("fields") or sub_m_resp.json().get("customfields") or []
                sub_c_resp = HTTP_SESSION.get(endpoints_c["fields"], headers=headers_c, params={"organization_id": child_org_id, "entity": sub_entity}, verify=False, timeout=6)
                sub_child_fields = (sub_c_resp.json().get("fields") or sub_c_resp.json().get("customfields") or []) if sub_c_resp.status_code == 200 else []

                sub_lookup = {}
                for scf in sub_child_fields:
                    slbl = (scf.get("field_name_formatted") or scf.get("label") or "").strip().lower()
                    sfname = (scf.get("field_name") or scf.get("api_name") or "").strip().lower()
                    if slbl: sub_lookup[slbl] = scf
                    if sfname: sub_lookup[sfname] = scf

                for smf in sub_master_fields:
                    sm_id = str(smf.get("field_id") or smf.get("customfield_id", ""))
                    s_label = (smf.get("field_name_formatted") or smf.get("label") or "").strip()
                    s_fname = (smf.get("field_name") or smf.get("api_name") or "").strip()
                    s_match = sub_lookup.get(s_label.lower()) or sub_lookup.get(s_fname.lower())

                    if s_match:
                        sc_id = str(s_match.get("field_id") or s_match.get("customfield_id"))
                        field_id_map[sm_id] = sc_id
                    else:
                        clean_sub_crt = build_strict_create_payload(smf, sub_entity, layout_meta)
                        sub_post = HTTP_SESSION.post(endpoints_c["fields"], headers=headers_c, params={"organization_id": child_org_id}, json=clean_sub_crt, verify=False, timeout=8)
                        if sub_post.status_code in (200, 201) and sub_post.json().get("code") == 0:
                            s_res_data = sub_post.json().get("data") or sub_post.json().get("customfield") or sub_post.json().get("field") or sub_post.json()
                            s_new_id = str(s_res_data.get("customfield_id") or s_res_data.get("field_id", ""))
                            if s_new_id and sm_id: field_id_map[sm_id] = s_new_id
                            with job_lock: job_state["stats"]["fields_created"] += 1
                        else:
                            min_sub = {"label": str(s_label), "data_type": smf.get("data_type", "string"), "entity": sub_entity, "show_on_pdf": True}
                            sub_retry = HTTP_SESSION.post(endpoints_c["fields"], headers=headers_c, params={"organization_id": child_org_id}, json=min_sub, verify=False, timeout=8)
                            if sub_retry.status_code in (200, 201) and sub_retry.json().get("code") == 0:
                                s_res_data = sub_retry.json().get("data") or sub_retry.json().get("customfield") or sub_retry.json().get("field") or sub_retry.json()
                                s_new_id = str(s_res_data.get("customfield_id") or s_res_data.get("field_id", ""))
                                if s_new_id and sm_id: field_id_map[sm_id] = s_new_id
                                with job_lock: job_state["stats"]["fields_created"] += 1

    return field_id_map, table_id_map


def remap_and_sync_layout(master_entity: str, child_entity: str, headers_m: dict, headers_c: dict, master_org_id: str, child_org_id: str, field_id_map: dict, master_layout: dict, endpoints_c: dict):
    params_c = {"organization_id": child_org_id, "entity": child_entity}
    c_resp = HTTP_SESSION.get(endpoints_c["layouts"], headers=headers_c, params=params_c, verify=False, timeout=6)
    if c_resp.status_code != 200 or not c_resp.json().get("layouts"):
        return
    child_layout_id = c_resp.json()["layouts"][0].get("layout_id")

    c_detail_resp = HTTP_SESSION.get(f"{endpoints_c['layouts']}/{child_layout_id}", headers=headers_c, params=params_c, verify=False, timeout=6)
    if c_detail_resp.status_code != 200:
        return
    child_layout = c_detail_resp.json().get("layout", {})

    c_fields_resp = HTTP_SESSION.get(endpoints_c["fields"], headers=headers_c, params=params_c, verify=False, timeout=6)
    child_all_fields = (c_fields_resp.json().get("fields") or c_fields_resp.json().get("customfields") or []) if c_fields_resp.status_code == 200 else []

    child_field_by_id = {}
    child_field_by_name = {}
    child_field_by_label = {}
    child_default_field = None

    for f in child_all_fields:
        cid = str(f.get("customfield_id") or f.get("field_id", ""))
        fname = (f.get("field_name") or f.get("api_name") or "").strip().lower()
        lbl = (f.get("label") or f.get("field_name_formatted") or "").strip().lower()
        if cid: child_field_by_id[cid] = f
        if fname: child_field_by_name[fname] = f
        if lbl: child_field_by_label[lbl] = f
        if fname == "record_name" or f.get("field_preferences", {}).get("is_default_field"):
            child_default_field = copy.deepcopy(f)

    child_sec_by_name = {}
    child_existing_tables = {}
    for cs in child_layout.get("sections", []):
        s_name = (cs.get("name") or "").strip().lower()
        s_type = cs.get("type", "section")
        if s_name: child_sec_by_name[(s_name, s_type)] = cs

        if s_type == "table":
            t_det = cs.get("table_details", {})
            t_lbl = (t_det.get("label") or cs.get("name") or "").strip().lower()
            t_fname = (t_det.get("field_name") or "").strip().lower()
            if t_lbl: child_existing_tables[t_lbl] = cs
            if t_fname: child_existing_tables[t_fname] = cs
            for tf in t_det.get("table_fields", []):
                t_cid = str(tf.get("customfield_id") or tf.get("field_id", ""))
                t_fname = (tf.get("field_name") or tf.get("api_name") or "").strip().lower()
                t_lbl = (tf.get("label") or tf.get("field_name_formatted") or "").strip().lower()
                if t_cid: child_field_by_id[t_cid] = tf
                if t_fname: child_field_by_name[t_fname] = tf
                if t_lbl: child_field_by_label[t_lbl] = tf

        for col in cs.get("columns", []):
            if isinstance(col, list):
                for f in col:
                    if isinstance(f, dict):
                        cid = str(f.get("customfield_id") or f.get("field_id", ""))
                        fname = (f.get("field_name") or f.get("api_name") or "").strip().lower()
                        lbl = (f.get("label") or f.get("field_name_formatted") or "").strip().lower()
                        if cid and cid not in child_field_by_id: child_field_by_id[cid] = f
                        if fname and fname not in child_field_by_name: child_field_by_name[fname] = f
                        if lbl and lbl not in child_field_by_label: child_field_by_label[lbl] = f

    master_sections = master_layout.get("sections", [])
    new_sections = []
    update_fields = []
    record_name_placed = False

    for s_idx, m_sec in enumerate(master_sections):
        sec_type = m_sec.get("type", "section")
        sec_name = (m_sec.get("name") or "").strip()
        sec_name_l = sec_name.lower()

        if sec_type == "table":
            m_t_det = m_sec.get("table_details", {})
            t_lbl = (m_t_det.get("label") or sec_name).strip()
            t_lbl_l = t_lbl.lower()

            existing_c_tsec = child_sec_by_name.get((t_lbl_l, "table")) or child_existing_tables.get(t_lbl_l)
            c_sec_id = existing_c_tsec.get("section_id") if existing_c_tsec else None
            c_t_cid = None
            if existing_c_tsec:
                c_tdet = existing_c_tsec.get("table_details", {})
                c_t_cid = str(c_tdet.get("customfield_id") or c_tdet.get("field_id", ""))

            m_tf_list = m_t_det.get("table_fields", [])
            table_col_names = []
            tf_payload_list = []

            for tf in m_tf_list:
                tf_lbl = (tf.get("label") or tf.get("field_name_formatted") or tf.get("field_name", "")).strip()
                tf_dt = tf.get("data_type", "string")
                table_col_names.append({"name": tf_lbl})

                tf_item = {
                    "is_mandatory": tf.get("is_mandatory", False),
                    "show_on_portal": False,
                    "is_basecurrency_amount": tf.get("is_basecurrency_amount", True),
                    "data_type": tf_dt,
                    "pii_type": tf.get("pii_type", "non_pii"),
                    "entity": child_entity,
                    "is_unique": tf.get("is_unique", False),
                    "label": tf_lbl,
                    "external_fields": [None],
                    "show_on_pdf": tf.get("show_on_pdf", True)
                }

                c_tf_match = child_field_by_label.get(tf_lbl.lower()) or child_field_by_name.get((tf.get("field_name") or "").lower())
                if c_tf_match and c_tf_match.get("customfield_id"):
                    tf_item["customfield_id"] = str(c_tf_match.get("customfield_id"))

                tf_payload_list.append(tf_item)

            table_sec = {
                "name": t_lbl,
                "can_show_section_name": False,
                "section_spacing_type": "none",
                "columns": [table_col_names, []],
                "type": "table",
                "is_mandatory": False
            }
            if c_sec_id: table_sec["section_id"] = c_sec_id
            new_sections.append(table_sec)

            upd_table_item = {
                "help_text": m_t_det.get("help_text", ""),
                "label": t_lbl,
                "is_mandatory": m_t_det.get("is_mandatory", False),
                "show_on_pdf": m_t_det.get("show_on_pdf", True),
                "show_on_portal": False,
                "edit_on_portal": False,
                "data_type": "table",
                "entity": child_entity,
                "table_details": {
                    "table_fields": tf_payload_list,
                    "aggregate_fields": [],
                    "table_fields_reorder": [t["name"] for t in table_col_names],
                    "aggregate_fields_reorder": [],
                    "delete_fields": [],
                    "reorder_rows": m_t_det.get("reorder_rows", True)
                }
            }
            if c_t_cid: upd_table_item["customfield_id"] = c_t_cid
            update_fields.append(upd_table_item)
            continue

        clean_sec = {
            "name": sec_name,
            "can_show_section_name": m_sec.get("can_show_section_name", True),
            "section_spacing_type": m_sec.get("section_spacing_type", "none"),
            "type": "section",
            "is_mandatory": m_sec.get("is_mandatory", False)
        }

        matched_c_sec = child_sec_by_name.get((sec_name_l, "section"))
        if matched_c_sec: clean_sec["section_id"] = matched_c_sec.get("section_id")

        new_columns = []
        for c_idx, m_col in enumerate(m_sec.get("columns", [])):
            new_col = []
            if isinstance(m_col, list):
                for m_field in m_col:
                    if isinstance(m_field, dict):
                        m_id = str(m_field.get("customfield_id") or m_field.get("field_id", ""))
                        fname = (m_field.get("field_name") or m_field.get("api_name") or "").strip().lower()
                        lbl = (m_field.get("label") or m_field.get("field_name_formatted") or "").strip().lower()

                        target_cid = field_id_map.get(m_id)
                        c_field_obj = None

                        if target_cid and target_cid in child_field_by_id:
                            c_field_obj = child_field_by_id[target_cid]
                        elif fname in child_field_by_name:
                            c_field_obj = child_field_by_name[fname]
                        elif lbl in child_field_by_label:
                            c_field_obj = child_field_by_label[lbl]

                        if c_field_obj:
                            c_id_val = str(c_field_obj.get("field_id") or c_field_obj.get("customfield_id", ""))
                            if c_id_val: new_col.append({"field_id": c_id_val})
                            if (c_field_obj.get("field_name") or "").strip().lower() == "record_name":
                                record_name_placed = True

            new_columns.append(new_col)

        if s_idx == 0 and not record_name_placed and child_default_field:
            c_id_val = str(child_default_field.get("field_id") or child_default_field.get("customfield_id", ""))
            if c_id_val:
                if not new_columns: new_columns = [[], []]
                elif len(new_columns) == 1: new_columns.append([])
                new_columns[0].insert(0, {"field_id": c_id_val})
                record_name_placed = True

        while len(new_columns) < 2:
            new_columns.append([])

        clean_sec["columns"] = new_columns
        new_sections.append(clean_sec)

    clean_payload = {
        "name": child_layout.get("name") or "Standard",
        "entity": child_entity,
        "sections": new_sections,
        "is_draft": False
    }
    if update_fields: clean_payload["update_fields"] = update_fields

    put_url = f"{endpoints_c['layouts']}/{child_layout_id}"
    res = HTTP_SESSION.put(put_url, headers=headers_c, params=params_c, json=clean_payload, verify=False, timeout=8)
    if res.status_code == 200 and res.json().get("code") == 0:
        with job_lock: job_state["stats"]["layouts_synced"] += 1
        log_message(f"Layout synced for '{child_entity}'.", "success")


def replication_worker(config: dict):
    with job_lock:
        job_state["is_running"] = True
        job_state["progress"] = 0
        job_state["status_text"] = "Starting..."
        job_state["stats"] = {"modules_created": 0, "fields_created": 0, "fields_updated": 0, "layouts_synced": 0}
        job_state["logs"] = []

    service = (config.get("service") or "").strip().lower()
    master_domain = (config.get("master_domain") or config.get("domain") or "").strip()
    child_domain = (config.get("child_domain") or master_domain).strip()

    master_org = (config.get("master_org_id") or "").strip()
    master_cookie = (config.get("master_cookie") or "").strip()
    master_csrf = (config.get("master_csrf") or "").strip()

    child_cookie = (config.get("child_cookie") or "").strip() or master_cookie
    child_csrf = (config.get("child_csrf") or "").strip() or master_csrf
    children = config.get("children", [])

    master_base_url = f"https://{service}.{master_domain}/api/v3"
    endpoints_m = {
        "modules": f"{master_base_url}/settings/modules",
        "fields": f"{master_base_url}/settings/fields",
        "layouts": f"{master_base_url}/settings/layouts",
    }

    child_base_url = f"https://{service}.{child_domain}/api/v3"
    endpoints_c = {
        "modules": f"{child_base_url}/settings/modules",
        "fields": f"{child_base_url}/settings/fields",
        "layouts": f"{child_base_url}/settings/layouts",
    }

    try:
        log_message(f"Target: {service.upper()} | Master: {master_org} ({master_domain}) -> Children ({child_domain})", "info")
        headers_m = get_auth_headers(master_cookie, master_csrf, service=service)

        custom_modules_all = get_master_custom_modules(headers_m, master_org, endpoints_m)
        log_message(f"Discovered {len(custom_modules_all)} custom module(s) in Master.", "info")

        # Filter custom modules if selection is provided
        selected_custom_apis = config.get("selected_custom_modules")
        if selected_custom_apis is not None:
            custom_modules = [cm for cm in custom_modules_all if cm.get("api_name") in selected_custom_apis]
            log_message(f"Selected {len(custom_modules)} of {len(custom_modules_all)} custom module(s) for replication.", "info")
        else:
            custom_modules = custom_modules_all

        # Filter standard modules if selection is provided
        selected_std_entities = config.get("selected_standard_modules")
        if selected_std_entities is not None:
            std_modules_to_sync = [sm for sm in STANDARD_MODULES if sm.get("entity") in selected_std_entities]
            log_message(f"Selected {len(std_modules_to_sync)} of {len(STANDARD_MODULES)} standard module(s) for replication.", "info")
        else:
            std_modules_to_sync = STANDARD_MODULES

        total_steps = max(1, len(children) * (len(custom_modules) + len(std_modules_to_sync)))
        current_step = 0

        for c_idx, child in enumerate(children, start=1):
            child_org = child.get("org_id", "").strip()
            c_cookie = child.get("cookie") or child_cookie
            c_csrf = child.get("csrf_token") or child_csrf

            if not child_org:
                continue

            log_message(f"--- Syncing Child Org {child_org} on {child_domain} ({c_idx}/{len(children)}) ---", "action")
            headers_c = get_auth_headers(c_cookie, c_csrf, service=service)

            # PHASE 1: Ensure ALL Custom Modules exist in Child Org FIRST
            # This guarantees lookup fields can resolve target modules without 120128 errors.
            child_module_map = {}
            for cm in custom_modules:
                cm_name = cm.get("module_name")
                cm_api = cm.get("api_name")
                child_mid, child_api = ensure_child_module(cm, headers_c, child_org, endpoints_c)
                child_module_map[cm_api] = (child_mid, child_api)

            # PHASE 2: Sync Fields for all Custom Modules
            field_maps = {}
            layout_metas = {}
            for cm in custom_modules:
                cm_name = cm.get("module_name")
                cm_api = cm.get("api_name")
                child_mid, child_api = child_module_map.get(cm_api, (None, cm_api))

                layout_meta = fetch_master_layout_meta(cm_api, headers_m, master_org, endpoints_m)
                layout_metas[cm_api] = layout_meta

                field_map, _ = sync_fields_and_build_map(
                    cm_api, child_api, headers_m, headers_c, master_org, child_org,
                    layout_meta, endpoints_m, endpoints_c, is_custom_module=True
                )
                field_maps[cm_api] = field_map

                current_step += 1
                with job_lock:
                    job_state["progress"] = int((current_step / total_steps) * 100)
                    job_state["status_text"] = f"Syncing {cm_name} -> {child_org}"
                time.sleep(0.15)

            # PHASE 3: Sync Standard Modules
            for sm in std_modules_to_sync:
                sm_name = sm["name"]
                sm_entity = sm["entity"]
                line_item_ent = sm.get("line_item_entity")

                layout_meta = fetch_master_layout_meta(sm_entity, headers_m, master_org, endpoints_m)
                field_map, _ = sync_fields_and_build_map(
                    sm_entity, sm_entity, headers_m, headers_c, master_org, child_org,
                    layout_meta, endpoints_m, endpoints_c, is_custom_module=False
                )

                if line_item_ent:
                    sync_fields_and_build_map(
                        line_item_ent, line_item_ent, headers_m, headers_c, master_org, child_org,
                        layout_meta, endpoints_m, endpoints_c, is_custom_module=False
                    )

                if layout_meta.get("raw_layout"):
                    remap_and_sync_layout(
                        sm_entity, sm_entity, headers_m, headers_c, master_org, child_org,
                        field_map, layout_meta.get("raw_layout", {}), endpoints_c
                    )

                current_step += 1
                with job_lock:
                    job_state["progress"] = int((current_step / total_steps) * 100)
                    job_state["status_text"] = f"Syncing {sm_name} -> {child_org}"
                time.sleep(0.1)

            # PHASE 4: Sync Layouts for all Custom Modules
            for cm in custom_modules:
                cm_name = cm.get("module_name")
                cm_api = cm.get("api_name")
                child_mid, child_api = child_module_map.get(cm_api, (None, cm_api))
                layout_meta = layout_metas.get(cm_api, {})
                field_map = field_maps.get(cm_api, {})

                if layout_meta.get("raw_layout"):
                    remap_and_sync_layout(
                        cm_api, child_api, headers_m, headers_c, master_org, child_org,
                        field_map, layout_meta.get("raw_layout", {}), endpoints_c
                    )

                current_step += 1
                with job_lock:
                    job_state["progress"] = int((current_step / total_steps) * 100)
                    job_state["status_text"] = f"Syncing Layout for {cm_name} -> {child_org}"
                time.sleep(0.1)

            log_message(f"Completed Child Org {child_org}.", "success")

        with job_lock:
            job_state["progress"] = 100
            job_state["status_text"] = "Completed"
        log_message("All organizations synchronized successfully.", "success")

    except Exception as e:
        log_message(f"Error: {str(e)}", "error")
        with job_lock:
            job_state["status_text"] = f"Error: {str(e)}"
    finally:
        with job_lock:
            job_state["is_running"] = False


# ==========================================
# MINIMALIST, CLEAN WEB UI
# ==========================================

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Zoho Metadata Replicator</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background-color: #f8fafc;
      color: #0f172a;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      font-size: 14px;
      line-height: 1.5;
      padding: 24px;
    }
    .wrapper {
      max-width: 1200px;
      margin: 0 auto;
    }
    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding-bottom: 16px;
      margin-bottom: 20px;
      border-bottom: 1px solid #e2e8f0;
    }
    h1 {
      font-size: 18px;
      font-weight: 600;
      color: #0f172a;
    }
    .header-btns {
      display: flex;
      gap: 8px;
    }
    
    .grid {
      display: grid;
      grid-template-columns: 440px 1fr;
      gap: 20px;
      align-items: start;
    }
    
    .panel {
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      padding: 16px;
      margin-bottom: 16px;
    }
    .panel-title {
      font-size: 12px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      color: #475569;
      margin-bottom: 12px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    
    .form-group {
      margin-bottom: 12px;
    }
    .form-label {
      display: block;
      font-size: 12px;
      font-weight: 500;
      color: #334155;
      margin-bottom: 4px;
    }
    .input-text, textarea, select {
      width: 100%;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      color: #0f172a;
      font-size: 13px;
      padding: 8px 10px;
      font-family: inherit;
    }
    .input-text:focus, textarea:focus {
      outline: none;
      border-color: #0f172a;
    }
    textarea {
      font-family: monospace;
      font-size: 11px;
      resize: vertical;
    }
    
    .radio-toggle {
      display: flex;
      gap: 12px;
    }
    .radio-toggle label {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 13px;
      cursor: pointer;
    }

    .badge {
      font-size: 10px;
      font-weight: 600;
      padding: 2px 6px;
      border-radius: 4px;
      background: #f1f5f9;
      color: #475569;
    }
    .badge-success { background: #dcfce7; color: #15803d; }
    
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 7px 12px;
      font-size: 13px;
      font-weight: 500;
      border-radius: 6px;
      cursor: pointer;
      border: 1px solid #cbd5e1;
      background: #ffffff;
      color: #0f172a;
      transition: all 0.1s ease;
    }
    .btn:hover {
      background: #f8fafc;
      border-color: #94a3b8;
    }
    .btn-primary {
      background: #0f172a;
      border-color: #0f172a;
      color: #ffffff;
      font-weight: 600;
    }
    .btn-primary:hover {
      background: #1e293b;
      border-color: #1e293b;
    }
    .btn-primary:disabled {
      opacity: 0.6;
      cursor: not-allowed;
    }
    .btn-sm {
      padding: 3px 8px;
      font-size: 11px;
    }
    .btn-danger-sm {
      padding: 3px 7px;
      font-size: 11px;
      border-color: #fca5a5;
      color: #b91c1c;
      background: #fff;
    }
    .btn-danger-sm:hover {
      background: #fee2e2;
    }

    .child-row {
      display: flex;
      gap: 8px;
      margin-bottom: 8px;
    }
    
    #child-orgs-container {
      max-height: 130px;
      overflow-y: auto;
      overflow-x: hidden;
      padding-right: 4px;
      margin-bottom: 6px;
    }

    .modules-list {
      max-height: 220px;
      overflow-y: auto;
      overflow-x: hidden;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      padding: 6px;
      background: #f8fafc;
    }
    .module-group-heading {
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      color: #475569;
      padding: 4px 6px;
      margin-top: 6px;
      background: #e2e8f0;
      border-radius: 4px;
    }
    .module-group-heading:first-child {
      margin-top: 0;
    }
    .module-item {
      display: flex;
      align-items: center;
      padding: 5px 6px;
      border-radius: 4px;
      cursor: pointer;
      user-select: none;
      transition: background 0.1s;
      font-size: 12px;
      gap: 8px;
      border-bottom: 1px solid #f1f5f9;
    }
    .module-item:hover {
      background: #f1f5f9;
    }
    .module-item input[type="checkbox"] {
      cursor: pointer;
      accent-color: #0f172a;
    }
    .module-name {
      font-weight: 500;
      color: #0f172a;
      flex: 1;
    }
    .module-tag {
      font-size: 10px;
      padding: 1px 5px;
      border-radius: 3px;
      font-weight: 600;
    }
    .tag-custom {
      background: #e0f2fe;
      color: #0369a1;
    }
    .tag-std {
      background: #f1f5f9;
      color: #64748b;
    }
    .module-field-count {
      font-size: 11px;
      color: #64748b;
    }
    .tag-has-fields {
      background: #dcfce7;
      color: #15803d;
      font-weight: 600;
      padding: 1px 5px;
      border-radius: 3px;
    }

    /* Minimalist Scrollbars */
    ::-webkit-scrollbar {
      width: 6px;
      height: 6px;
    }
    ::-webkit-scrollbar-track {
      background: transparent;
    }
    ::-webkit-scrollbar-thumb {
      background: #cbd5e1;
      border-radius: 3px;
    }
    .console-output::-webkit-scrollbar-thumb {
      background: #334155;
    }

    .status-box {
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      padding: 12px 16px;
      margin-bottom: 16px;
    }
    .status-header {
      display: flex;
      justify-content: space-between;
      font-size: 12px;
      font-weight: 600;
      color: #475569;
      margin-bottom: 6px;
    }
    .progress-bar-bg {
      height: 6px;
      background: #e2e8f0;
      border-radius: 4px;
      overflow: hidden;
    }
    .progress-bar-fill {
      height: 100%;
      width: 0%;
      background: #0f172a;
      transition: width 0.2s ease;
    }

    .stat-strip {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 10px;
      margin-bottom: 16px;
    }
    .stat-item {
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 6px;
      padding: 10px;
      text-align: center;
    }
    .stat-number {
      font-size: 18px;
      font-weight: 600;
      color: #0f172a;
    }
    .stat-caption {
      font-size: 11px;
      color: #64748b;
    }

    .console-panel {
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      padding: 16px;
      display: flex;
      flex-direction: column;
      height: 760px;
      max-height: 760px;
      box-sizing: border-box;
    }
    .console-output {
      flex: 1;
      background: #0f172a;
      color: #e2e8f0;
      border-radius: 6px;
      padding: 12px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 11px;
      line-height: 1.6;
      overflow-y: auto;
      overflow-x: hidden;
      word-break: break-word;
      height: 100%;
    }
    .log-row { margin-bottom: 2px; }
    .log-time { color: #64748b; }
    .log-action { color: #38bdf8; }
    .log-success { color: #4ade80; }
    .log-error { color: #f87171; font-weight: 600; }
    .log-warning { color: #facc15; }
  </style>
</head>
<body>
  <div class="wrapper">
    <header>
      <div>
        <h1>Multi-Org Replicator</h1>
      </div>
      <div class="header-btns">
        <button class="btn btn-sm" onclick="loadTestConfig()" style="font-weight: 600; background: #f1f5f9; border-color: #94a3b8;">Test</button>
        <button class="btn btn-sm" onclick="loadSavedConfig()">Load Config</button>
        <button class="btn btn-sm" onclick="saveCurrentConfig()">Save Config</button>
      </div>
    </header>

    <div class="grid">
      <!-- Left Config Area -->
      <div>
        <!-- Environment -->
        <div class="panel">
          <div class="panel-title">Environment</div>
          <div class="form-group">
            <label class="form-label">Service</label>
            <div class="radio-toggle">
              <label><input type="radio" name="srv" value="erp" onchange="setService('erp')"> Zoho ERP</label>
              <label><input type="radio" name="srv" value="books" onchange="setService('books')"> Zoho Books</label>
            </div>
          </div>
        </div>

        <!-- Master Org -->
        <div class="panel">
          <div class="panel-title">
            <span>Master Org</span>
            <span class="badge" id="master-csrf-badge">Auto-CSRF</span>
          </div>
          <div class="form-group">
            <label class="form-label">Master Org ID</label>
            <input type="text" class="input-text" id="master-org-id" placeholder="e.g. 128072965" onchange="if(this.value.trim() && document.getElementById('master-cookie').value.trim()) fetchMasterModules(false)">
          </div>
          <div class="form-group">
            <label class="form-label">Master Domain</label>
            <input type="text" class="input-text" id="master-domain" value="zoho.in" placeholder="e.g. zoho.in or localzoho.com">
          </div>
          <div class="form-group">
            <label class="form-label">Master Browser Session Cookie</label>
            <textarea id="master-cookie" rows="3" placeholder="Paste master cookie header string here..." oninput="autoDetectMasterCookie()"></textarea>
          </div>
          <div class="form-group" style="margin-bottom:0;">
            <label class="form-label">Master CSRF Token (Optional, auto-extracted)</label>
            <input type="text" class="input-text" id="master-csrf" placeholder="Leave empty to auto-extract from cookie">
          </div>
        </div>

        <!-- Modules to Replicate -->
        <div class="panel">
          <div class="panel-title">
            <span>Modules to Replicate</span>
            <span class="badge" id="modules-selected-badge">0 selected</span>
          </div>

          <div style="display: flex; gap: 6px; margin-bottom: 8px; align-items: center; justify-content: space-between; flex-wrap: wrap;">
            <div style="display: flex; gap: 4px;">
              <button type="button" class="btn btn-sm" onclick="fetchMasterModules(true)" id="btn-fetch-modules" style="font-weight:600;">Fetch Modules</button>
              <button type="button" class="btn btn-sm" onclick="toggleAllModules(true)">Select All</button>
              <button type="button" class="btn btn-sm" onclick="toggleAllModules(false)">Deselect All</button>
            </div>
            <input type="text" class="input-text" id="module-filter-input" placeholder="Search..." oninput="filterModulesList(this.value)" style="width: 100px; padding: 3px 6px; font-size: 11px;">
          </div>

          <div class="modules-list" id="modules-container">
            <div id="modules-placeholder" style="color: #64748b; font-size: 12px; text-align: center; padding: 20px 8px;">
              Click <b>Fetch Modules</b> or load config to inspect available modules in Master.
            </div>
          </div>
        </div>

        <!-- Child Orgs -->
        <div class="panel">
          <div class="panel-title">
            <span>Child Organizations</span>
            <span class="badge" id="child-csrf-badge">Auto-CSRF</span>
          </div>
          <div class="form-group">
            <label class="form-label">Child Domain</label>
            <input type="text" class="input-text" id="child-domain" placeholder="e.g. localzoho.com or zoho.in (leave empty to reuse master domain)">
          </div>
          <div class="form-group">
            <label class="form-label">Child Session Cookie (Applied to all children)</label>
            <textarea id="child-cookie" rows="3" placeholder="Paste child session cookie here (or leave blank to reuse master cookie)..." oninput="autoDetectChildCookie()"></textarea>
          </div>
          <div class="form-group">
            <label class="form-label">Child CSRF Token (Optional, auto-extracted)</label>
            <input type="text" class="input-text" id="child-csrf" placeholder="Leave empty to auto-extract from cookie">
          </div>
          <div class="form-group" style="margin-bottom: 0;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
              <label class="form-label" style="margin-bottom: 0;">Child Org IDs</label>
              <button class="btn btn-sm" onclick="addChildOrgRow()">+ Add ID</button>
            </div>
            <div id="child-orgs-container"></div>
            <div style="margin-top: 8px;">
              <input type="text" class="input-text" id="quick-child-input" placeholder="Quick paste comma-separated IDs (e.g. 128330714, 128077170)" onchange="parseQuickChildInput(this.value)">
            </div>
          </div>
        </div>

        <!-- Run Button -->
        <button class="btn btn-primary" style="width: 100%; padding: 11px;" id="btn-start" onclick="startReplication()">
          Start Replication
        </button>
      </div>

      <!-- Right Monitor Area -->
      <div style="display: flex; flex-direction: column; height: 100%;">
        <div class="stat-strip">
          <div class="stat-item">
            <div class="stat-number" id="stat-mod-created">0</div>
            <div class="stat-caption">Modules Created</div>
          </div>
          <div class="stat-item">
            <div class="stat-number" id="stat-fld-created">0</div>
            <div class="stat-caption">Fields Created</div>
          </div>
          <div class="stat-item">
            <div class="stat-number" id="stat-fld-updated">0</div>
            <div class="stat-caption">Fields Updated</div>
          </div>
          <div class="stat-item">
            <div class="stat-number" id="stat-lay-synced">0</div>
            <div class="stat-caption">Layouts Synced</div>
          </div>
        </div>

        <div class="status-box">
          <div class="status-header">
            <span id="status-label">Ready</span>
            <span id="progress-percent">0%</span>
          </div>
          <div class="progress-bar-bg">
            <div class="progress-bar-fill" id="progress-fill"></div>
          </div>
        </div>

        <div class="console-panel">
          <div class="panel-title" style="margin-bottom: 8px;">
            <span>Console Output</span>
            <button class="btn btn-sm" onclick="clearLogs()">Clear</button>
          </div>
          <div class="console-output" id="terminal-window">
            <div class="log-row"><span class="log-time">[00:00:00]</span> Ready for replication.</div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    let currentService = "";
    let pollInterval = null;
    let cachedDiscoveredModules = null;

    function setService(srv) {
      currentService = srv;
      const radios = document.getElementsByName("srv");
      radios.forEach(r => r.checked = (r.value === srv));
      autoDetectMasterCookie();
      autoDetectChildCookie();
    }

    function autoDetectMasterCookie() {
      const cookieStr = document.getElementById("master-cookie").value.trim();
      if (!cookieStr) return;

      const zidMatch = cookieStr.match(/zalb_zid=([^;]+)/);
      if (zidMatch && !document.getElementById("master-org-id").value) {
        document.getElementById("master-org-id").value = zidMatch[1];
      }

      const csrfKeys = ["zomcscook", "CSRF_TOKEN", "CT_CSRF_TOKEN", "zbcscook"];
      let foundCsrf = false;
      for (const k of csrfKeys) {
        if (cookieStr.includes(k + "=")) {
          foundCsrf = true;
          break;
        }
      }

      const badge = document.getElementById("master-csrf-badge");
      if (foundCsrf) {
        badge.className = "badge badge-success";
        badge.innerText = "CSRF Ready";
      } else {
        badge.className = "badge";
        badge.innerText = "Auto-CSRF";
      }
    }

    function autoDetectChildCookie() {
      const cookieStr = document.getElementById("child-cookie").value.trim();
      if (!cookieStr) return;

      const csrfKeys = ["zomcscook", "CSRF_TOKEN", "CT_CSRF_TOKEN", "zbcscook"];
      let foundCsrf = false;
      for (const k of csrfKeys) {
        if (cookieStr.includes(k + "=")) {
          foundCsrf = true;
          break;
        }
      }

      const badge = document.getElementById("child-csrf-badge");
      if (foundCsrf) {
        badge.className = "badge badge-success";
        badge.innerText = "CSRF Ready";
      } else {
        badge.className = "badge";
        badge.innerText = "Auto-CSRF";
      }
    }

    async function fetchMasterModules(showAlert = false) {
      const masterOrgId = document.getElementById("master-org-id").value.trim();
      const masterCookie = document.getElementById("master-cookie").value.trim();
      const masterDomain = document.getElementById("master-domain").value.trim() || "localzoho.com";
      const masterCsrf = document.getElementById("master-csrf").value.trim();
      const service = currentService || "erp";

      if (!masterOrgId || !masterCookie) {
        if (showAlert) {
          alert("Please enter Master Org ID and paste Master Session Cookie first.");
        }
        return;
      }

      const container = document.getElementById("modules-container");
      const btn = document.getElementById("btn-fetch-modules");
      if (btn) {
        btn.disabled = true;
        btn.innerText = "Fetching...";
      }

      container.innerHTML = `
        <div style="color: #64748b; font-size: 12px; text-align: center; padding: 20px 8px;">
          Scanning Master Org modules and custom fields...
        </div>
      `;

      try {
        const resp = await fetch("/api/discover-modules", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            service: service,
            master_domain: masterDomain,
            master_org_id: masterOrgId,
            master_cookie: masterCookie,
            master_csrf: masterCsrf
          })
        });

        const data = await resp.json();
        if (data.status === "success") {
          cachedDiscoveredModules = data;
          renderModulesList(data);
        } else {
          container.innerHTML = `
            <div style="color: #ef4444; font-size: 12px; text-align: center; padding: 16px 8px;">
              ${escapeHtml(data.message || "Failed to discover modules.")}
            </div>
          `;
        }
      } catch (err) {
        container.innerHTML = `
          <div style="color: #ef4444; font-size: 12px; text-align: center; padding: 16px 8px;">
            Error connecting to server: ${escapeHtml(String(err))}
          </div>
        `;
      } finally {
        if (btn) {
          btn.disabled = false;
          btn.innerText = "Refresh";
        }
      }
    }

    function renderModulesList(data) {
      const container = document.getElementById("modules-container");
      const customMods = data.custom_modules || [];
      const standardMods = data.standard_modules || [];

      if (customMods.length === 0 && standardMods.length === 0) {
        container.innerHTML = `<div style="color: #64748b; font-size: 12px; text-align: center; padding: 20px 8px;">No modules discovered in Master Org.</div>`;
        updateSelectedModulesCount();
        return;
      }

      let html = "";

      // Custom Modules section
      if (customMods.length > 0) {
        html += `<div class="module-group-heading">Custom Modules (${customMods.length})</div>`;
        customMods.forEach(cm => {
          const name = cm.name || cm.api_name;
          const api = cm.api_name || "";
          const fCount = cm.custom_fields_count || 0;
          html += `
            <label class="module-item" data-name="${escapeHtml(name.toLowerCase())}" data-api="${escapeHtml(api.toLowerCase())}">
              <input type="checkbox" class="mod-checkbox" data-type="custom" value="${escapeHtml(api)}" onchange="updateSelectedModulesCount()">
              <span class="module-name">${escapeHtml(name)}</span>
              <span class="module-tag tag-custom">Custom</span>
              <span class="module-field-count ${fCount > 0 ? 'tag-has-fields' : ''}">${fCount} field${fCount === 1 ? '' : 's'}</span>
            </label>
          `;
        });
      }

      // Standard Modules section
      if (standardMods.length > 0) {
        html += `<div class="module-group-heading">Standard Modules (${standardMods.length})</div>`;
        standardMods.forEach(sm => {
          const name = sm.name || sm.entity;
          const ent = sm.entity || "";
          const fCount = sm.custom_fields_count || 0;
          html += `
            <label class="module-item" data-name="${escapeHtml(name.toLowerCase())}" data-api="${escapeHtml(ent.toLowerCase())}">
              <input type="checkbox" class="mod-checkbox" data-type="standard" value="${escapeHtml(ent)}" onchange="updateSelectedModulesCount()">
              <span class="module-name">${escapeHtml(name)}</span>
              <span class="module-tag tag-std">Standard</span>
              <span class="module-field-count ${fCount > 0 ? 'tag-has-fields' : ''}">${fCount > 0 ? fCount + ' custom field' + (fCount === 1 ? '' : 's') : 'Default'}</span>
            </label>
          `;
        });
      }

      container.innerHTML = html;
      updateSelectedModulesCount();
    }

    function toggleAllModules(select) {
      const cbs = document.querySelectorAll(".mod-checkbox");
      cbs.forEach(cb => {
        const item = cb.closest(".module-item");
        if (!item || item.style.display !== "none") {
          cb.checked = select;
        }
      });
      updateSelectedModulesCount();
    }

    function updateSelectedModulesCount() {
      const checked = document.querySelectorAll(".mod-checkbox:checked");
      const badge = document.getElementById("modules-selected-badge");
      if (badge) {
        badge.innerText = `${checked.length} selected`;
        if (checked.length > 0) {
          badge.className = "badge badge-success";
        } else {
          badge.className = "badge";
        }
      }
    }

    function filterModulesList(query) {
      const q = (query || "").trim().toLowerCase();
      const items = document.querySelectorAll(".module-item");
      items.forEach(item => {
        const name = item.getAttribute("data-name") || "";
        const api = item.getAttribute("data-api") || "";
        if (!q || name.includes(q) || api.includes(q)) {
          item.style.display = "flex";
        } else {
          item.style.display = "none";
        }
      });
    }

    function addChildOrgRow(orgId = "") {
      const container = document.getElementById("child-orgs-container");
      const div = document.createElement("div");
      div.className = "child-row";
      div.innerHTML = `
        <input type="text" class="input-text child-org-id-input" value="${orgId}" placeholder="Child Org ID">
        <button class="btn btn-danger-sm" onclick="this.parentElement.remove()">Remove</button>
      `;
      container.appendChild(div);
    }

    function parseQuickChildInput(val) {
      if (!val.trim()) return;
      const ids = val.split(",").map(s => s.trim()).filter(Boolean);
      document.getElementById("child-orgs-container").innerHTML = "";
      ids.forEach(id => addChildOrgRow(id));
      document.getElementById("quick-child-input").value = "";
    }

    function getPayload() {
      const masterCookie = document.getElementById("master-cookie").value.trim();
      const masterCsrf = document.getElementById("master-csrf").value.trim();
      const masterDomain = document.getElementById("master-domain").value.trim();
      const childDomain = document.getElementById("child-domain").value.trim() || masterDomain;

      const childCookie = document.getElementById("child-cookie").value.trim() || masterCookie;
      const childCsrf = document.getElementById("child-csrf").value.trim() || masterCsrf;

      const childInputs = document.querySelectorAll(".child-org-id-input");
      const children = [];
      childInputs.forEach(inp => {
        const id = inp.value.trim();
        if (id) {
          children.push({ org_id: id, cookie: childCookie, csrf_token: childCsrf });
        }
      });

      // Gather selected modules if modules checklist is rendered
      let selectedCustom = undefined;
      let selectedStandard = undefined;
      if (cachedDiscoveredModules !== null) {
        selectedCustom = [];
        selectedStandard = [];
        const cbs = document.querySelectorAll(".mod-checkbox:checked");
        cbs.forEach(cb => {
          const t = cb.getAttribute("data-type");
          if (t === "custom") {
            selectedCustom.push(cb.value);
          } else if (t === "standard") {
            selectedStandard.push(cb.value);
          }
        });
      }

      return {
        service: currentService,
        master_domain: masterDomain,
        child_domain: childDomain,
        master_org_id: document.getElementById("master-org-id").value.trim(),
        master_cookie: masterCookie,
        master_csrf: masterCsrf,
        child_cookie: childCookie,
        child_csrf: childCsrf,
        children: children,
        selected_custom_modules: selectedCustom,
        selected_standard_modules: selectedStandard
      };
    }

    async function startReplication() {
      const payload = getPayload();
      if (!payload.service) { alert("Please select a Service (Zoho ERP or Zoho Books)."); return; }
      if (!payload.master_domain) { alert("Please enter the Master Domain."); return; }
      if (!payload.master_org_id) { alert("Please enter the Master Org ID."); return; }
      if (!payload.master_cookie) { alert("Please paste the Master Session Cookie."); return; }
      if (payload.children.length === 0) { alert("Please add at least one Child Org ID."); return; }

      // Validate module selection if modules were discovered
      if (cachedDiscoveredModules !== null) {
        const totalSelected = (payload.selected_custom_modules ? payload.selected_custom_modules.length : 0) + 
                              (payload.selected_standard_modules ? payload.selected_standard_modules.length : 0);
        if (totalSelected === 0) {
          alert("Please select at least one module to replicate.");
          return;
        }
      }

      document.getElementById("btn-start").disabled = true;
      document.getElementById("btn-start").innerText = "Running...";

      try {
        const resp = await fetch("/api/replicate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload)
        });
        const res = await resp.json();
        if (res.status === "started") {
          startPolling();
        } else {
          alert("Error: " + res.message);
          document.getElementById("btn-start").disabled = false;
          document.getElementById("btn-start").innerText = "Start Replication";
        }
      } catch (err) {
        alert("Connection error: " + err);
        document.getElementById("btn-start").disabled = false;
        document.getElementById("btn-start").innerText = "Start Replication";
      }
    }

    function startPolling() {
      if (pollInterval) clearInterval(pollInterval);
      pollInterval = setInterval(async () => {
        try {
          const resp = await fetch("/api/status");
          const data = await resp.json();

          document.getElementById("progress-percent").innerText = data.progress + "%";
          document.getElementById("progress-fill").style.width = data.progress + "%";
          document.getElementById("status-label").innerText = data.status_text;

          document.getElementById("stat-mod-created").innerText = data.stats.modules_created;
          document.getElementById("stat-fld-created").innerText = data.stats.fields_created;
          document.getElementById("stat-fld-updated").innerText = data.stats.fields_updated;
          document.getElementById("stat-lay-synced").innerText = data.stats.layouts_synced;

          renderLogs(data.logs);

          if (!data.is_running) {
            clearInterval(pollInterval);
            document.getElementById("btn-start").disabled = false;
            document.getElementById("btn-start").innerText = "Start Replication";
          }
        } catch (e) {
          console.error(e);
        }
      }, 500);
    }

    function renderLogs(logs) {
      const term = document.getElementById("terminal-window");
      term.innerHTML = logs.map(l => `
        <div class="log-row">
          <span class="log-time">[${l.time}]</span>
          <span class="log-${l.level}">${escapeHtml(l.msg)}</span>
        </div>
      `).join("");
      term.scrollTop = term.scrollHeight;
    }

    function clearLogs() {
      document.getElementById("terminal-window").innerHTML = "";
    }

    function escapeHtml(text) {
      return (text || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    async function loadTestConfig() {
      try {
        const resp = await fetch("/api/test");
        const cfg = await resp.json();
        if (cfg && (cfg.master_org_id || cfg.service || cfg.master_cookie || cfg.child_cookie || cfg.master_domain || cfg.cookie)) {
          if (cfg.service) setService(cfg.service);
          if (cfg.master_domain || cfg.domain) document.getElementById("master-domain").value = cfg.master_domain || cfg.domain;
          if (cfg.child_domain) document.getElementById("child-domain").value = cfg.child_domain;
          document.getElementById("master-org-id").value = cfg.master_org_id || "";
          document.getElementById("master-cookie").value = cfg.cookie || cfg.master_cookie || "";
          document.getElementById("master-csrf").value = cfg.csrf_token || cfg.master_csrf || "";
          document.getElementById("child-cookie").value = cfg.child_cookie || "";
          document.getElementById("child-csrf").value = cfg.child_csrf || "";
          
          document.getElementById("child-orgs-container").innerHTML = "";
          if (Array.isArray(cfg.child_org_ids)) {
            cfg.child_org_ids.forEach(id => addChildOrgRow(id));
          } else if (typeof cfg.child_org_ids === "string") {
            parseQuickChildInput(cfg.child_org_ids);
          }
          autoDetectMasterCookie();
          autoDetectChildCookie();

          // Auto-fetch Master Org modules after populating
          setTimeout(() => fetchMasterModules(false), 200);
        } else {
          alert("No test configuration found in test.json / test file. Please fill the file.");
        }
      } catch (e) {
        console.error(e);
        alert("Error loading test config: " + e);
      }
    }

    async function loadSavedConfig() {
      try {
        const resp = await fetch("/api/config");
        const cfg = await resp.json();
        if (cfg && (cfg.master_org_id || cfg.service)) {
          if (cfg.service) setService(cfg.service);
          if (cfg.master_domain || cfg.domain) document.getElementById("master-domain").value = cfg.master_domain || cfg.domain;
          if (cfg.child_domain) document.getElementById("child-domain").value = cfg.child_domain;
          document.getElementById("master-org-id").value = cfg.master_org_id || "";
          document.getElementById("master-cookie").value = cfg.cookie || cfg.master_cookie || "";
          document.getElementById("master-csrf").value = cfg.csrf_token || cfg.master_csrf || "";
          document.getElementById("child-cookie").value = cfg.child_cookie || "";
          document.getElementById("child-csrf").value = cfg.child_csrf || "";
          
          document.getElementById("child-orgs-container").innerHTML = "";
          if (Array.isArray(cfg.child_org_ids)) {
            cfg.child_org_ids.forEach(id => addChildOrgRow(id));
          }
          autoDetectMasterCookie();
          autoDetectChildCookie();

          // Auto-fetch Master Org modules after populating
          setTimeout(() => fetchMasterModules(false), 200);
        } else {
          alert("No saved configuration found.");
        }
      } catch (e) {
        console.error(e);
      }
    }

    async function saveCurrentConfig() {
      const payload = getPayload();
      const cfg = {
        service: payload.service,
        master_domain: payload.master_domain,
        child_domain: payload.child_domain,
        master_org_id: payload.master_org_id,
        master_cookie: payload.master_cookie,
        master_csrf: payload.master_csrf,
        child_cookie: document.getElementById("child-cookie").value.trim(),
        child_csrf: document.getElementById("child-csrf").value.trim(),
        child_org_ids: payload.children.map(c => c.org_id)
      };

      try {
        await fetch("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(cfg)
        });
        alert("Config saved successfully.");
      } catch (e) {
        alert("Error saving config: " + e);
      }
    }

    window.addEventListener("DOMContentLoaded", () => {
      loadTestConfig();
    });
  </script>
</body>
</html>
"""


class ReplicatorHTTPHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode("utf-8"))

        elif parsed.path == "/api/status":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            with job_lock:
                data = json.dumps(job_state)
            self.wfile.write(data.encode("utf-8"))

        elif parsed.path == "/api/config":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            cfg_data = {}
            if os.path.exists(CONFIG_FILE_PATH):
                try:
                    with open(CONFIG_FILE_PATH, "r", encoding="utf-8") as f:
                        cfg_data = json.load(f)
                except Exception:
                    pass
            self.wfile.write(json.dumps(cfg_data).encode("utf-8"))

        elif parsed.path == "/api/test":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            test_data = {}
            target_path = TEST_FILE_PATH_JSON if os.path.exists(TEST_FILE_PATH_JSON) else TEST_FILE_PATH_RAW
            if os.path.exists(target_path):
                try:
                    with open(target_path, "r", encoding="utf-8") as f:
                        test_data = json.load(f)
                except Exception as ex:
                    print(f"Error parsing test file: {ex}")
            
            # Fallback to .env if test file is empty
            if not test_data:
                load_env()
                test_data = {
                    "service": os.environ.get("SERVICE", "erp"),
                    "master_org_id": os.environ.get("MASTER_ORG_ID", ""),
                    "master_domain": os.environ.get("MASTER_DOMAIN", "localzoho.com"),
                    "master_cookie": os.environ.get("MASTER_COOKIE", ""),
                    "master_csrf": os.environ.get("MASTER_CSRF_TOKEN", ""),
                    "child_domain": os.environ.get("CHILD_DOMAIN", "localzoho.com"),
                    "child_cookie": os.environ.get("CHILD_COOKIE", ""),
                    "child_csrf": os.environ.get("CHILD_CSRF_TOKEN", ""),
                    "child_org_ids": [id.strip() for id in os.environ.get("CHILD_ORG_IDS", "").split(",") if id.strip()]
                }
            self.wfile.write(json.dumps(test_data).encode("utf-8"))

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")

        if parsed.path == "/api/replicate":
            try:
                payload = json.loads(body) if body else {}
                with job_lock:
                    if job_state["is_running"]:
                        self.send_response(400)
                        self.send_header("Content-Type", "application/json")
                        self.end_headers()
                        self.wfile.write(json.dumps({"status": "error", "message": "A replication task is already running."}).encode("utf-8"))
                        return

                t = threading.Thread(target=replication_worker, args=(payload,), daemon=True)
                t.start()

                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "started", "message": "Replication started."}).encode("utf-8"))

            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "error", "message": str(e)}).encode("utf-8"))

        elif parsed.path == "/api/config":
            try:
                payload = json.loads(body) if body else {}
                with open(CONFIG_FILE_PATH, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "saved"}).encode("utf-8"))
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "error", "message": str(e)}).encode("utf-8"))

        elif parsed.path == "/api/discover-modules":
            try:
                payload = json.loads(body) if body else {}
                service = (payload.get("service") or "").strip().lower() or "erp"
                master_domain = (payload.get("master_domain") or payload.get("domain") or "localzoho.com").strip()
                master_org = (payload.get("master_org_id") or "").strip()
                master_cookie = (payload.get("master_cookie") or "").strip()
                master_csrf = (payload.get("master_csrf") or "").strip()

                if not master_org or not master_cookie:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"status": "error", "message": "Master Org ID and Master Cookie are required to fetch modules."}).encode("utf-8"))
                    return

                res_data = discover_master_modules_summary(service, master_domain, master_org, master_cookie, master_csrf)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(res_data).encode("utf-8"))

            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "error", "message": str(e)}).encode("utf-8"))

        else:
            self.send_response(404)
            self.end_headers()


class ReusableHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        super().server_bind()


def run_server(port: int = 5050):
    server = ReusableHTTPServer(("0.0.0.0", port), ReplicatorHTTPHandler)
    print(f"\nReplicator Web UI running at http://localhost:{port}\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    port = 5050
    if len(sys.argv) > 1:
        try: port = int(sys.argv[1])
        except ValueError: pass
    run_server(port)
