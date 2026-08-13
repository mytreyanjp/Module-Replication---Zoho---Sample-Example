import copy
import json
import os
import re
import time
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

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


def get_auth_headers(config: dict, service: str = "erp") -> dict:
    """Builds standard HTTP headers for cookie and CSRF authentication."""
    cookie_str = (config.get("cookie") or "").strip()
    headers = {
        "Cookie": cookie_str,
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json;charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
    }

    csrf = (config.get("csrf_token") or "").strip()
    if not csrf:
        for k in ["zomcscook", "CSRF_TOKEN", "CT_CSRF_TOKEN", "zbcscook", "_zcsr_token"]:
            if f"{k}=" in cookie_str:
                match = re.search(rf"{k}=([^;]+)", cookie_str)
                if match:
                    val = match.group(1).strip()
                    prefix = "zomcsparam=" if (service == "erp" or k == "zomcscook") else "zbcsparam="
                    csrf = f"{prefix}{val}"
                    break

    if csrf:
        if "=" in csrf:
            headers["X-ZCSRF-TOKEN"] = csrf
        else:
            prefix = "zomcsparam=" if service == "erp" else "zbcsparam="
            headers["X-ZCSRF-TOKEN"] = f"{prefix}{csrf}"

    return headers


def get_master_custom_modules(headers_m: dict, org_id: str, endpoints: dict) -> list:
    """Fetches list of dynamic custom modules from Master Org."""
    params = {"organization_id": org_id}
    resp = requests.get(endpoints["modules"], headers=headers_m, params=params, verify=False)
    if resp.status_code != 200:
        print(f"  [Discovery Error] Status {resp.status_code} fetching modules: {resp.text[:120]}")
        return []
    data = resp.json()
    return data.get("modules") or data.get("custom_modules") or []


def ensure_child_module(master_module: dict, headers_c: dict, child_org_id: str, endpoints: dict) -> tuple:
    """Ensures custom module shell exists in Child Org, matching existing modules or creating them."""
    params = {"organization_id": child_org_id}

    master_api = (master_module.get("api_name") or "").strip().lower()
    master_name = (master_module.get("module_name") or "").strip().lower()
    master_plural = (master_module.get("plural_name") or "").strip().lower()

    # 1. Check if module already exists in Child Org
    resp = requests.get(endpoints["modules"], headers=headers_c, params=params, verify=False)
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
                print(f"  [Module] Custom Module '{master_module.get('module_name')}' exists in Child Org. (API Name: {cm.get('api_name')})")
                return str(cm.get("module_id")), cm.get("api_name")

    # 2. Derive exact module_name and plural_name
    singular_name = master_module.get("module_name") or master_module.get("singular_name")
    plural_name = master_module.get("plural_name") or singular_name

    clean_module = {
        "module_name": singular_name,
        "plural_name": plural_name
    }

    if master_module.get("description"):
        clean_module["description"] = master_module.get("description").strip()

    print(f"  [Module] Creating module '{singular_name}' (Plural: '{plural_name}') in Child Org...")

    # 3. Submit creation payload
    create_resp = requests.post(endpoints["modules"], headers=headers_c, params=params, json=clean_module, verify=False)
    if create_resp.status_code not in (200, 201) or create_resp.json().get("code") != 0:
        clean_module["module_name"] = singular_name.rstrip("s")
        create_resp = requests.post(endpoints["modules"], headers=headers_c, params=params, json=clean_module, verify=False)

    if create_resp.status_code not in (200, 201) or create_resp.json().get("code") != 0:
        raise Exception(f"Failed to create module '{singular_name}': {create_resp.text}")

    res_data = create_resp.json().get("data") or create_resp.json().get("custom_module") or create_resp.json().get("module") or create_resp.json()
    return str(res_data.get("module_id") or res_data.get("custom_module_id", "")), res_data.get("api_name")


