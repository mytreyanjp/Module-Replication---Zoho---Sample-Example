package javaengine;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.*;

public class ReplicationService {

    public static void executeReplication(Map<String, Object> req) {
        try {
            Map<String, Object> cfg = (Map<String, Object>) req.get("config");
            List<String> childOrgs = (List<String>) cfg.get("child_org_ids");
            String service = (String) cfg.getOrDefault("service", "erp");
            String mDomain = (String) cfg.getOrDefault("master_domain", "zoho.in");
            String cDomain = (String) cfg.getOrDefault("child_domain", mDomain);
            
            String mOrg = (String) cfg.get("master_org_id");
            String mCookie = (String) cfg.get("master_cookie");
            String cCookie = (String) cfg.getOrDefault("child_cookie", mCookie);

            if ((mCookie == null || mCookie.isEmpty()) || (cCookie == null || cCookie.isEmpty()) || (cDomain == null || cDomain.isEmpty())) {
                try {
                    if (Files.exists(Paths.get(AppState.CONFIG_FILE))) {
                        String cfgStr = Files.readString(Paths.get(AppState.CONFIG_FILE), StandardCharsets.UTF_8);
                        Map<String, Object> savedCfg = (Map<String, Object>) SimpleJson.parse(cfgStr);
                        if ((mCookie == null || mCookie.isEmpty()) && savedCfg.containsKey("master_cookie")) {
                            mCookie = String.valueOf(savedCfg.get("master_cookie"));
                        }
                        if ((cCookie == null || cCookie.isEmpty()) && savedCfg.containsKey("child_cookie")) {
                            cCookie = String.valueOf(savedCfg.get("child_cookie"));
                        }
                        if ((cDomain == null || cDomain.isEmpty()) && savedCfg.containsKey("child_domain")) {
                            cDomain = String.valueOf(savedCfg.get("child_domain"));
                        }
                        if ((mOrg == null || mOrg.isEmpty()) && savedCfg.containsKey("master_org_id")) {
                            mOrg = String.valueOf(savedCfg.get("master_org_id"));
                        }
                        if (childOrgs == null || childOrgs.isEmpty()) {
                            Object co = savedCfg.get("child_org_ids");
                            if (co instanceof List) childOrgs = (List<String>) co;
                        }
                    }
                } catch (Exception ignored) {}
            }
            if (cCookie == null || cCookie.isEmpty()) cCookie = mCookie;
            if (cDomain == null || cDomain.isEmpty()) cDomain = mDomain;

            if (childOrgs == null || childOrgs.isEmpty()) {
                AppState.logMessage("Replication aborted: No Child Org ID specified. Please enter Child Org ID(s) in the Configuration panel.", "error");
                synchronized (AppState.STATE_LOCK) {
                    AppState.statusText = "Aborted (No Child Org ID)";
                    AppState.progress = 0;
                }
                return;
            }

            Map<String, String> hM = ApiClient.buildHeaders(mCookie, mDomain, service, mOrg);
            Map<String, Object> syncOpts = (Map<String, Object>) req.getOrDefault("sync_options", Map.of());
            Map<String, Object> modToggles = (Map<String, Object>) req.getOrDefault("module_toggles", Map.of());

            AppState.isStopRequested = false;
            int orgIdx = 0;
            for (String cOrg : childOrgs) {
                if (cOrg == null || cOrg.trim().isEmpty()) continue;
                cOrg = cOrg.trim();
                Map<String, String> hC = ApiClient.buildHeaders(cCookie, cDomain, service, cOrg);
                AppState.logMessage("--- Processing Child Org: " + cOrg + " (" + (orgIdx + 1) + "/" + childOrgs.size() + ") Domain: " + cDomain + " ---", "action");

                for (ModuleDescriptor md : ModuleDescriptor.MODULES) {
                    if (AppState.isStopRequested) {
                        AppState.logMessage("Replication process cancelled by user.", "warning");
                        synchronized (AppState.STATE_LOCK) { AppState.statusText = "Stopped"; }
                        return;
                    }
                    boolean modEnabled = Boolean.TRUE.equals(modToggles.getOrDefault(md.key, true));
                    if (!modEnabled) {
                        AppState.logMessage("Module '" + md.displayName + "' is deselected. Completely skipping replication.", "info");
                        continue;
                    }

                    List<Map<String, Object>> mData = AppState.discoveredData.getOrDefault("discovered_" + md.key, List.of());
                    if (md.isSubmodule) {
                        mData = AppState.discoveredData.getOrDefault(md.key + "_submodules", List.of());
                    }
                    Set<String> selectedIds = new HashSet<>();
                    Object selObj = req.get("selected_" + md.key + "_ids");
                    if (selObj instanceof List) {
                        for (Object id : (List<?>) selObj) selectedIds.add(String.valueOf(id));
                    }

                    boolean syncTypes = Boolean.TRUE.equals(syncOpts.getOrDefault(md.key + "_types", true));
                    boolean syncFields = Boolean.TRUE.equals(syncOpts.getOrDefault(md.key + "_fields", true));
                    boolean syncRecords = Boolean.TRUE.equals(syncOpts.getOrDefault(md.key + "_records", true));

                    syncModule(md, mData, selectedIds, mDomain, cDomain, service, mOrg, cOrg, hM, hC, syncTypes, syncFields, syncRecords);
                }
                orgIdx++;
                synchronized (AppState.STATE_LOCK) {
                    AppState.progress = (int) (10 + (orgIdx / (double) childOrgs.size()) * 90);
                }
            }
            synchronized (AppState.STATE_LOCK) {
                AppState.progress = 100;
                AppState.statusText = "Completed";
            }
            AppState.logMessage("Multi-Org Sync Completed Successfully.", "success");
        } catch (Exception e) {
            AppState.logMessage("Replication error: " + e.getMessage(), "error");
        } finally {
            synchronized (AppState.STATE_LOCK) { AppState.isRunning = false; }
        }
    }

