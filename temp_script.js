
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
                    consoleBox.innerHTML = (data.logs || []).map(l => {
                        return '<div class="log-entry"><span class="log-timestamp">' + l.timestamp + '</span> <span class="log-' + l.level + '">' + l.text + '</span></div>';
                    }).join('');
                    consoleBox.scrollTop = consoleBox.scrollHeight;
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
    