def fetch_master_layout_meta(master_entity: str, headers_m: dict, master_org_id: str, endpoints: dict) -> dict:
    """Fetches master layout details and extracts field-level layout attributes (autonumber format, subforms, etc.)."""
    params = {"organization_id": master_org_id, "entity": master_entity}

    meta = {
        "fields": {},
        "table_sections": [],
        "raw_layout": {}
    }

    resp = requests.get(endpoints["layouts"], headers=headers_m, params=params, verify=False)
    if resp.status_code != 200 or not resp.json().get("layouts"):
        return meta

    layout_id = resp.json()["layouts"][0].get("layout_id")
    detail_resp = requests.get(f"{endpoints['layouts']}/{layout_id}", headers=headers_m, params=params, verify=False)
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
                if fid:
                    meta["fields"][fid] = t_fld
                if fname:
                    meta["fields"][fname] = t_fld
                if flbl:
                    meta["fields"][flbl] = t_fld

        for col in sec.get("columns", []):
            for f in col:
                if isinstance(f, dict):
                    fid = str(f.get("customfield_id") or f.get("field_id", ""))
                    fname = (f.get("field_name") or f.get("api_name") or "").strip().lower()
                    flbl = (f.get("label") or f.get("field_name_formatted") or "").strip().lower()
                    if fid:
                        meta["fields"][fid] = f
                    if fname:
                        meta["fields"][fname] = f
                    if flbl:
                        meta["fields"][flbl] = f

    return meta


def build_strict_create_payload(field_dict: dict, child_entity: str, layout_meta: dict) -> dict:
    """Builds clean, type-aware POST payload matching the server's expected JSON structure."""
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

    if field_dict.get("help_text"):
        payload["help_text"] = field_dict["help_text"]
    if field_dict.get("is_mandatory") is not None:
        payload["is_mandatory"] = field_dict["is_mandatory"]

    # 1. Auto-Generate Number Handling
    if dt == "autonumber":
        prefix = f_meta.get("autonumber_prefix") or field_dict.get("autonumber_prefix") or ""
        start = f_meta.get("autonumber_start") or field_dict.get("autonumber_start") or f_meta.get("field_preferences", {}).get("autonumber_start")
        suffix = f_meta.get("autonumber_suffix") or field_dict.get("autonumber_suffix") or ""

        if not start:
            val = str(field_dict.get("value") or f_meta.get("value") or "")
            match = re.search(r"(\d+)$", val)
            if match:
                start = match.group(1)
                if not prefix:
                    prefix = val[:match.start()]
            else:
                start = "0001"

        payload["autonumber_prefix"] = str(prefix)
        payload["autonumber_start"] = str(start)
        payload["autonumber_suffix"] = str(suffix)

    # 2. Dropdown / Multi-Select Handling
    elif dt in ("dropdown", "multiselect"):
        for k in ["customfield_values", "values", "options"]:
            if field_dict.get(k):
                payload[k] = field_dict[k]
                break

    # 3. Attachment / Image Handling
    elif dt in ("attachment", "image"):
        payload["show_on_pdf"] = field_dict.get("show_on_pdf", False)

    # 4. Decimal / Percent Handling
    elif dt in ("decimal", "percent"):
        prec = field_dict.get("decimal_places") or field_dict.get("decimal_precision") or f_meta.get("field_preferences", {}).get("decimal_precision")
        if prec is not None:
            payload["decimal_places"] = prec

    # 5. Checkbox / Boolean Handling
    elif dt in ("check_box", "boolean"):
        if "default_value" in field_dict:
            payload["default_value"] = field_dict["default_value"]

    return payload


