package javaengine;

import java.nio.file.Files;
import java.nio.file.Paths;
import java.nio.charset.StandardCharsets;
import java.util.*;

public class DiscoveryService {

    public static void discoverMasterMetadata(Map<String, Object> req) {
        String service = (String) req.getOrDefault("service", "erp");
        String mDomain = (String) req.getOrDefault("master_domain", "zoho.in");
        String mOrg = (String) req.getOrDefault("master_org_id", "");
        String mCookie = (String) req.getOrDefault("master_cookie", "");

        if (mOrg == null || mOrg.isEmpty() || mCookie == null || mCookie.isEmpty()) {
            try {
                if (Files.exists(Paths.get(AppState.CONFIG_FILE))) {
                    String cfgStr = Files.readString(Paths.get(AppState.CONFIG_FILE), StandardCharsets.UTF_8);
                    Map<String, Object> savedCfg = (Map<String, Object>) SimpleJson.parse(cfgStr);
                    if ((mOrg == null || mOrg.isEmpty()) && savedCfg.containsKey("master_org_id")) {
                        mOrg = String.valueOf(savedCfg.get("master_org_id"));
                    }
                    if ((mCookie == null || mCookie.isEmpty()) && savedCfg.containsKey("master_cookie")) {
                        mCookie = String.valueOf(savedCfg.get("master_cookie"));
                    }
                    if ((mDomain == null || mDomain.isEmpty()) && savedCfg.containsKey("master_domain")) {
                        mDomain = String.valueOf(savedCfg.get("master_domain"));
                    }
                    if (savedCfg.containsKey("service")) {
                        service = String.valueOf(savedCfg.get("service"));
                    }
                }
            } catch (Exception ignored) {}
        }

        if (mOrg == null || mOrg.isEmpty() || mCookie == null || mCookie.isEmpty()) {
            AppState.logMessage("Discovery failed: Master Org ID or Master Cookie is missing.", "error");
            return;
        }

        AppState.isStopRequested = false;
        AppState.logMessage("Starting discovery for Master Org: " + mOrg + " (Service: " + service + ", Domain: " + mDomain + ")", "info");
        Map<String, String> hM = ApiClient.buildHeaders(mCookie, mDomain, service, mOrg);

        List<Map<String, Object>> tags = ApiClient.fetchData(ModuleDescriptor.MODULES.get(0), mDomain, service, mOrg, hM);
        List<Map<String, Object>> units = ApiClient.fetchData(ModuleDescriptor.MODULES.get(1), mDomain, service, mOrg, hM);
        List<Map<String, Object>> locations = ApiClient.fetchData(ModuleDescriptor.MODULES.get(2), mDomain, service, mOrg, hM);
        List<Map<String, Object>> assets = ApiClient.fetchData(ModuleDescriptor.MODULES.get(3), mDomain, service, mOrg, hM);

        AppState.discoveredData.put("discovered_tags", tags);
        AppState.discoveredData.put("discovered_units", units);
        AppState.discoveredData.put("discovered_locations", locations);
        AppState.discoveredData.put("discovered_assets", assets);

        AppState.discoveredData.put("discovered_fields_tags", ApiClient.fetchFields("reportingtags", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_units", ApiClient.fetchFields("units", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_locations", ApiClient.fetchFields("branch", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_assets", ApiClient.fetchFields("fixed_asset", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_pos", ApiClient.fetchFields("purchaseorder", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_sos", ApiClient.fetchFields("salesorder", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_invoices", ApiClient.fetchFields("invoice", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_bills", ApiClient.fetchFields("bill", mDomain, service, mOrg, hM));
        AppState.discoveredData.put("discovered_fields_prs", ApiClient.fetchFields("purchase_request", mDomain, service, mOrg, hM));

        List<Map<String, Object>> allSubmods = discoverSubmodules(mDomain, service, mOrg, hM);
        List<Map<String, Object>> poSubmods = new ArrayList<>();
        List<Map<String, Object>> soSubmods = new ArrayList<>();
        List<Map<String, Object>> invoiceSubmods = new ArrayList<>();
        List<Map<String, Object>> billSubmods = new ArrayList<>();
        List<Map<String, Object>> prSubmods = new ArrayList<>();

        for (Map<String, Object> sm : allSubmods) {
            String pEnt = String.valueOf(sm.getOrDefault("_parent_entity", "")).toLowerCase();
            String ent = String.valueOf(sm.getOrDefault("entity", "")).toLowerCase();
            String name = String.valueOf(sm.getOrDefault("entity_formatted", "")).toLowerCase();

            if (pEnt.equals("invoice") || ent.contains("invoice") || name.contains("invoice")) {
                invoiceSubmods.add(sm);
            } else if (pEnt.equals("bill") || ent.contains("bill") || name.contains("bill")) {
                billSubmods.add(sm);
            } else if (pEnt.equals("purchase_request") || ent.endsWith("_pr") || ent.contains("_pr_") || ent.contains("purchase_request") || 
                       name.contains("purchase request") || (name.contains("request") && !ent.endsWith("_so") && !ent.endsWith("_po"))) {
                prSubmods.add(sm);
            } else if (pEnt.equals("salesorder") || ent.endsWith("_so") || ent.contains("_so_") || ent.contains("sales_order") || 
                       name.contains("sales order") || name.contains(" sales ") || name.endsWith(" so")) {
                soSubmods.add(sm);
            } else {
                poSubmods.add(sm);
            }
        }

        AppState.discoveredData.put("pos_submodules", poSubmods);
        AppState.discoveredData.put("po_submodules", poSubmods);
        AppState.discoveredData.put("sos_submodules", soSubmods);
        AppState.discoveredData.put("so_submodules", soSubmods);
        AppState.discoveredData.put("invoices_submodules", invoiceSubmods);
        AppState.discoveredData.put("invoice_submodules", invoiceSubmods);
        AppState.discoveredData.put("bills_submodules", billSubmods);
        AppState.discoveredData.put("bill_submodules", billSubmods);
        AppState.discoveredData.put("prs_submodules", prSubmods);
        AppState.discoveredData.put("pr_submodules", prSubmods);

        AppState.logMessage(String.format("Discovery completed: Found %d Tags, %d Units, %d Locs, %d Assets, %d PO Submods, %d SO Submods, %d Invoice Submods, %d Bill Submods, %d PR Submods.",
                tags.size(), units.size(), locations.size(), assets.size(),
                poSubmods.size(), soSubmods.size(), invoiceSubmods.size(), billSubmods.size(), prSubmods.size()), "success");
    }

    public static List<Map<String, Object>> discoverSubmodules(String domain, String service, String orgId, Map<String, String> headers) {
        List<Map<String, Object>> submodules = new ArrayList<>();
        String url = String.format("https://%s.%s/api/v3/roles/editpage?organization_id=%s", service, domain, orgId);
        ApiClient.ApiResponse res = ApiClient.sendRequest("GET", url, headers, null, null);
        if (res.isSuccess()) {
            Set<String> seen = new HashSet<>();
            scanForSubmodules(res.json.get("data"), "", seen, submodules);
        } else {
            AppState.logMessage("Failed to discover Submodules from Master Org " + orgId + ": HTTP " + res.statusCode + " - " + res.getMessage(), "error");
        }
        return submodules;
    }

    private static void scanForSubmodules(Object obj, String currentParent, Set<String> seen, List<Map<String, Object>> out) {
        if (obj instanceof Map) {
            Map<String, Object> map = (Map<String, Object>) obj;
            
            String activeParent = currentParent;
            String groupKey = String.valueOf(map.getOrDefault("group", map.getOrDefault("entity", ""))).toLowerCase();
            if (groupKey.contains("sales")) {
                activeParent = "salesorder";
            } else if (groupKey.contains("purchase_request") || groupKey.contains("purchaserequest")) {
                activeParent = "purchase_request";
            } else if (groupKey.contains("invoice")) {
                activeParent = "invoice";
            } else if (groupKey.contains("bill")) {
                activeParent = "bill";
            } else if (groupKey.contains("purchase")) {
                activeParent = "purchaseorder";
            }

            Object entity = map.get("entity");
            if (entity instanceof String && ((String) entity).startsWith("cm_") && seen.add((String) entity)) {
                if (map.containsKey("parent_entity_type")) {
                    map.put("_parent_entity", String.valueOf(map.get("parent_entity_type")));
                } else if (map.containsKey("parent_entity")) {
                    map.put("_parent_entity", String.valueOf(map.get("parent_entity")));
                } else if (!activeParent.isEmpty()) {
                    map.put("_parent_entity", activeParent);
                }
                out.add(map);
            }

            for (Map.Entry<String, Object> entry : map.entrySet()) {
                if (entry.getKey().contains("sub_module") || entry.getKey().contains("submodule")) {
                    if (entry.getValue() instanceof List) {
                        for (Object sm : (List<?>) entry.getValue()) scanForSubmodules(sm, activeParent, seen, out);
                    }
                } else {
                    scanForSubmodules(entry.getValue(), activeParent, seen, out);
                }
            }
        } else if (obj instanceof List) {
            for (Object item : (List<?>) obj) scanForSubmodules(item, currentParent, seen, out);
        }
    }
}