    public static void syncModule(ModuleDescriptor desc, List<Map<String, Object>> masterRecords, Set<String> selectedIds,
                                  String mDomain, String cDomain, String service, String mOrg, String cOrg,
                                  Map<String, String> hM, Map<String, String> hC,
                                  boolean syncTypes, boolean syncFields, boolean syncRecords) {

        if (masterRecords == null || masterRecords.isEmpty()) {
            AppState.logMessage("No Master Org data discovered for " + desc.displayName + ". Skipping module. (Click 'Discover Master Metadata' first)", "warning");
            return;
        }

        if (desc.isSubmodule) {
            if (selectedIds == null || selectedIds.isEmpty()) {
                AppState.logMessage("No submodule items selected for " + desc.displayName + ". Skipping.", "info");
                return;
            }

            Map<String, String> submodNamesMap = new HashMap<>();
            if (masterRecords != null) {
                for (Map<String, Object> mr : masterRecords) {
                    if (mr == null) continue;
                    String ent = String.valueOf(mr.getOrDefault("entity", ""));
                    String fmt = String.valueOf(mr.getOrDefault("entity_formatted", ""));
                    if (!ent.isEmpty() && !fmt.isEmpty() && !fmt.equalsIgnoreCase("null")) {
                        submodNamesMap.put(ent, fmt);
                    }
                }
            }

            // Step 1: Sync Submodule Definitions (if checked in UI)
            if (syncTypes) {
                for (String submodApi : selectedIds) {
                    if (!submodApi.equals(desc.parentEntity)) {
                        String displayName = submodNamesMap.getOrDefault(submodApi, "");
                        syncSubmoduleDefinition(desc.parentEntity, submodApi, displayName, cDomain, service, cOrg, hC);
                    }
                }
            } else {
                AppState.logMessage("Sync Submodule Definitions is unticked for " + desc.displayName + ". Skipping layout creation.", "info");
            }

            // Step 2: Sync Submodule Custom Fields (if checked in UI)
            if (syncFields) {
                if (!desc.parentEntity.isEmpty()) {
                    syncCustomFields(desc.parentEntity, mDomain, cDomain, service, mOrg, cOrg, hM, hC);
                }
                for (String submodApi : selectedIds) {
                    if (!submodApi.equals(desc.parentEntity)) {
                        syncCustomFields(submodApi, mDomain, cDomain, service, mOrg, cOrg, hM, hC);
                    }
                }
            } else {
                AppState.logMessage("Sync Custom Fields is unticked for " + desc.displayName + ". Skipping custom fields replication.", "info");
            }

            // Step 3: Sync Submodule Records (if checked in UI)
            if (syncRecords) {
                for (String submodApi : selectedIds) {
                    if (!submodApi.equals(desc.parentEntity)) {
                        String displayName = submodNamesMap.getOrDefault(submodApi, submodApi);
                        syncSubmoduleRecords(desc, submodApi, displayName, mDomain, cDomain, service, mOrg, cOrg, hM, hC);
                    }
                }
            } else {
                AppState.logMessage("Sync Records is unticked for " + desc.displayName + ". Skipping records replication.", "info");
            }
            return;
        } else {
            // Standard Module Custom Fields Sync (if checked in UI)
            if (syncFields && !desc.parentEntity.isEmpty()) {
                syncCustomFields(desc.parentEntity, mDomain, cDomain, service, mOrg, cOrg, hM, hC);
            }

            if (!syncRecords) {
                AppState.logMessage("Sync Records is unticked for " + desc.displayName + ". Skipping records replication.", "info");
                return;
            }
        }

        List<Map<String, Object>> childRecords = ApiClient.fetchData(desc, cDomain, service, cOrg, hC);
        Map<String, Map<String, Object>> childMap = new HashMap<>();
        for (Map<String, Object> cr : childRecords) {
            String name = String.valueOf(cr.getOrDefault(desc.nameKey, "")).trim().toLowerCase();
            if (!name.isEmpty()) childMap.put(name, cr);
        }

        for (Map<String, Object> mr : masterRecords) {
            String mid = String.valueOf(mr.getOrDefault(desc.idKey, ""));
            if (!selectedIds.isEmpty() && !selectedIds.contains(mid)) continue;

            String mName = String.valueOf(mr.getOrDefault(desc.nameKey, "")).trim();
            if (mName.isEmpty()) continue;

            Map<String, Object> payload = new HashMap<>();
            payload.put(desc.nameKey, mName);
            if (mr.containsKey("uqc")) payload.put("uqc", mr.get("uqc"));
            if (mr.containsKey("description")) payload.put("description", mr.get("description"));
            if (mr.containsKey("address")) payload.put("address", mr.get("address"));
            if (mr.containsKey("custom_fields")) payload.put("custom_fields", mr.get("custom_fields"));

            if (childMap.containsKey(mName.toLowerCase())) {
                AppState.logMessage(desc.displayName + " record '" + mName + "' already exists in Child Org " + cOrg, "info");
                AppState.stats.merge(desc.key + "_updated", 1, Integer::sum);
            } else {
                String postUrl = String.format("https://%s.%s/api/v3/%s?organization_id=%s", service, cDomain, desc.apiEndpoint, cOrg);
                ApiClient.ApiResponse postRes = ApiClient.sendRequest("POST", postUrl, hC, SimpleJson.serialize(payload), "application/json");
                if (postRes.isSuccess()) {
                    AppState.logMessage("Replicated " + desc.displayName + " record '" + mName + "' in Child Org " + cOrg, "success");
                    AppState.stats.merge(desc.key + "_created", 1, Integer::sum);
                    if (desc.key.equals("tags")) {
                        Map<String, Object> createdObj = (Map<String, Object>) postRes.json.get("tag");
                        if (createdObj != null) {
                            String childTagId = String.valueOf(createdObj.get("tag_id"));
                            syncTagOptions(mid, childTagId, mDomain, cDomain, service, mOrg, cOrg, hM, hC);
                        }
                    }
                } else {
                    AppState.logMessage("Failed to replicate " + desc.displayName + " record '" + mName + "': " + postRes.getMessage(), "error");
                }
            }
        }
    }