def build_strict_update_payload(field_dict: dict, child_entity: str, layout_meta: dict) -> dict:
    """Builds clean PUT payload for updating existing custom fields."""
    lbl = field_dict.get("field_name_formatted") or field_dict.get("label") or field_dict.get("field_name")
    dt = field_dict.get("data_type", "string")

    fid = str(field_dict.get("field_id") or field_dict.get("customfield_id", ""))
    fname = (field_dict.get("field_name") or field_dict.get("api_name") or "").strip().lower()
    flbl = (lbl or "").strip().lower()
    f_meta = layout_meta.get("fields", {}).get(fid) or layout_meta.get("fields", {}).get(fname) or layout_meta.get("fields", {}).get(flbl) or {}

    payload = {
        "label": str(lbl),
        "show_on_pdf": field_dict.get("show_on_pdf", True),
    }

    if dt in ("attachment", "image"):
        payload["show_on_pdf"] = False

    if field_dict.get("help_text"):
        payload["help_text"] = field_dict["help_text"]
    if field_dict.get("is_mandatory") is not None:
        payload["is_mandatory"] = field_dict["is_mandatory"]

    if dt == "autonumber":
        prefix = f_meta.get("autonumber_prefix") or field_dict.get("autonumber_prefix") or ""
        start = f_meta.get("autonumber_start") or field_dict.get("autonumber_start") or f_meta.get("field_preferences", {}).get("autonumber_start")
        suffix = f_meta.get("autonumber_suffix") or field_dict.get("autonumber_suffix") or ""

        if not start:
            val = str(field_dict.get("value") or f_meta.get("value") or "")
            match = re.search(r"(\d+)$", val)
            if match:
                start = match.group(1)
                if not prefix:
                    prefix = val[:match.start()]
            else:
                start = "0001"

        payload["autonumber_prefix"] = str(prefix)
        payload["autonumber_start"] = str(start)
        payload["autonumber_suffix"] = str(suffix)

    for k in ["customfield_values", "values", "options"]:
        if field_dict.get(k):
            payload[k] = field_dict[k]
            break

    return payload


