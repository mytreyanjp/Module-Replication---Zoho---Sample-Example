package javaengine;

public class UiTemplate {

    public static final String UI_TEMPLATE = """
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Zoho Master Organization Replicator (Java Engine)</title>
            <style>
                :root {
                    --bg: #090c10;
                    --card: #161b22;
                    --border: #30363d;
                    --text: #f0f6fc;
                    --sub: #8b949e;
                    --btn-bg: #21262d;
                    --btn-border: #363b42;
                    --btn-hover: #30363d;
                    --danger: #da3633;
                    --danger-hover: #b62324;
                }
                body { margin:0; padding:24px; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); }
                .container { max-width:1400px; margin:auto; display:flex; flex-direction:column; gap:20px; }
                .grid { display:grid; grid-template-columns:1fr 1fr; gap:20px; }
                .card { background:var(--card); border:1px solid var(--border); border-radius:8px; padding:20px; }
                label { display:block; font-size:0.82rem; color:var(--sub); margin-bottom:6px; font-weight:600; }
                input, textarea, select { width:100%; background:#0d1117; border:1px solid var(--border); color:#fff; padding:10px; border-radius:6px; box-sizing:border-box; margin-bottom:14px; font-size:0.88rem; }
                input:focus, textarea:focus, select:focus { outline:none; border-color:var(--sub); }
                button { background:var(--btn-bg); color:var(--text); border:1px solid var(--btn-border); padding:10px 16px; border-radius:6px; cursor:pointer; font-weight:600; font-size:0.88rem; transition:background 0.15s; }
                button:hover { background:var(--btn-hover); }
                .btn-danger { background:var(--danger); border-color:var(--danger); color:#fff; }
                .btn-danger:hover { background:var(--danger-hover); border-color:var(--danger-hover); }
                .top-btn { background:var(--btn-bg); border:1px solid var(--btn-border); color:var(--text); padding:6px 12px; font-size:0.78rem; border-radius:6px; cursor:pointer; }
                .top-btn:hover { background:var(--btn-hover); }
                .console { background:#0d1117; border:1px solid var(--border); border-radius:6px; height:410px; overflow-y:auto; padding:14px; font-family:monospace; font-size:12px; line-height:1.6; }
                .log-info { color:#c9d1d9; }
                .log-success { color:#f0f6fc; font-weight:500; }
                .log-warning { color:#d29922; }
                .log-error { color:#f85149; font-weight:600; }
                .log-action { color:#c9d1d9; font-weight:600; }
                .progress { background:#21262d; border-radius:4px; height:8px; width:100%; overflow:hidden; margin-bottom:14px; }
                .fill { background:#8b949e; height:100%; width:0%; transition:width 0.3s; }
                
                .item-list-box { background:var(--card); border:1px solid var(--border); border-radius:8px; padding:18px; margin-bottom:18px; transition:opacity 0.2s; }
                .item-list-box.disabled-card { opacity:0.45; }
                .item-list-box h3 { margin-top:0; margin-bottom:12px; display:flex; justify-content:space-between; align-items:center; }
                
                /* Option toggles bar layout */
                .module-opts-bar { display:flex; flex-wrap:wrap; gap:20px; align-items:center; background:#0d1117; border:1px solid var(--border); border-radius:6px; padding:10px 14px; margin-top:10px; margin-bottom:14px; }
                .opt-toggle { display:inline-flex; align-items:center; gap:8px; font-size:0.84rem; color:var(--text); cursor:pointer; user-select:none; }
                .opt-toggle input[type="checkbox"] { width:16px; height:16px; margin:0; cursor:pointer; }
                
                .checkbox-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(280px, 1fr)); gap:10px; max-height:220px; overflow-y:auto; margin-top:10px; padding-right:6px; }
                .card-search-input { width:100%; margin-top:4px; margin-bottom:10px; }

                /* Modal Overlay */
                .modal-overlay { display:none; position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.8); z-index:1000; justify-content:center; align-items:center; backdrop-filter:blur(4px); }
                .modal-content { background:var(--card); border:1px solid var(--border); border-radius:10px; width:90%; max-width:900px; max-height:85vh; display:flex; flex-direction:column; overflow:hidden; box-shadow:0 16px 40px rgba(0,0,0,0.8); }
                .modal-header { padding:16px 20px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; background:#0d1117; }
                .modal-body { padding:20px; overflow-y:auto; font-size:0.85rem; }
                .field-table { width:100%; border-collapse:collapse; margin-top:10px; }
                .field-table th, .field-table td { padding:10px 12px; text-align:left; border-bottom:1px solid var(--border); }
                .field-table th { background:#0d1117; color:var(--sub); font-weight:600; font-size:0.78rem; text-transform:uppercase; }
                .badge { padding:2px 8px; border-radius:12px; font-size:0.72rem; font-weight:600; display:inline-block; }
                .badge-custom { background:#21262d; color:#f0f6fc; border:1px solid #363b42; }
                .badge-standard { background:#161b22; color:#8b949e; border:1px solid #30363d; }
                .badge-mandatory { background:#da363322; color:#f85149; border:1px solid #da363344; }
                .badge-optional { background:#21262d; color:#8b949e; border:1px solid #30363d; }
            </style>
        </head>
        <body>
            <div class="container">
                <header style="display:flex; justify-content:space-between; align-items:center;">
                    <h2>Zoho Master Organization Replicator (Java Engine)</h2>
                    <span id="status" style="color:var(--sub); font-weight:600;">Ready</span>
                </header>

                <div class="grid">
                    <div class="card">
                        <h3>Configuration</h3>
                        <label>Service</label>
                        <select id="service"><option value="erp">Zoho ERP</option><option value="books">Zoho Books</option></select>
                        <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
                            <div><label>Master Domain</label><input type="text" id="mDomain" value="zoho.in"></div>
                            <div><label>Child Domain</label><input type="text" id="cDomain" placeholder="localzoho.com"></div>
                        </div>
                        <label>Master Org ID</label><input type="text" id="mOrg" value="">
                        <label>Master Cookie</label><textarea id="mCookie" rows="2" placeholder="BuildCookie_..."></textarea>
                        <label>Child Cookie</label><textarea id="cCookie" rows="2" placeholder="Leave blank to use Master Cookie"></textarea>
                        <label>Child Org IDs (comma-separated)</label><input type="text" id="cOrgs" value="">
                        <button onclick="discover()">Discover Master Metadata</button>
                    </div>

                    <div class="card">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
                            <h3 style="margin:0;">Execution Console</h3>
                            <div style="display:flex; gap:8px;">
                                <button type="button" class="top-btn btn-danger" id="stop-btn" onclick="stopExecution()" style="display:none;">Stop Execution</button>
                                <button type="button" class="top-btn" onclick="clearConsole()">Clear Console</button>
                            </div>
                        </div>
                        <div class="progress"><div class="fill" id="pFill"></div></div>
                        <div class="console" id="console"></div>
                        <button onclick="replicate()" id="start-btn" style="margin-top:12px; width:100%;">Start Replication</button>
                    </div>
                </div>

                <div id="items-section">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
                        <h3 style="margin:0;">Discovered Master Modules</h3>
                        <div style="display:flex; gap:10px;">
                            <button type="button" class="top-btn" onclick="toggleAllModules(true)">Select All Modules</button>
                            <button type="button" class="top-btn btn-danger" onclick="toggleAllModules(false)">Deselect All Modules</button>
                        </div>
                    </div>
                    <div id="modules-container"></div>
                </div>
            </div>

            <!-- Modal for Layout Preview -->
            <div id="layout-modal" class="modal-overlay">
                <div class="modal-content">
                    <div class="modal-header">
                        <h3 id="modal-title" style="margin:0; font-size:1.1rem; color:#f0f6fc;">Module Layout & Fields</h3>
                        <button type="button" onclick="closeLayoutModal()" style="background:none; border:none; color:#8b949e; font-size:1.6rem; cursor:pointer; line-height:1;">&times;</button>
                    </div>
                    <div id="modal-body" class="modal-body"></div>
                </div>
            </div>

            <script>
                let lastStatusData = {};

                async function loadConfig() {
                    try {
                        const res = await fetch('/api/config');
                        const data = await res.json();
                        if (data.service) document.getElementById('service').value = data.service;
                        if (data.master_domain) document.getElementById('mDomain').value = data.master_domain;
                        if (data.child_domain) document.getElementById('cDomain').value = data.child_domain;
                        if (data.master_org_id) document.getElementById('mOrg').value = data.master_org_id;
                        if (data.master_cookie) document.getElementById('mCookie').value = data.master_cookie;
                        if (data.child_cookie) document.getElementById('cCookie').value = data.child_cookie;
                        if (data.child_org_ids) {
                            document.getElementById('cOrgs').value = Array.isArray(data.child_org_ids) ? data.child_org_ids.join(', ') : data.child_org_ids;
                        }
                    } catch (e) {}
                }
                loadConfig();

                async function discover() {
                    const payload = {
                        service: document.getElementById('service').value,
                        master_domain: document.getElementById('mDomain').value,
                        child_domain: document.getElementById('cDomain').value,
                        master_org_id: document.getElementById('mOrg').value,
                        master_cookie: document.getElementById('mCookie').value,
                        child_cookie: document.getElementById('cCookie').value
                    };
                    await fetch('/api/config', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload) });
                    await fetch('/api/discover', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload) });
                }

                function renderDiscoveredModules(d) {
                    lastStatusData = d;
                    const container = document.getElementById('modules-container');
                    if (!container) return;
                    
                    const modulesDef = [
                        { key: 'tags', title: 'Reporting Tags', idKey: 'tag_id', nameKey: 'tag_name', listKeys: ['discovered_tags', 'tags'] },
                        { key: 'units', title: 'Units of Measurement', idKey: 'unit_id', nameKey: 'name', listKeys: ['discovered_units', 'units'] },
                        { key: 'locations', title: 'Locations', idKey: 'location_id', nameKey: 'location_name', listKeys: ['discovered_locations', 'locations'] },
                        { key: 'assets', title: 'Fixed Assets', idKey: 'asset_id', nameKey: 'asset_name', listKeys: ['discovered_assets', 'discovered_fixed_assets', 'assets'] },
                        { key: 'pos', title: 'Purchase Orders Submodules', idKey: 'entity', nameKey: 'entity', listKeys: ['pos_submodules', 'po_submodules', 'pos'], isSubmod: true },
                        { key: 'sos', title: 'Sales Orders Submodules', idKey: 'entity', nameKey: 'entity', listKeys: ['sos_submodules', 'so_submodules', 'sos'], isSubmod: true },
                        { key: 'invoices', title: 'Invoices Submodules', idKey: 'entity', nameKey: 'entity', listKeys: ['invoices_submodules', 'invoice_submodules', 'invoices'], isSubmod: true },
                        { key: 'bills', title: 'Bills Submodules', idKey: 'entity', nameKey: 'entity', listKeys: ['bills_submodules', 'bill_submodules', 'bills'], isSubmod: true },
                        { key: 'prs', title: 'Purchase Requests Submodules', idKey: 'entity', nameKey: 'entity', listKeys: ['prs_submodules', 'pr_submodules', 'prs'], isSubmod: true }
                    ];

                    modulesDef.forEach(m => {
                        let list = [];
                        for (let lk of m.listKeys) {
                            if (Array.isArray(d[lk]) && d[lk].length > 0) {
                                list = d[lk];
                                break;
                            }
                        }

                        let existingBox = document.getElementById('box-' + m.key);
                        if (list.length > 0) {
                            if (!existingBox) {
                                const box = document.createElement('div');
                                box.className = 'item-list-box';
                                box.id = 'box-' + m.key;
                                
                                let html = `<h3>
                                    <label style="display:inline-flex; align-items:center; gap:10px; cursor:pointer;">
                                        <input type="checkbox" id="master-${m.key}-cb" checked onchange="toggleModuleCard('${m.key}', this.checked)" style="width:17px; height:17px; margin:0;">
                                        <span>${m.title} <span style="font-size:0.78rem; color:var(--sub); font-weight:normal;" id="${m.key}-badge">(${list.length} Items)</span></span>
                                    </label>
                                    <div style="display:flex; gap:8px; align-items:center;">
                                        <button type="button" class="top-btn" onclick="openLayoutModal('${m.key}', '${m.title}')">View Layout</button>
                                        <button type="button" class="top-btn" onclick="toggleCheckboxes('${m.key}-checkbox', true, 'box-${m.key}')">Select All</button>
                                        <button type="button" class="top-btn btn-danger" onclick="toggleCheckboxes('${m.key}-checkbox', false, 'box-${m.key}')">Deselect All</button>
                                    </div>
                                </h3>
                                
                                <div class="module-opts-bar">`;

                                if (m.isSubmod) {
                                    html += `<label class="opt-toggle"><input type="checkbox" id="sync-${m.key}-types" checked> <span>Sync Submodule Definitions</span></label>
                                             <label class="opt-toggle"><input type="checkbox" id="sync-${m.key}-records" checked> <span>Sync Records</span></label>`;
                                } else {
                                    html += `<label class="opt-toggle"><input type="checkbox" id="sync-${m.key}-fields" checked> <span>Sync Module Custom Fields</span></label>
                                             <label class="opt-toggle"><input type="checkbox" id="sync-${m.key}-records" checked> <span>Sync Records</span></label>`;
                                }

                                html += `</div>
                                <input type="text" class="card-search-input" placeholder="Filter ${m.title}..." oninput="filterCardItems(this, '${m.key}-container')">
                                <div id="${m.key}-container" class="checkbox-grid">`;

                                list.forEach(item => {
                                    const id = item[m.idKey] || item.id || item.tag_id || item.unit_id || item.location_id || item.asset_id || item.entity;
                                    let name = item[m.nameKey] || item.name || item.tag_name || item.location_name || item.asset_name || item.entity_formatted || item.entity;
                                    if (!id || !name) return;
                                    html += `<label style="display:inline-flex; align-items:center; gap:8px; font-size:0.85rem; cursor:pointer;">
                                        <input type="checkbox" class="${m.key}-checkbox" value="${id}" checked style="width:15px; height:15px; margin:0;">
                                        <span>${name}</span>
                                    </label>`;
                                });

                                html += `</div>`;
                                box.innerHTML = html;
                                container.appendChild(box);
                            }
                        }
                    });
                }

                function toggleModuleCard(key, checked) {
                    const box = document.getElementById('box-' + key);
                    if (box) {
                        if (checked) box.classList.remove('disabled-card');
                        else box.classList.add('disabled-card');
                        box.querySelectorAll('.' + key + '-checkbox').forEach(cb => cb.checked = checked);
                    }
                }

                function toggleAllModules(checked) {
                    ['tags', 'units', 'locations', 'assets', 'pos', 'sos', 'invoices', 'bills', 'prs'].forEach(key => {
                        const cb = document.getElementById('master-' + key + '-cb');
                        if (cb) {
                            cb.checked = checked;
                            toggleModuleCard(key, checked);
                        }
                    });
                }

                function toggleCheckboxes(cls, checked, parentId) {
                    const parent = document.getElementById(parentId);
                    if (parent) {
                        parent.querySelectorAll('.' + cls).forEach(cb => cb.checked = checked);
                    }
                }

                function filterCardItems(input, containerId) {
                    const filter = input.value.toLowerCase();
                    const container = document.getElementById(containerId);
                    if (container) {
                        container.querySelectorAll('label').forEach(lbl => {
                            lbl.style.display = lbl.innerText.toLowerCase().includes(filter) ? 'inline-flex' : 'none';
                        });
                    }
                }

                function openLayoutModal(key, title) {
                    const modal = document.getElementById('layout-modal');
                    const titleEl = document.getElementById('modal-title');
                    const bodyEl = document.getElementById('modal-body');
                    
                    titleEl.innerText = title + " - Layout & Fields View";
                    const fields = lastStatusData['discovered_fields_' + key] || [];
                    
                    if (fields.length === 0) {
                        bodyEl.innerHTML = `<div style="text-align:center; padding:30px; color:var(--sub);">
                            <p style="font-size:1rem; margin-bottom:8px;">No custom field or layout metadata discovered for <strong>${title}</strong>.</p>
                            <p style="font-size:0.8rem;">Click <strong>"Discover Master Metadata"</strong> to fetch full layout definitions from Master Org.</p>
                        </div>`;
                    } else {
                        let customCnt = fields.filter(f => f.is_custom_field).length;
                        let html = `<div style="display:flex; justify-content:space-between; margin-bottom:14px; background:#0d1117; padding:12px 16px; border-radius:6px; border:1px solid var(--border);">
                            <div><strong>Total Fields:</strong> ${fields.length}</div>
                            <div><strong>Custom Fields:</strong> <span class="badge badge-custom">${customCnt} Custom</span></div>
                            <div><strong>System Fields:</strong> <span class="badge badge-standard">${fields.length - customCnt} Standard</span></div>
                        </div>
                        <table class="field-table">
                            <thead>
                                <tr>
                                    <th>Field Label / Placeholder</th>
                                    <th>Data Type</th>
                                    <th>Type</th>
                                    <th>Mandatory</th>
                                    <th>Options / Details</th>
                                </tr>
                            </thead>
                            <tbody>`;
                        
                        fields.forEach(f => {
                            let label = f.label || f.field_name || f.placeholder || f.name || 'Unlabeled';
                            let dt = f.data_type || f.type || 'string';
                            let isCustom = f.is_custom_field ? `<span class="badge badge-custom">Custom</span>` : `<span class="badge badge-standard">Standard</span>`;
                            let isMand = f.is_mandatory ? `<span class="badge badge-mandatory">Required</span>` : `<span class="badge badge-optional">Optional</span>`;
                            let opts = '';
                            if (f.values && Array.isArray(f.values)) {
                                opts = f.values.map(v => typeof v === 'object' ? v.name : v).join(', ');
                            } else if (f.related_entity) {
                                opts = 'Lookup: ' + f.related_entity;
                            }
                            
                            html += `<tr>
                                <td><strong>${label}</strong></td>
                                <td><code>${dt}</code></td>
                                <td>${isCustom}</td>
                                <td>${isMand}</td>
                                <td style="max-width:220px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--sub);">${opts || '-'}</td>
                            </tr>`;
                        });
                        
                        html += `</tbody></table>`;
                        bodyEl.innerHTML = html;
                    }
                    modal.style.display = 'flex';
                }

                function closeLayoutModal() {
                    document.getElementById('layout-modal').style.display = 'none';
                }

                async function replicate() {
                    const cOrgsVal = document.getElementById('cOrgs').value.split(',').map(s=>s.trim()).filter(s=>s);
                    const payload = {
                        config: {
                            service: document.getElementById('service').value,
                            master_domain: document.getElementById('mDomain').value,
                            child_domain: document.getElementById('cDomain').value.trim() || 'localzoho.com',
                            master_org_id: document.getElementById('mOrg').value,
                            master_cookie: document.getElementById('mCookie').value,
                            child_cookie: document.getElementById('cCookie').value.trim() || document.getElementById('mCookie').value,
                            child_org_ids: cOrgsVal
                        },
                        sync_options: {
                            tags_fields: document.getElementById('sync-tags-fields')?.checked ?? true,
                            tags_records: document.getElementById('sync-tags-records')?.checked ?? true,
                            units_records: document.getElementById('sync-units-records')?.checked ?? true,
                            locations_fields: document.getElementById('sync-locations-fields')?.checked ?? true,
                            locations_records: document.getElementById('sync-locations-records')?.checked ?? true,
                            assets_fields: document.getElementById('sync-assets-fields')?.checked ?? true,
                            assets_records: document.getElementById('sync-assets-records')?.checked ?? true,
                            pos_types: document.getElementById('sync-pos-types')?.checked ?? true,
                            pos_records: document.getElementById('sync-pos-records')?.checked ?? true,
                            sos_types: document.getElementById('sync-sos-types')?.checked ?? true,
                            sos_records: document.getElementById('sync-sos-records')?.checked ?? true,
                            invoices_types: document.getElementById('sync-invoices-types')?.checked ?? true,
                            invoices_records: document.getElementById('sync-invoices-records')?.checked ?? true,
                            bills_types: document.getElementById('sync-bills-types')?.checked ?? true,
                            bills_records: document.getElementById('sync-bills-records')?.checked ?? true,
                            prs_types: document.getElementById('sync-prs-types')?.checked ?? true,
                            prs_records: document.getElementById('sync-prs-records')?.checked ?? true
                        },
                        module_toggles: {
                            tags: document.getElementById('master-tags-cb')?.checked ?? true,
                            units: document.getElementById('master-units-cb')?.checked ?? true,
                            locations: document.getElementById('master-locations-cb')?.checked ?? true,
                            assets: document.getElementById('master-assets-cb')?.checked ?? true,
                            pos: document.getElementById('master-pos-cb')?.checked ?? true,
                            sos: document.getElementById('master-sos-cb')?.checked ?? true,
                            invoices: document.getElementById('master-invoices-cb')?.checked ?? true,
                            bills: document.getElementById('master-bills-cb')?.checked ?? true,
                            prs: document.getElementById('master-prs-cb')?.checked ?? true
                        }
                    };

                    ['tags', 'units', 'locations', 'assets', 'pos', 'sos', 'invoices', 'bills', 'prs'].forEach(key => {
                        const sel = Array.from(document.querySelectorAll('.' + key + '-checkbox:checked')).map(cb => cb.value);
                        payload['selected_' + key + '_ids'] = sel;
                    });

                    await fetch('/api/config', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload.config) });
                    await fetch('/api/replicate', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload) });
                }

                async function clearConsole() {
                    document.getElementById('console').innerHTML = '';
                    try {
                        await fetch('/api/logs/clear', { method: 'POST' });
                    } catch (e) {}
                }

                async function stopExecution() {
                    try {
                        await fetch('/api/stop', { method: 'POST' });
                    } catch (e) {}
                }

                setInterval(async () => {
                    try {
                        const res = await fetch('/api/status');
                        const d = await res.json();
                        document.getElementById('status').innerText = d.status_text || 'Ready';
                        document.getElementById('pFill').style.width = (d.progress || 0) + '%';

                        const stopBtn = document.getElementById('stop-btn');
                        const startBtn = document.getElementById('start-btn');
                        if (stopBtn) stopBtn.style.display = d.is_running ? 'inline-block' : 'none';
                        if (startBtn) startBtn.disabled = d.is_running;

                        const c = document.getElementById('console');
                        const isAtBottom = (c.scrollHeight - c.scrollTop - c.clientHeight) <= 50;
                        c.innerHTML = (d.logs||[]).map(l => `<div class="log-${l.level}"><span>${l.timestamp}</span> ${l.text}</div>`).join('');
                        if (isAtBottom) {
                            c.scrollTop = c.scrollHeight;
                        }
                        renderDiscoveredModules(d);
                    } catch (e) {}
                }, 1500);
            </script>
        </body>
        </html>
        """;
}