    public static void syncCustomFields(String entity, String masterDomain, String childDomain, String service, String mOrg, String cOrg, Map<String, String> hM, Map<String, String> hC) {
        String urlM = String.format("https://%s.%s/api/v3/settings/fields?organization_id=%s&entity=%s", service, masterDomain, mOrg, entity);
        ApiClient.ApiResponse resM = ApiClient.sendRequest("GET", urlM, hM, null, null);
        if (!resM.isSuccess()) return;

        List<Map<String, Object>> mFields = new ArrayList<>();
        List<Object> rawM = (List<Object>) resM.json.get("fields");
        if (rawM != null) {
            for (Object o : rawM) {
                if (o instanceof Map && Boolean.TRUE.equals(((Map<?, ?>) o).get("is_custom_field"))) {
                    mFields.add((Map<String, Object>) o);
                }
            }
        }

        if (mFields.isEmpty()) return;

        String urlC = String.format("https://%s.%s/api/v3/settings/fields?organization_id=%s&entity=%s", service, childDomain, cOrg, entity);
        ApiClient.ApiResponse resC = ApiClient.sendRequest("GET", urlC, hC, null, null);
        Set<String> childLabels = new HashSet<>();
        if (resC.isSuccess() && resC.json.get("fields") instanceof List) {
            for (Object o : (List<?>) resC.json.get("fields")) {
                if (o instanceof Map) {
                    childLabels.add(String.valueOf(((Map<?, ?>) o).get("label")).trim().toLowerCase());
                }
            }
        }

        for (Map<String, Object> mf : mFields) {
            String label = String.valueOf(mf.getOrDefault("label", "")).trim();
            if (label.isEmpty() || label.equalsIgnoreCase("null") || childLabels.contains(label.toLowerCase())) continue;

            String dt = String.valueOf(mf.getOrDefault("data_type", "string")).trim();
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("entity", entity);
            payload.put("label", label);
            payload.put("data_type", dt);
            payload.put("show_on_pdf", false);
            payload.put("is_mandatory", Boolean.TRUE.equals(mf.get("is_mandatory")));

            if (mf.get("values") != null) payload.put("values", mf.get("values"));
            if ("lookup".equals(dt)) {
                payload.put("related_entity", mf.get("related_entity"));
                payload.put("related_list_name", mf.getOrDefault("related_list_name", "Related Items"));
            }

            ApiClient.ApiResponse postRes = ApiClient.sendRequest("POST", urlC, hC, SimpleJson.serialize(payload), "application/json");
            if (postRes.isSuccess()) {
                AppState.logMessage("Created Custom Field '" + label + "' (" + dt + ") for entity " + entity + " in Child Org " + cOrg, "success");
            } else {
                AppState.logMessage("Failed to create Custom Field '" + label + "' for " + entity + ": " + postRes.getMessage(), "error");
            }
        }
    }