def sync_fields_and_build_map(master_entity: str, child_entity: str, headers_m: dict, headers_c: dict, master_org_id: str, child_org_id: str, layout_meta: dict, endpoints: dict, is_custom_module: bool = True) -> tuple:
    """Creates/Updates custom fields in Child Org and maps Master Field IDs to Child Field IDs."""
    field_id_map = {}
    table_id_map = {}

    params_m = {"organization_id": master_org_id, "entity": master_entity}
    params_c = {"organization_id": child_org_id, "entity": child_entity}

    m_resp = requests.get(endpoints["fields"], headers=headers_m, params=params_m, verify=False)
    if m_resp.status_code != 200:
        return field_id_map, table_id_map

    master_fields = m_resp.json().get("customfields") or m_resp.json().get("fields") or []

    custom_only_fields = []
    for mf in master_fields:
        is_cf = mf.get("is_custom_field", False)
        fname = (mf.get("field_name") or mf.get("api_name") or "").strip().lower()

        if is_custom_module:
            if fname == "record_name" and not is_cf:
                continue
            custom_only_fields.append(mf)
        else:
            if is_cf or fname.startswith("cf_") or mf.get("customfield_id"):
                custom_only_fields.append(mf)

    if not custom_only_fields:
        print(f"  [Fields] No user-defined custom fields in Master Org for '{master_entity}'.")
        return field_id_map, table_id_map

    print(f"  [Fields] Found {len(custom_only_fields)} custom field(s) in Master Org for entity '{master_entity}'.")

    c_resp = requests.get(endpoints["fields"], headers=headers_c, params=params_c, verify=False)
    child_fields = (c_resp.json().get("customfields") or c_resp.json().get("fields") or []) if c_resp.status_code == 200 else []

    child_field_lookup = {}
    for cf in child_fields:
        lbl = (cf.get("field_name_formatted") or cf.get("label") or "").strip().lower()
        fname = (cf.get("field_name") or cf.get("api_name") or "").strip().lower()
        if lbl:
            child_field_lookup[lbl] = cf
        if fname:
            child_field_lookup[fname] = cf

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
                print(f"  [Field] Found existing table subform '{label}' in Child Org (ID: {child_field_id}).")
                continue

            put_url = f"{endpoints['fields']}/{child_field_id}"
            clean_upd = build_strict_update_payload(m_field, child_entity, layout_meta)

            print(f"  [Field] Updating field '{label}' in Child Org...")
            put_res = requests.put(put_url, headers=headers_c, params={"organization_id": child_org_id}, json=clean_upd, verify=False)

            if put_res.status_code not in (200, 201) or put_res.json().get("code") != 0:
                print(f"  [Field Note] Update response for '{label}': {put_res.text}")
        else:
            if data_type == "table":
                print(f"  [Field] Registering table subform '{label}' for layout synchronization...")
                continue

            print(f"  [Field] Creating field '{label}' (type: {data_type}) in Child Org...")
            clean_crt = build_strict_create_payload(m_field, child_entity, layout_meta)

            post_res = requests.post(endpoints["fields"], headers=headers_c, params={"organization_id": child_org_id}, json=clean_crt, verify=False)

            if post_res.status_code in (200, 201) and post_res.json().get("code") == 0:
                res_json = post_res.json()
                res_data = res_json.get("data") or res_json.get("customfield") or res_json.get("field") or res_json
                new_child_id = str(res_data.get("customfield_id") or res_data.get("field_id", ""))

                if new_child_id and master_id:
                    field_id_map[master_id] = new_child_id
                print(f"  [Field] Successfully created '{label}'.")
            else:
                min_payload = {"label": str(label), "data_type": data_type, "entity": child_entity, "show_on_pdf": clean_crt.get("show_on_pdf", True)}
                if data_type in ("dropdown", "multiselect") and clean_crt.get("customfield_values"):
                    min_payload["customfield_values"] = clean_crt["customfield_values"]
                if data_type == "autonumber":
                    for k in ["autonumber_prefix", "autonumber_start", "autonumber_suffix"]:
                        if clean_crt.get(k): min_payload[k] = clean_crt[k]

                retry_res = requests.post(endpoints["fields"], headers=headers_c, params={"organization_id": child_org_id}, json=min_payload, verify=False)
                if retry_res.status_code in (200, 201) and retry_res.json().get("code") == 0:
                    r_data = retry_res.json().get("data") or retry_res.json().get("customfield") or retry_res.json().get("field") or retry_res.json()
                    new_child_id = str(r_data.get("customfield_id") or r_data.get("field_id", ""))
                    if new_child_id and master_id:
                        field_id_map[master_id] = new_child_id
                    print(f"  [Field] Successfully created '{label}'.")
                else:
                    print(f"  [Field Error] Failed to create '{label}': {post_res.text}")

    # Synchronize sub-fields for any Subform / Table entities
    for t_sec in layout_meta.get("table_sections", []):
        t_details = t_sec.get("table_details", {})
        sub_entity = t_details.get("table_module_name")
        if sub_entity:
            sub_m_resp = requests.get(endpoints["fields"], headers=headers_m, params={"organization_id": master_org_id, "entity": sub_entity}, verify=False)
            if sub_m_resp.status_code == 200:
                sub_master_fields = sub_m_resp.json().get("fields") or sub_m_resp.json().get("customfields") or []
                sub_c_resp = requests.get(endpoints["fields"], headers=headers_c, params={"organization_id": child_org_id, "entity": sub_entity}, verify=False)
                sub_child_fields = (sub_c_resp.json().get("fields") or sub_c_resp.json().get("customfields") or []) if sub_c_resp.status_code == 200 else []

                sub_lookup = {}
                for scf in sub_child_fields:
                    slbl = (scf.get("field_name_formatted") or scf.get("label") or "").strip().lower()
                    sfname = (scf.get("field_name") or scf.get("api_name") or "").strip().lower()
                    if slbl:
                        sub_lookup[slbl] = scf
                    if sfname:
                        sub_lookup[sfname] = scf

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
                        sub_post = requests.post(endpoints["fields"], headers=headers_c, params={"organization_id": child_org_id}, json=clean_sub_crt, verify=False)
                        if sub_post.status_code in (200, 201) and sub_post.json().get("code") == 0:
                            s_res_data = sub_post.json().get("data") or sub_post.json().get("customfield") or sub_post.json().get("field") or sub_post.json()
                            s_new_id = str(s_res_data.get("customfield_id") or s_res_data.get("field_id", ""))
                            if s_new_id and sm_id:
                                field_id_map[sm_id] = s_new_id

    return field_id_map, table_id_map


