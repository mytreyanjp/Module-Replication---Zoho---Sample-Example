# Zoho Multi-Org Metadata Replicator

A robust Python engine & Web UI to replicate custom modules, custom fields, autonumbers, layout sections, picklist values, and formulas from a **Master Organization** across **Multiple Child Organizations** in **Zoho ERP** and **Zoho Books**.

---

## Features

- **Multi-Org Sync**: Replicate from 1 Master Org to $N$ Child Orgs simultaneously.
- **Custom Modules**: Automatically checks existence, creates missing custom modules, and maps child entity names.
- **Custom Fields & Subfields**: Syncs all field types (Text, Number, Picklist, Lookup, Checkbox, Formula, Autonumber, etc.).
- **Layout & Section Sync**: Automatically configures layouts, sections, rows, columns, and field positioning.
- **Dual Support**: Supports both **Zoho ERP** and **Zoho Books**.
- **Modern Minimalist Web UI**: Interactive real-time replication dashboard with progress tracking and console logs.
- **Auto-CSRF Detection**: Automatically parses `zalb_zid`, `zomcscook`, and `CT_CSRF_TOKEN` from session cookies.
- **Environment & Secrets Safety**: Built-in `.env` configuration support and `.gitignore` protection.

---

## Quick Start

### 1. Installation

Ensure Python 3.8+ is installed.

```bash
git clone https://github.com/mytreyanjp/Module-Replication---Zoho---Sample-Example.git
cd Module-Replication---Zoho---Sample-Example
pip install requests urllib3
```

### 2. Configure Environment

Copy `.env.example` to `.env` and fill in your session credentials or org details:

```bash
cp .env.example .env
```

### 3. Run the Web Dashboard

Start the local server:

```bash
python3 app.py 5050
```

Then open **`http://localhost:5050`** in your browser.

---

## File Structure

```
├── app.py                     # Web application server & interactive replication UI
├── custommodule-replicate.py  # Standalone CLI interactive replication tool
├── cmreplicate-cookie.py      # Cookie-based replication script
├── cmreplicate-oauth.py       # OAuth refresh token-based replication script
├── apicall.py                 # API inspection & debugging utility
├── .env.example               # Sanitized environment variable template
├── .gitignore                 # Excludes .env, configs, and temporary test files
└── README.md                  # Documentation
```

---

## License

MIT License