    public static void syncTagOptions(String tagId, String childTagId, String mDomain, String cDomain, String service, String mOrg, String cOrg, Map<String, String> hM, Map<String, String> hC) {
        String mOptUrl = String.format("https://%s.%s/api/v3/reportingtags/options?organization_id=%s&tag_id=%s", service, mDomain, mOrg, tagId);
        ApiClient.ApiResponse resM = ApiClient.sendRequest("GET", mOptUrl, hM, null, null);
        if (!resM.isSuccess()) return;

        List<Object> opts = (List<Object>) resM.json.get("options");
        if (opts == null) return;

        for (Object o : opts) {
            if (o instanceof Map) {
                Map<String, Object> mOpt = (Map<String, Object>) o;
                String optName = String.valueOf(mOpt.get("option_name")).trim();
                Map<String, Object> payload = new HashMap<>();
                payload.put("option_name", optName);

                String postUrl = String.format("https://%s.%s/api/v3/reportingtags/%s/option?organization_id=%s", service, cDomain, childTagId, cOrg);
                ApiClient.sendRequest("POST", postUrl, hC, SimpleJson.serialize(payload), "application/json");
            }
        }
    }

    public static void syncSubmoduleDefinition(String parentEntity, String submodApi, String displayName, String cDomain, String service, String cOrg, Map<String, String> hC) {
        String submodName = displayName;
        if (submodName == null || submodName.trim().isEmpty() || submodName.equalsIgnoreCase("null")) {
            submodName = submodApi.replace("_", " ");
            if (submodName.toLowerCase().startsWith("cm ")) {
                submodName = submodName.substring(3);
            }
            submodName = Character.toUpperCase(submodName.charAt(0)) + submodName.substring(1);
        }
        submodName = submodName.trim();

        String url = String.format("https://%s.%s/api/v3/settings/submodule?organization_id=%s", service, cDomain, cOrg);
        Map<String, Object> subPayload = new LinkedHashMap<>();
        subPayload.put("module_name", submodName.length() > 25 ? submodName.substring(0, 25) : submodName);
        subPayload.put("plural_name", (submodName.endsWith("s") ? submodName : submodName + "s"));
        if (((String) subPayload.get("plural_name")).length() > 30) {
            subPayload.put("plural_name", ((String) subPayload.get("plural_name")).substring(0, 30));
        }
        subPayload.put("parent_entity_type", parentEntity);

        Map<String, Object> layout = new HashMap<>();
        layout.put("name", submodName + " Layout");
        layout.put("sections", List.of(Map.of("name", "Details", "type", "section", "columns", List.of(List.of()))));
        subPayload.put("layout", layout);

        String formBody = "JSONString=" + URLEncoder.encode(SimpleJson.serialize(subPayload), StandardCharsets.UTF_8);
        ApiClient.ApiResponse postRes = ApiClient.sendRequest("POST", url, hC, formBody, "application/x-www-form-urlencoded; charset=UTF-8");

        if (postRes.isSuccess() || postRes.getMessage().contains("already exists") || postRes.getMessage().contains("duplicate")) {
            AppState.logMessage("Submodule definition '" + submodName + "' (" + submodApi + ") configured in Child Org " + cOrg, "success");
            try {
                String rolesUrl = String.format("https://%s.%s/api/v3/roles?organization_id=%s", service, cDomain, cOrg);
                ApiClient.ApiResponse rolesRes = ApiClient.sendRequest("GET", rolesUrl, hC, null, null);
                if (rolesRes != null && rolesRes.isSuccess() && rolesRes.json != null && rolesRes.json.get("roles") instanceof List) {
                    for (Object rObj : (List<?>) rolesRes.json.get("roles")) {
                        if (rObj instanceof Map) {
                            String rid = String.valueOf(((Map<?, ?>) rObj).get("role_id"));
                            if (rid == null || rid.isEmpty() || rid.equals("null")) continue;

                            String rDetUrl = String.format("https://%s.%s/api/v3/roles/%s?organization_id=%s", service, cDomain, rid, cOrg);
                            ApiClient.ApiResponse rDetRes = ApiClient.sendRequest("GET", rDetUrl, hC, null, null);
                            if (rDetRes != null && rDetRes.isSuccess() && rDetRes.json != null) {
                                Object rObjDet = rDetRes.json.get("role");
                                if (rObjDet instanceof Map) {
                                    Map<String, Object> rDet = (Map<String, Object>) rObjDet;
                                    List<Map<String, Object>> perms = new ArrayList<>();
                                    Object rawPerms = rDet.get("permissions");
                                    if (rawPerms instanceof List) {
                                        for (Object p : (List<?>) rawPerms) {
                                            if (p instanceof Map) perms.add(new HashMap<>((Map<String, Object>) p));
                                        }
                                    }
                                    perms.add(Map.of("entity", submodApi, "can_view", true, "can_create", true, "can_edit", true, "can_delete", true));
                                    ApiClient.sendRequest("PUT", rDetUrl, hC, SimpleJson.serialize(Map.of("permissions", perms)), "application/json");
                                }
                            }
                        }
                    }
                }
            } catch (Exception e) {
                AppState.logMessage("Notice: Role permissions assignment skipped for " + submodApi + ": " + e.getMessage(), "warning");
            }
            try {
                String wbUrl = String.format("https://%s.%s/api/v3/workbenches/customize?organization_id=%s", service, cDomain, cOrg);
                String parentTab = parentEntity.endsWith("s") ? parentEntity : parentEntity + "s";
                Map<String, Object> wbPayload = Map.of("tabs", List.of(Map.of("api_name", submodApi, "type", "tab", "display_name", submodName, "parent_api_name", parentTab)));
                ApiClient.sendRequest("POST", wbUrl, hC, SimpleJson.serialize(wbPayload), "application/json");
            } catch (Exception ignored) {}
        } else {
            String errMsg = postRes.getMessage();
            if (errMsg.toLowerCase().contains("not enabled for this organisation")) {
                AppState.logMessage("Submodule feature is disabled in Child Org " + cOrg + ". Enable Sub-modules in Settings -> Preferences in Child Org " + cOrg, "warning");
            }
            AppState.logMessage("Failed to create Submodule '" + submodName + "' under '" + parentEntity + "' in Child Org " + cOrg + ": " + errMsg + " (HTTP " + postRes.statusCode + ")", "error");
        }
    }