def remap_and_sync_layout(master_entity: str, child_entity: str, headers_m: dict, headers_c: dict, master_org_id: str, child_org_id: str, field_id_map: dict, master_layout: dict, endpoints: dict):
    """Synchronizes page layout sections, multi-column positions, and creates table subforms seamlessly."""
    params_c = {"organization_id": child_org_id, "entity": child_entity}

    c_resp = requests.get(endpoints["layouts"], headers=headers_c, params=params_c, verify=False)
    if c_resp.status_code != 200 or not c_resp.json().get("layouts"):
        return
    child_layout_id = c_resp.json()["layouts"][0].get("layout_id")

    c_detail_resp = requests.get(f"{endpoints['layouts']}/{child_layout_id}", headers=headers_c, params=params_c, verify=False)
    if c_detail_resp.status_code != 200:
        return
    child_layout = c_detail_resp.json().get("layout", {})

    c_fields_resp = requests.get(endpoints["fields"], headers=headers_c, params=params_c, verify=False)
    child_all_fields = (c_fields_resp.json().get("fields") or c_fields_resp.json().get("customfields") or []) if c_fields_resp.status_code == 200 else []

    child_field_by_id = {}
    child_field_by_name = {}
    child_field_by_label = {}
    child_default_field = None

    for f in child_all_fields:
        cid = str(f.get("customfield_id") or f.get("field_id", ""))
        fname = (f.get("field_name") or f.get("api_name") or "").strip().lower()
        lbl = (f.get("label") or f.get("field_name_formatted") or "").strip().lower()

        if cid:
            child_field_by_id[cid] = f
        if fname:
            child_field_by_name[fname] = f
        if lbl:
            child_field_by_label[lbl] = f

        if fname == "record_name" or f.get("field_preferences", {}).get("is_default_field"):
            child_default_field = copy.deepcopy(f)

    child_sec_by_name = {}
    child_existing_tables = {}
    for cs in child_layout.get("sections", []):
        s_name = (cs.get("name") or "").strip().lower()
        s_type = cs.get("type", "section")
        if s_name:
            child_sec_by_name[(s_name, s_type)] = cs

        if s_type == "table":
            t_det = cs.get("table_details", {})
            t_lbl = (t_det.get("label") or cs.get("name") or "").strip().lower()
            t_fname = (t_det.get("field_name") or "").strip().lower()
            if t_lbl:
                child_existing_tables[t_lbl] = cs
            if t_fname:
                child_existing_tables[t_fname] = cs
            for tf in t_det.get("table_fields", []):
                t_cid = str(tf.get("customfield_id") or tf.get("field_id", ""))
                t_fname = (tf.get("field_name") or tf.get("api_name") or "").strip().lower()
                t_lbl = (tf.get("label") or tf.get("field_name_formatted") or "").strip().lower()
                if t_cid:
                    child_field_by_id[t_cid] = tf
                if t_fname:
                    child_field_by_name[t_fname] = tf
                if t_lbl:
                    child_field_by_label[t_lbl] = tf

        for col in cs.get("columns", []):
            if isinstance(col, list):
                for f in col:
                    if isinstance(f, dict):
                        cid = str(f.get("customfield_id") or f.get("field_id", ""))
                        fname = (f.get("field_name") or f.get("api_name") or "").strip().lower()
                        lbl = (f.get("label") or f.get("field_name_formatted") or "").strip().lower()
                        if cid and cid not in child_field_by_id:
                            child_field_by_id[cid] = f
                        if fname and fname not in child_field_by_name:
                            child_field_by_name[fname] = f
                        if lbl and lbl not in child_field_by_label:
                            child_field_by_label[lbl] = f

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
            if c_sec_id:
                table_sec["section_id"] = c_sec_id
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
            if c_t_cid:
                upd_table_item["customfield_id"] = c_t_cid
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
        if matched_c_sec:
            clean_sec["section_id"] = matched_c_sec.get("section_id")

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
                            if c_id_val:
                                new_col.append({"field_id": c_id_val})

                            if (c_field_obj.get("field_name") or "").strip().lower() == "record_name":
                                record_name_placed = True

            new_columns.append(new_col)

        if s_idx == 0 and not record_name_placed and child_default_field:
            c_id_val = str(child_default_field.get("field_id") or child_default_field.get("customfield_id", ""))
            if c_id_val:
                if not new_columns:
                    new_columns = [[], []]
                elif len(new_columns) == 1:
                    new_columns.append([])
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
    if update_fields:
        clean_payload["update_fields"] = update_fields

    print(f"  [Layout] Syncing layout sections & positioning for entity '{child_entity}'...")
    put_url = f"{endpoints['layouts']}/{child_layout_id}"
    res = requests.put(put_url, headers=headers_c, params=params_c, json=clean_payload, verify=False)

    if res.status_code == 200 and res.json().get("code") == 0:
        print(f"  [Layout] Successfully updated layout for '{child_entity}'.")
    else:
        print(f"  [Layout Note] {res.text}")


