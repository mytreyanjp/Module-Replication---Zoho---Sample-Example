# Zoho Unified Java Replicator Engine — Complete User Guide

The **Zoho Unified Java Replicator Engine** is a high-speed, thread-safe Java application designed to replicate metadata, reporting tags, units of measurement, locations, custom fields, submodule layouts, role permissions, and records from a **Master Zoho Org** to one or more **Child Zoho Orgs**.

---

## 1. Prerequisites & Installation

### Requirements:
- **Java JDK**: JDK 11, 17, 21 or higher installed (`javac` and `java` in your `PATH`).
- **Network Access**: Access to Zoho API endpoints (`*.zoho.in`, `*.zoho.com`, `*.localzoho.com`).

### Compilation & Launching:

1. Open your terminal and navigate to the project directory:
   ```bash
   cd /Users/mytreyan-25763/Documents/mytreyan/org-repl
   ```

2. Compile all Java modules inside `javaengine/`:
   ```bash
   javac javaengine/*.java
   ```

3. Launch the Main server:
   ```bash
   java javaengine.Main
   ```

4. The server will launch on port **5070** (with automatic fallback to `5060` or `5050` if port 5070 is occupied):
   ```text
   Zoho Unified Java Replicator engine running at http://localhost:5070/
   ```

5. Open your browser and go to:
   **`http://localhost:5070/`**

---

## 2. Web UI Inputs & Configuration Guide

When you open `http://localhost:5070/`, you will see the configuration dashboard:

### Top Configuration Panel:

| Field Label | Required | Description | Example Input |
| :--- | :--- | :--- | :--- |
| **Master Org ID** | Yes | The Organization ID of your Master Zoho Books / ERP instance. | `60082924681` |
| **Master Cookie** | Yes | Full HTTP Cookie header string copied from your browser session on Master Org. Must contain session tokens (`zalb_*`, `zomcscook`, `CSRF_TOKEN`, `__Secure-iamsdt`). | `BuildCookie_60082924681=1; zomcscook=...` |
| **Child Cookie** | Optional | Full HTTP Cookie header string for the Child Org session. Leave blank to reuse Master Cookie. | `zalb_a093c8f884=49b...; zomcscook=...` |
| **Child Org IDs** | Yes | Comma-separated list of target Child Organization IDs to receive replicated data. | `128330714` or `128330714, 987654321` |

---

## 3. Step-by-Step Execution Workflow

### Step 1: Discover Master Metadata
1. Fill in **Master Org ID**, **Master Cookie**, and **Child Org IDs**.
2. Click the **`Discover Master Metadata`** button.
3. The engine scans the Master Org for:
   - Reporting Tags & Options
   - Units of Measurement
   - Locations & Addresses
   - Fixed Assets
   - Custom Submodules for Purchase Orders, Sales Orders, Invoices, Bills, and Purchase Requests.
4. Once completed, module cards will populate with all discovered items and checkboxes.

### Step 2: Configure Replication Toggles
Each module card provides granular control options:
- **Module Toggle Checkbox**: Master toggle to enable/disable replication for that module category.
- **Sync Custom Fields Checkbox**: Syncs custom field definitions to the Child Org.
- **Sync Submodule Definitions Checkbox**: Creates submodule layouts and assigns role permissions in the Child Org.
- **Sync Records Checkbox**: Replicates records belonging to the selected submodules (**with automatic duplicate prevention**).
- **Item Checkboxes & Search Bar**: Use the search bar or *Select All* / *Deselect All* buttons to pick specific items to replicate.

### Step 3: Run Multi-Org Sync
1. Click the **`Start Replication`** button at the bottom of the Execution Console card.
2. The engine processes each Child Org sequentially:
   - Checks existing items in Child Org to prevent duplicates.
   - Creates missing custom fields, submodule layouts, and records.
3. The progress bar updates live from `0%` to `100%`.

---

## 4. Execution Console Controls & Indicators

- **`Stop Execution` Button**: Displays in red while a job is running. Click to immediately halt active loops cleanly.
- **`Clear Console` Button**: Clears the console log window.
- **Smart Auto-Scroll**: The console auto-scrolls down as new logs arrive. If you manually scroll up to inspect earlier logs, auto-scrolling pauses automatically until you scroll back to the bottom.

### Log Level Colors:
- **`[INFO]`** (Gray): General operational progress and skip notices.
- **`[SUCCESS]`** (Green): Successfully created/updated layouts, fields, or records.
- **`[WARNING]`** (Yellow): Mild warnings (e.g. submodule feature disabled in Child Org, or role permission skipped).
- **`[ERROR]`** (Red): Actionable failures (e.g. HTTP 401 cookie expired, or HTTP 400 invalid entity).
- **`[ACTION]`** (Blue): Active Child Org processing headers.

---

## 5. Troubleshooting Common Issues

### Issue 1: `HTTP 401 ReAuthentication needed`
- **Cause**: The Master or Child Cookie string has expired.
- **Solution**: Open Developer Tools (`F12`) in your browser on Zoho Books / ERP, go to the **Network** tab, inspect any request, copy the full `Cookie` request header, and paste it into the **Master Cookie** or **Child Cookie** field.

### Issue 2: `Submodule feature is disabled in Child Org`
- **Cause**: The Child Org has not enabled custom submodules.
- **Solution**: Open Child Org in browser $\rightarrow$ Go to **Settings ⚙️** $\rightarrow$ **Preferences** $\rightarrow$ **Sub-modules** $\rightarrow$ Toggle **Sub-modules** **ON**.

### Issue 3: `Multi-Org Sync Completed Successfully` without replicating
- **Cause**: No Child Org ID was specified, or Master Metadata was not discovered first.
- **Solution**: Ensure **Child Org IDs** is populated and click **`Discover Master Metadata`** before clicking **`Start Replication`**.
