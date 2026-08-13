import json
import os
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Helper to load .env if present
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

SERVICE = os.environ.get("SERVICE", "erp")
DOMAIN = os.environ.get("MASTER_DOMAIN", "localzoho.com")
USER_COOKIE = os.environ.get("MASTER_COOKIE", "")
CSRF_TOKEN = os.environ.get("MASTER_CSRF_TOKEN", "")

HEADERS = {
    "Cookie": USER_COOKIE,
    "X-ZCSRF-TOKEN": CSRF_TOKEN,
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Content-Type": "application/json;charset=UTF-8",
    "X-Requested-With": "XMLHttpRequest"
}

MASTER_ORG = os.environ.get("MASTER_ORG_ID", "128072965")
CHILD_ORG = (os.environ.get("CHILD_ORG_IDS", "128330714")).split(",")[0].strip()

# Inspect master field for test entity
fields_url = f"https://{SERVICE}.{DOMAIN}/api/v3/settings/fields"
r = requests.get(fields_url, headers=HEADERS, params={"organization_id": MASTER_ORG, "entity": "cm_module_test"}, verify=False)
print("Master fields for cm_module_test:")
print(json.dumps(r.json(), indent=2))