def prompt_user_configuration() -> tuple:
    """Prompts the user interactively for service, domain, Master Org and N Child Orgs."""
    print("==================================================")
    print("    ZOHO METADATA REPLICATION ENGINE (INTERACTIVE)")
    print("==================================================")

    # 1. Service & Domain
    srv_input = input("Enter Service [erp / books] (default: erp): ").strip().lower()
    service = srv_input if srv_input in ("books", "erp") else "erp"

    dom_input = input("Enter Domain (default: localzoho.com): ").strip()
    domain = dom_input if dom_input else "localzoho.com"

    # 2. Master Org Configuration
    print("\n--------------------------------------------------")
    print(" [1] MASTER ORG CREDENTIALS")
    print("--------------------------------------------------")
    m_org_id = input("Enter Master Org ID: ").strip()
    while not m_org_id:
        m_org_id = input("Master Org ID is required. Please enter Master Org ID: ").strip()

    m_cookie = input("Enter Master Cookie: ").strip()
    while not m_cookie:
        m_cookie = input("Master Cookie is required. Please enter Master Cookie: ").strip()

    m_csrf = input("Enter Master CSRF Token (or press Enter to parse from cookie): ").strip()

    master_config = {
        "org_id": m_org_id,
        "cookie": m_cookie,
        "csrf_token": m_csrf
    }

    # 3. Number of Children
    print("\n--------------------------------------------------")
    print(" [2] TARGET CHILD ORGS")
    print("--------------------------------------------------")
    while True:
        try:
            n_val = input("Enter number of children to replicate (N): ").strip()
            n_children = int(n_val)
            if n_children > 0:
                break
            print("Please enter a number greater than 0.")
        except ValueError:
            print("Invalid input. Please enter a valid integer.")

    children_configs = []
    for i in range(1, n_children + 1):
        print(f"\n--- [Child Org {i} of {n_children}] ---")
        c_org = input(f"Enter Child {i} Org ID: ").strip()
        while not c_org:
            c_org = input(f"Child {i} Org ID is required. Enter Org ID: ").strip()

        c_cookie = input(f"Enter Child {i} Cookie (press Enter to reuse Master Cookie): ").strip()
        if not c_cookie:
            c_cookie = m_cookie

        c_csrf = input(f"Enter Child {i} CSRF Token (press Enter to reuse Master CSRF / parse from cookie): ").strip()
        if not c_csrf:
            c_csrf = m_csrf

        children_configs.append({
            "org_id": c_org,
            "cookie": c_cookie,
            "csrf_token": c_csrf
        })

    return service, domain, master_config, children_configs