    public static void syncSubmoduleRecords(ModuleDescriptor desc, String submodApi, String displayName,
                                          String mDomain, String cDomain, String service, String mOrg, String cOrg,
                                          Map<String, String> hM, Map<String, String> hC) {
        List<Map<String, Object>> masterRecords = ApiClient.fetchSubmoduleRecords(desc.apiEndpoint, submodApi, desc.rootListKey, mDomain, service, mOrg, hM);
        if (masterRecords == null || masterRecords.isEmpty()) {
            AppState.logMessage("No Master Org records found for submodule '" + displayName + "' (" + submodApi + ").", "info");
            return;
        }

        List<Map<String, Object>> childRecords = ApiClient.fetchSubmoduleRecords(desc.apiEndpoint, submodApi, desc.rootListKey, cDomain, service, cOrg, hC);
        Set<String> existingChildKeys = new HashSet<>();
        if (childRecords != null) {
            for (Map<String, Object> cr : childRecords) {
                if (cr == null) continue;
                String num = String.valueOf(cr.getOrDefault(desc.nameKey, "")).trim().toLowerCase();
                String subj = String.valueOf(cr.getOrDefault("subject", "")).trim().toLowerCase();
                String cid = String.valueOf(cr.getOrDefault(desc.idKey, "")).trim().toLowerCase();
                if (!num.isEmpty()) existingChildKeys.add(num);
                if (!subj.isEmpty()) existingChildKeys.add(subj);
                if (!cid.isEmpty()) existingChildKeys.add(cid);
            }
        }

        int replicated = 0;
        int skipped = 0;

        for (Map<String, Object> mr : masterRecords) {
            if (mr == null) continue;
            String recName = String.valueOf(mr.getOrDefault(desc.nameKey, mr.getOrDefault("subject", ""))).trim();
            if (recName.isEmpty()) recName = String.valueOf(mr.getOrDefault(desc.idKey, "Record"));

            if (existingChildKeys.contains(recName.toLowerCase())) {
                AppState.logMessage("Submodule '" + displayName + "' record '" + recName + "' already exists in Child Org " + cOrg + ". Skipping duplicate.", "info");
                skipped++;
                continue;
            }

            Map<String, Object> payload = new LinkedHashMap<>(mr);
            payload.remove(desc.idKey);
            payload.remove("id");
            payload.put("submodule", submodApi);

            String postUrl = String.format("https://%s.%s/api/v3/%s?organization_id=%s", service, cDomain, desc.apiEndpoint, cOrg);
            ApiClient.ApiResponse postRes = ApiClient.sendRequest("POST", postUrl, hC, SimpleJson.serialize(payload), "application/json");
            if (postRes.isSuccess()) {
                AppState.logMessage("Replicated Submodule '" + displayName + "' record '" + recName + "' in Child Org " + cOrg, "success");
                existingChildKeys.add(recName.toLowerCase());
                replicated++;
            } else {
                AppState.logMessage("Failed to replicate Submodule '" + displayName + "' record '" + recName + "': " + postRes.getMessage(), "error");
            }
        }
        AppState.logMessage(String.format("Submodule '%s' record sync finished: %d replicated, %d skipped (duplicates).", displayName, replicated, skipped), "info");
    }
}