def run_replication():
    # Gather interactive runtime configuration
    service, domain, master_config, children_configs = prompt_user_configuration()

    base_api_url = f"https://{service}.{domain}/api/v3"
    endpoints = {
        "modules": f"{base_api_url}/settings/modules",
        "fields": f"{base_api_url}/settings/fields",
        "layouts": f"{base_api_url}/settings/layouts",
    }

    print(f"\n=== Starting Universal Replication (Service: {service.upper()}, Domain: {domain}) ===")
    print("1. Preparing Master Session Headers...")
    headers_m = get_auth_headers(master_config, service=service)

    # Discover Master Custom Modules
    print(f"\n2. Discovering Custom Modules from Master Org ({master_config['org_id']})...")
    custom_modules = get_master_custom_modules(headers_m, master_config["org_id"], endpoints)
    print(f"Found {len(custom_modules)} custom module(s) in Master Org.")

    # Loop through each target Child Org
    total_children = len(children_configs)
    for idx, child_config in enumerate(children_configs, start=1):
        child_org_id = child_config["org_id"]
        print("\n" + "=" * 60)
        print(f" REPLICATING TO CHILD ORG {child_org_id} ({idx}/{total_children})")
        print("=" * 60)

        headers_c = get_auth_headers(child_config, service=service)

        # ----------------------------------------------------
        # PHASE A: DYNAMIC CUSTOM MODULES (cm_*)
        # ----------------------------------------------------
        for module in custom_modules:
            master_module_name = module.get("module_name")
            master_api_name = module.get("api_name")
            print(f"\n>>> [Custom Module] {master_module_name} ({master_api_name})")

            # 1. Ensure Module Shell Exists
            child_module_id, child_api_name = ensure_child_module(module, headers_c, child_org_id, endpoints)

            # 2. Extract Master Layout Metadata
            layout_meta = fetch_master_layout_meta(master_api_name, headers_m, master_config["org_id"], endpoints)

            # 3. Synchronize Fields & Build ID Mapping
            field_map, _ = sync_fields_and_build_map(master_api_name, child_api_name, headers_m, headers_c, master_config["org_id"], child_org_id, layout_meta, endpoints, is_custom_module=True)

            # 4. Reconstruct & Synchronize Layout
            remap_and_sync_layout(master_api_name, child_api_name, headers_m, headers_c, master_config["org_id"], child_org_id, field_map, layout_meta.get("raw_layout", {}), endpoints)

            time.sleep(0.4)

        # ----------------------------------------------------
        # PHASE B: STANDARD DEFAULT MODULES
        # ----------------------------------------------------
        print("\n>>> Processing Standard Default Modules & Line Items...")
        for sm in STANDARD_MODULES:
            sm_name = sm["name"]
            sm_entity = sm["entity"]
            line_item_ent = sm.get("line_item_entity")

            print(f"\n--- [Standard Module] {sm_name} ({sm_entity}) ---")

            # 1. Extract Master Layout Metadata (if available)
            layout_meta = fetch_master_layout_meta(sm_entity, headers_m, master_config["org_id"], endpoints)

            # 2. Synchronize Header Custom Fields
            field_map, _ = sync_fields_and_build_map(sm_entity, sm_entity, headers_m, headers_c, master_config["org_id"], child_org_id, layout_meta, endpoints, is_custom_module=False)

            # 3. Synchronize Line-Item Custom Fields (if entity has line items)
            if line_item_ent:
                sync_fields_and_build_map(line_item_ent, line_item_ent, headers_m, headers_c, master_config["org_id"], child_org_id, layout_meta, endpoints, is_custom_module=False)

            # 4. Synchronize Layout (if layouts are supported on this standard module)
            if layout_meta.get("raw_layout"):
                remap_and_sync_layout(sm_entity, sm_entity, headers_m, headers_c, master_config["org_id"], child_org_id, field_map, layout_meta.get("raw_layout", {}), endpoints)

            time.sleep(0.2)

        print(f"\n[✓] Finished replication for Child Org {child_org_id}.")

    print("\n==================================================")
    print(f" ALL {total_children} CHILD ORG(S) REPLICATED SUCCESSFULLY!")
    print("==================================================")


if __name__ == "__main__":
    run_replication()