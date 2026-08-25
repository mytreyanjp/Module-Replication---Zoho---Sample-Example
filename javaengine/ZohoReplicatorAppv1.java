import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;

import java.io.*;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.time.Duration;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.concurrent.*;

public class ZohoReplicatorAppv1 {

    // --- Core HttpClient & Thread Pool ---
    private static final HttpClient HTTP_CLIENT = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(15))
            .followRedirects(HttpClient.Redirect.NORMAL)
            .build();

    private static final ExecutorService EXECUTOR = Executors.newCachedThreadPool();
    private static final String CONFIG_FILE = "config.json";

    // --- Global Job State ---
    public static final Object STATE_LOCK = new Object();
    public static boolean isRunning = false;
    public static int progress = 0;
    public static String statusText = "Ready";
    public static final List<Map<String, String>> logs = new ArrayList<>();
    public static final Map<String, Integer> stats = new ConcurrentHashMap<>();

    public static final Map<String, List<Map<String, Object>>> discoveredData = new ConcurrentHashMap<>();

    public static void logMessage(String msg, String level) {
        String timestamp = "[" + LocalTime.now().format(DateTimeFormatter.ofPattern("HH:mm:ss")) + "]";
        Map<String, String> entry = new HashMap<>();
        entry.put("timestamp", timestamp);
        entry.put("text", msg);
        entry.put("level", level);
        synchronized (STATE_LOCK) {
            logs.add(entry);
            if (logs.size() > 1000) {
                logs.subList(0, logs.size() - 1000).clear();
            }
        }
        System.out.println(timestamp + " [" + level.toUpperCase() + "] " + msg);
    }

    // --- Module Descriptor Definition ---
    public static class ModuleDescriptor {
        public final String key;
        public final String displayName;
        public final String apiEndpoint;
        public final String rootListKey;
        public final String rootItemKey;
        public final String idKey;
        public final String nameKey;
        public final boolean isSubmodule;
        public final String parentEntity;

        public ModuleDescriptor(String key, String displayName, String apiEndpoint, String rootListKey,
                                String rootItemKey, String idKey, String nameKey, boolean isSubmodule, String parentEntity) {
            this.key = key;
            this.displayName = displayName;
            this.apiEndpoint = apiEndpoint;
            this.rootListKey = rootListKey;
            this.rootItemKey = rootItemKey;
            this.idKey = idKey;
            this.nameKey = nameKey;
            this.isSubmodule = isSubmodule;
            this.parentEntity = parentEntity;
        }
    }

    public static final List<ModuleDescriptor> MODULES = List.of(
            new ModuleDescriptor("tags", "Reporting Tags", "reportingtags", "reporting_tags", "tag", "tag_id", "tag_name", false, ""),
            new ModuleDescriptor("units", "Units of Measurement", "units", "units", "unit", "unit_id", "name", false, ""),
            new ModuleDescriptor("locations", "Locations", "locations", "locations", "location", "location_id", "location_name", false, "branch"),
            new ModuleDescriptor("assets", "Fixed Assets", "fixedassets", "fixedassets", "fixedasset", "asset_id", "asset_name", false, "fixed_asset"),
            new ModuleDescriptor("pos", "Purchase Orders Submodules", "purchaseorders", "purchaseorders", "purchaseorder", "purchaseorder_id", "purchaseorder_number", true, "purchaseorder"),
            new ModuleDescriptor("sos", "Sales Orders Submodules", "salesorders", "salesorders", "salesorder", "salesorder_id", "salesorder_number", true, "salesorder"),
            new ModuleDescriptor("invoices", "Invoices Submodules", "invoices", "invoices", "invoice", "invoice_id", "invoice_number", true, "invoice"),
            new ModuleDescriptor("bills", "Bills Submodules", "bills", "bills", "bill", "bill_id", "bill_number", true, "bill"),
            new ModuleDescriptor("prs", "Purchase Requests Submodules", "purchaserequests", "purchaserequests", "purchase_request", "purchase_request_id", "purchase_request_number", true, "purchase_request")
    );

    // --- Header Construction ---
    public static Map<String, String> buildHeaders(String cookie, String domain, String service, String orgId) {
        Map<String, String> headers = new HashMap<>();
        if (cookie == null) cookie = "";
        cookie = cookie.replaceAll("[\\r\\n]+", " ").trim();

        String csrf = "";
        if (cookie.contains("zomcscook=")) {
            csrf = "zomcsparam=" + cookie.split("zomcscook=")[1].split(";")[0].trim();
        } else if (cookie.contains("CSRF_TOKEN=")) {
            csrf = "zomcsparam=" + cookie.split("CSRF_TOKEN=")[1].split(";")[0].trim();
        } else if (cookie.contains("CT_CSRF_TOKEN=")) {
            csrf = "zomcsparam=" + cookie.split("CT_CSRF_TOKEN=")[1].split(";")[0].trim();
        }
        headers.put("Cookie", cookie);
        if (!csrf.isEmpty()) {
            headers.put("X-ZCSRF-TOKEN", csrf);
        }
        headers.put("Accept", "application/json, text/plain, */*");
        headers.put("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36");
        headers.put("X-Requested-With", "XMLHttpRequest");
        
        String s = (service != null && !service.isEmpty()) ? service : "erp";
        String d = (domain != null && !domain.isEmpty()) ? domain : "zoho.in";
        if (orgId != null && !orgId.isEmpty()) {
            headers.put("Referer", "https://" + s + "." + d + "/app/" + orgId + "#/settings/units");
        }
        return headers;
    }

    // --- Unified Core HTTP Dispatcher ---
    public static class ApiResponse {
        public final int statusCode;
        public final String body;
        public final Map<String, Object> json;

        public ApiResponse(int statusCode, String body) {
            this.statusCode = statusCode;
            this.body = body;
            Object parsed = SimpleJson.parse(body);
            this.json = (parsed instanceof Map) ? (Map<String, Object>) parsed : new HashMap<>();
        }

        public boolean isSuccess() {
            int code = (json.get("code") instanceof Number) ? ((Number) json.get("code")).intValue() : -1;
            return (statusCode == 200 || statusCode == 201) && code == 0;
        }

        public String getMessage() {
            return json.getOrDefault("message", body.length() > 200 ? body.substring(0, 200) : body).toString();
        }
    }

    public static ApiResponse sendRequest(String method, String url, Map<String, String> headers, String body, String contentType) {
        for (int attempt = 0; attempt < 5; attempt++) {
            try {
                HttpRequest.Builder builder = HttpRequest.newBuilder()
                        .uri(URI.create(url))
                        .timeout(Duration.ofSeconds(30));

                headers.forEach(builder::header);
                if (contentType != null) builder.header("Content-Type", contentType);

                if ("POST".equalsIgnoreCase(method)) {
                    builder.POST(HttpRequest.BodyPublishers.ofString(body == null ? "" : body, StandardCharsets.UTF_8));
                } else if ("PUT".equalsIgnoreCase(method)) {
                    builder.PUT(HttpRequest.BodyPublishers.ofString(body == null ? "" : body, StandardCharsets.UTF_8));
                } else {
                    builder.GET();
                }

                HttpResponse<String> resp = HTTP_CLIENT.send(builder.build(), HttpResponse.BodyHandlers.ofString());
                ApiResponse res = new ApiResponse(resp.statusCode(), resp.body());

                if (res.statusCode == 429 || res.getMessage().contains("exceeded the maximum number of requests per minute")) {
                    int waitSec = 5 * (attempt + 1);
                    logMessage("Rate limit reached. Pausing for " + waitSec + "s (Attempt " + (attempt + 1) + "/5)...", "warning");
                    Thread.sleep(waitSec * 1000L);
                    continue;
                }
                return res;
            } catch (Exception e) {
                if (attempt == 4) return new ApiResponse(500, "{\"code\":-1,\"message\":\"" + e.getMessage() + "\"}");
                try { Thread.sleep(2000); } catch (InterruptedException ignored) {}
            }
        }
        return new ApiResponse(500, "{\"code\":-1,\"message\":\"Max retries exceeded\"}");
    }

    // --- Unified Fetch Function ---
    public static List<Map<String, Object>> fetchData(ModuleDescriptor desc, String domain, String service, String orgId, Map<String, String> headers) {
        List<Map<String, Object>> results = new ArrayList<>();
        int page = 1;
        boolean hasMore = true;

        while (hasMore && page <= 10) {
            String url = String.format("https://%s.%s/api/v3/%s?organization_id=%s&page=%d&per_page=200", service, domain, desc.apiEndpoint, orgId, page);
            ApiResponse res = sendRequest("GET", url, headers, null, null);
            if (res.statusCode != 200 || !res.isSuccess()) {
                if (desc.key.equals("tags")) {
                    String altUrl = String.format("https://%s.%s/api/v3/tags?organization_id=%s&page=%d&per_page=200", service, domain, orgId, page);
                    ApiResponse res2 = sendRequest("GET", altUrl, headers, null, null);
                    if (res2.isSuccess()) {
                        res = res2;
                    } else {
                        logMessage("Failed to fetch " + desc.displayName + " from Org " + orgId + ": HTTP " + res.statusCode + " - " + res.getMessage(), "error");
                        break;
                    }
                } else {
                    logMessage("Failed to fetch " + desc.displayName + " from Org " + orgId + ": HTTP " + res.statusCode + " - " + res.getMessage(), "error");
                    break;
                }
            }

            List<Object> rawList = (List<Object>) res.json.get(desc.rootListKey);
            if (rawList == null && desc.key.equals("tags")) rawList = (List<Object>) res.json.get("tags");
            if (rawList == null && desc.key.equals("prs")) rawList = (List<Object>) res.json.get("purchase_requests");

            if (rawList != null) {
                for (Object item : rawList) {
                    if (item instanceof Map) results.add((Map<String, Object>) item);
                }
            }

            Map<String, Object> pageCtx = (Map<String, Object>) res.json.get("page_context");
            if (pageCtx != null && pageCtx.get("has_more_page") instanceof Boolean) {
                hasMore = (Boolean) pageCtx.get("has_more_page");
            } else {
                hasMore = false;
            }
            page++;
        }
        return results;
    }

    // --- Fetch Module Custom Fields / Layout Definition ---
    public static List<Map<String, Object>> fetchFields(String entity, String domain, String service, String orgId, Map<String, String> headers) {
        if (entity == null || entity.isEmpty()) return List.of();
        String url = String.format("https://%s.%s/api/v3/settings/fields?organization_id=%s&entity=%s", service, domain, orgId, entity);
        ApiResponse res = sendRequest("GET", url, headers, null, null);
        if (res.isSuccess() && res.json.get("fields") instanceof List) {
            List<Map<String, Object>> fields = new ArrayList<>();
            for (Object o : (List<?>) res.json.get("fields")) {
                if (o instanceof Map) fields.add((Map<String, Object>) o);
            }
            return fields;
        }
        return List.of();
    }

    // --- Discover Submodules via Roles ---
    public static List<Map<String, Object>> discoverSubmodules(String domain, String service, String orgId, Map<String, String> headers) {
        List<Map<String, Object>> submodules = new ArrayList<>();
        String url = String.format("https://%s.%s/api/v3/roles/editpage?organization_id=%s", service, domain, orgId);
        ApiResponse res = sendRequest("GET", url, headers, null, null);
        if (res.isSuccess()) {
            Set<String> seen = new HashSet<>();
            scanForSubmodules(res.json.get("data"), seen, submodules);
        } else {
            logMessage("Failed to discover Submodules from Master Org " + orgId + ": HTTP " + res.statusCode + " - " + res.getMessage(), "error");
        }
        return submodules;
    }

    private static void scanForSubmodules(Object obj, Set<String> seen, List<Map<String, Object>> out) {
        if (obj instanceof Map) {
            Map<String, Object> map = (Map<String, Object>) obj;
            Object entity = map.get("entity");
            if (entity instanceof String && ((String) entity).startsWith("cm_") && seen.add((String) entity)) {
                out.add(map);
            }
            for (Map.Entry<String, Object> entry : map.entrySet()) {
                if (entry.getKey().contains("sub_module") || entry.getKey().contains("submodule")) {
                    if (entry.getValue() instanceof List) {
                        for (Object sm : (List<?>) entry.getValue()) scanForSubmodules(sm, seen, out);
                    }
                } else {
                    scanForSubmodules(entry.getValue(), seen, out);
                }
            }
        } else if (obj instanceof List) {
            for (Object item : (List<?>) obj) scanForSubmodules(item, seen, out);
        }
    }

    // --- Custom Field Sync ---
    public static void syncCustomFields(String entity, String masterDomain, String childDomain, String service, String mOrg, String cOrg, Map<String, String> hM, Map<String, String> hC) {
        String urlM = String.format("https://%s.%s/api/v3/settings/fields?organization_id=%s&entity=%s", service, masterDomain, mOrg, entity);
        ApiResponse resM = sendRequest("GET", urlM, hM, null, null);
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
        ApiResponse resC = sendRequest("GET", urlC, hC, null, null);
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

            ApiResponse postRes = sendRequest("POST", urlC, hC, SimpleJson.serialize(payload), "application/json");
            if (postRes.isSuccess()) {
                logMessage("Created Custom Field '" + label + "' (" + dt + ") for entity " + entity + " in Child Org " + cOrg, "success");
            } else {
                logMessage("Failed to create Custom Field '" + label + "' for " + entity + ": " + postRes.getMessage(), "error");
            }
        }
    }

    // --- Tag Hierarchy & Options Replication ---
    public static void syncTagOptions(String tagId, String childTagId, String mDomain, String cDomain, String service, String mOrg, String cOrg, Map<String, String> hM, Map<String, String> hC) {
        String mOptUrl = String.format("https://%s.%s/api/v3/reportingtags/options?organization_id=%s&tag_id=%s", service, mDomain, mOrg, tagId);
        ApiResponse resM = sendRequest("GET", mOptUrl, hM, null, null);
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
                sendRequest("POST", postUrl, hC, SimpleJson.serialize(payload), "application/json");
            }
        }
    }

    // --- 5-Step Submodule Definition Sync ---
    public static void syncSubmoduleDefinition(String parentEntity, String submodApi, String cDomain, String service, String cOrg, Map<String, String> hC) {
        String submodName = submodApi.replace("_", " ");
        submodName = Character.toUpperCase(submodName.charAt(0)) + submodName.substring(1);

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
        ApiResponse postRes = sendRequest("POST", url, hC, formBody, "application/x-www-form-urlencoded; charset=UTF-8");

        if (postRes.isSuccess() || postRes.getMessage().contains("already exists") || postRes.getMessage().contains("duplicate")) {
            logMessage("Submodule definition '" + submodName + "' (" + submodApi + ") configured in Child Org " + cOrg, "success");
            String rolesUrl = String.format("https://%s.%s/api/v3/roles?organization_id=%s", service, cDomain, cOrg);
            ApiResponse rolesRes = sendRequest("GET", rolesUrl, hC, null, null);
            if (rolesRes.isSuccess() && rolesRes.json.get("roles") instanceof List) {
                for (Object rObj : (List<?>) rolesRes.json.get("roles")) {
                    String rid = String.valueOf(((Map<?, ?>) rObj).get("role_id"));
                    String rDetUrl = String.format("https://%s.%s/api/v3/roles/%s?organization_id=%s", service, cDomain, rid, cOrg);
                    ApiResponse rDetRes = sendRequest("GET", rDetUrl, hC, null, null);
                    if (rDetRes.isSuccess()) {
                        Map<String, Object> rDet = (Map<String, Object>) rDetRes.json.get("role");
                        List<Map<String, Object>> perms = (List<Map<String, Object>>) rDet.get("permissions");
                        if (perms == null) perms = new ArrayList<>();
                        perms.add(Map.of("entity", submodApi, "can_view", true, "can_create", true, "can_edit", true, "can_delete", true));
                        sendRequest("PUT", rDetUrl, hC, SimpleJson.serialize(Map.of("permissions", perms)), "application/json");
                    }
                }
            }
            String wbUrl = String.format("https://%s.%s/api/v3/workbenches/customize?organization_id=%s", service, cDomain, cOrg);
            String parentTab = parentEntity.endsWith("s") ? parentEntity : parentEntity + "s";
            Map<String, Object> wbPayload = Map.of("tabs", List.of(Map.of("api_name", submodApi, "type", "tab", "display_name", submodName, "parent_api_name", parentTab)));
            sendRequest("POST", wbUrl, hC, SimpleJson.serialize(wbPayload), "application/json");
        } else {
            String errMsg = postRes.getMessage();
            if (errMsg.toLowerCase().contains("not enabled for this organisation")) {
                logMessage("Submodule feature is disabled in Child Org " + cOrg + ". Enable Sub-modules in Settings -> Preferences in Child Org " + cOrg, "warning");
            }
            logMessage("Failed to create Submodule '" + submodName + "' under '" + parentEntity + "' in Child Org " + cOrg + ": " + errMsg + " (HTTP " + postRes.statusCode + ")", "error");
        }
    }

    // --- Unified Sync Coordinator ---
    public static void syncModule(ModuleDescriptor desc, List<Map<String, Object>> masterRecords, Set<String> selectedIds,
                                  String mDomain, String cDomain, String service, String mOrg, String cOrg,
                                  Map<String, String> hM, Map<String, String> hC, boolean syncFields, boolean syncRecords) {

        if (desc.isSubmodule) {
            for (String submodApi : selectedIds) {
                if (!submodApi.equals(desc.parentEntity)) {
                    syncSubmoduleDefinition(desc.parentEntity, submodApi, cDomain, service, cOrg, hC);
                }
            }
            if (!syncRecords) return;
        }

        if (syncFields && !desc.parentEntity.isEmpty()) {
            syncCustomFields(desc.parentEntity, mDomain, cDomain, service, mOrg, cOrg, hM, hC);
        }

        if (!syncRecords) return;

        List<Map<String, Object>> childRecords = fetchData(desc, cDomain, service, cOrg, hC);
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
                logMessage(desc.displayName + " record '" + mName + "' already exists in Child Org " + cOrg, "info");
                stats.merge(desc.key + "_updated", 1, Integer::sum);
            } else {
                String postUrl = String.format("https://%s.%s/api/v3/%s?organization_id=%s", service, cDomain, desc.apiEndpoint, cOrg);
                ApiResponse postRes = sendRequest("POST", postUrl, hC, SimpleJson.serialize(payload), "application/json");
                if (postRes.isSuccess()) {
                    logMessage("Replicated " + desc.displayName + " record '" + mName + "' in Child Org " + cOrg, "success");
                    stats.merge(desc.key + "_created", 1, Integer::sum);
                    if (desc.key.equals("tags")) {
                        Map<String, Object> createdObj = (Map<String, Object>) postRes.json.get("tag");
                        if (createdObj != null) {
                            String childTagId = String.valueOf(createdObj.get("tag_id"));
                            syncTagOptions(mid, childTagId, mDomain, cDomain, service, mOrg, cOrg, hM, hC);
                        }
                    }
                } else {
                    logMessage("Failed to replicate " + desc.displayName + " record '" + mName + "': " + postRes.getMessage(), "error");
                }
            }
        }
    }

    // --- Embedded HTTP Handler ---
    static class AppHandler implements HttpHandler {
        @Override
        public void handle(HttpExchange exchange) throws IOException {
            String path = exchange.getRequestURI().getPath();
            String method = exchange.getRequestMethod();

            if ("OPTIONS".equalsIgnoreCase(method)) {
                sendCors(exchange, 200, "");
                return;
            }

            if ("GET".equalsIgnoreCase(method)) {
                if (path.equals("/") || path.equals("/index.html")) {
                    sendHtml(exchange, 200, UI_TEMPLATE);
                } else if (path.equals("/api/config")) {
                    String cfgContent = "{}";
                    try {
                        if (Files.exists(Paths.get(CONFIG_FILE))) {
                            cfgContent = Files.readString(Paths.get(CONFIG_FILE), StandardCharsets.UTF_8);
                        }
                    } catch (Exception ignored) {}
                    sendCors(exchange, 200, cfgContent);
                } else if (path.equals("/api/status")) {
                    Map<String, Object> resp = new HashMap<>();
                    synchronized (STATE_LOCK) {
                        resp.put("is_running", isRunning);
                        resp.put("progress", progress);
                        resp.put("status_text", statusText);
                        resp.put("logs", new ArrayList<>(logs));
                        resp.put("stats", new HashMap<>(stats));
                        resp.putAll(discoveredData);
                    }
                    sendCors(exchange, 200, SimpleJson.serialize(resp));
                }
            } else if ("POST".equalsIgnoreCase(method)) {
                String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                Map<String, Object> req = (Map<String, Object>) SimpleJson.parse(body);

                if (path.equals("/api/config")) {
                    try {
                        Files.writeString(Paths.get(CONFIG_FILE), body, StandardCharsets.UTF_8);
                        sendCors(exchange, 200, "{\"status\":\"success\"}");
                    } catch (Exception e) {
                        sendCors(exchange, 500, "{\"status\":\"error\",\"message\":\"" + e.getMessage() + "\"}");
                    }
                } else if (path.equals("/api/discover")) {
                    EXECUTOR.submit(() -> {
                        String service = (String) req.getOrDefault("service", "erp");
                        String mDomain = (String) req.getOrDefault("master_domain", "zoho.in");
                        String mOrg = (String) req.getOrDefault("master_org_id", "");
                        String mCookie = (String) req.getOrDefault("master_cookie", "");

                        if (mOrg == null || mOrg.isEmpty() || mCookie == null || mCookie.isEmpty()) {
                            try {
                                if (Files.exists(Paths.get(CONFIG_FILE))) {
                                    String cfgStr = Files.readString(Paths.get(CONFIG_FILE), StandardCharsets.UTF_8);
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
                            logMessage("Discovery failed: Master Org ID or Master Cookie is missing.", "error");
                            return;
                        }

                        logMessage("Starting discovery for Master Org: " + mOrg + " (Service: " + service + ", Domain: " + mDomain + ")", "info");
                        Map<String, String> hM = buildHeaders(mCookie, mDomain, service, mOrg);

                        List<Map<String, Object>> tags = fetchData(MODULES.get(0), mDomain, service, mOrg, hM);
                        List<Map<String, Object>> units = fetchData(MODULES.get(1), mDomain, service, mOrg, hM);
                        List<Map<String, Object>> locations = fetchData(MODULES.get(2), mDomain, service, mOrg, hM);
                        List<Map<String, Object>> assets = fetchData(MODULES.get(3), mDomain, service, mOrg, hM);

                        discoveredData.put("discovered_tags", tags);
                        discoveredData.put("discovered_units", units);
                        discoveredData.put("discovered_locations", locations);
                        discoveredData.put("discovered_assets", assets);

                        discoveredData.put("discovered_fields_tags", fetchFields("reportingtags", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_units", fetchFields("units", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_locations", fetchFields("branch", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_assets", fetchFields("fixed_asset", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_pos", fetchFields("purchaseorder", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_sos", fetchFields("salesorder", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_invoices", fetchFields("invoice", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_bills", fetchFields("bill", mDomain, service, mOrg, hM));
                        discoveredData.put("discovered_fields_prs", fetchFields("purchase_request", mDomain, service, mOrg, hM));

                        List<Map<String, Object>> allSubmods = discoverSubmodules(mDomain, service, mOrg, hM);
                        List<Map<String, Object>> poSubmods = new ArrayList<>();
                        List<Map<String, Object>> soSubmods = new ArrayList<>();
                        List<Map<String, Object>> invoiceSubmods = new ArrayList<>();
                        List<Map<String, Object>> billSubmods = new ArrayList<>();
                        List<Map<String, Object>> prSubmods = new ArrayList<>();

                        for (Map<String, Object> sm : allSubmods) {
                            String ent = String.valueOf(sm.getOrDefault("entity", "")).toLowerCase();
                            String name = String.valueOf(sm.getOrDefault("entity_formatted", "")).toLowerCase();
                            if (ent.contains("invoice") || name.contains("invoice")) {
                                invoiceSubmods.add(sm);
                            } else if (ent.contains("bill") || name.contains("bill")) {
                                billSubmods.add(sm);
                            } else if (ent.contains("pr") || name.contains("request") || ent.contains("purchase_request")) {
                                prSubmods.add(sm);
                            } else if (ent.contains("so") || name.contains("sales") || name.contains("order")) {
                                soSubmods.add(sm);
                            } else {
                                poSubmods.add(sm);
                            }
                        }

                        discoveredData.put("pos_submodules", poSubmods);
                        discoveredData.put("po_submodules", poSubmods);
                        discoveredData.put("sos_submodules", soSubmods);
                        discoveredData.put("so_submodules", soSubmods);
                        discoveredData.put("invoices_submodules", invoiceSubmods);
                        discoveredData.put("invoice_submodules", invoiceSubmods);
                        discoveredData.put("bills_submodules", billSubmods);
                        discoveredData.put("bill_submodules", billSubmods);
                        discoveredData.put("prs_submodules", prSubmods);
                        discoveredData.put("pr_submodules", prSubmods);

                        logMessage(String.format("Discovery completed: Found %d Tags, %d Units, %d Locs, %d Assets, %d PO Submods, %d SO Submods, %d Invoice Submods, %d Bill Submods, %d PR Submods.",
                                tags.size(), units.size(), locations.size(), assets.size(),
                                poSubmods.size(), soSubmods.size(), invoiceSubmods.size(), billSubmods.size(), prSubmods.size()), "success");
                    });
                    sendCors(exchange, 200, "{\"status\":\"started\"}");
                } else if (path.equals("/api/replicate")) {
                    synchronized (STATE_LOCK) {
                        if (isRunning) {
                            sendCors(exchange, 200, "{\"status\":\"error\",\"message\":\"Replication already running.\"}");
                            return;
                        }
                        isRunning = true;
                        progress = 5;
                        statusText = "Replication running...";
                        stats.clear();
                    }

                    EXECUTOR.submit(() -> {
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
                                    if (Files.exists(Paths.get(CONFIG_FILE))) {
                                        String cfgStr = Files.readString(Paths.get(CONFIG_FILE), StandardCharsets.UTF_8);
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

                            Map<String, String> hM = buildHeaders(mCookie, mDomain, service, mOrg);
                            Map<String, Object> syncOpts = (Map<String, Object>) req.getOrDefault("sync_options", Map.of());
                            Map<String, Object> modToggles = (Map<String, Object>) req.getOrDefault("module_toggles", Map.of());

                            int orgIdx = 0;
                            for (String cOrg : childOrgs) {
                                if (cOrg == null || cOrg.trim().isEmpty()) continue;
                                cOrg = cOrg.trim();
                                Map<String, String> hC = buildHeaders(cCookie, cDomain, service, cOrg);
                                logMessage("--- Processing Child Org: " + cOrg + " (" + (orgIdx + 1) + "/" + childOrgs.size() + ") Domain: " + cDomain + " ---", "action");

                                for (ModuleDescriptor md : MODULES) {
                                    boolean modEnabled = Boolean.TRUE.equals(modToggles.getOrDefault(md.key, true));
                                    if (!modEnabled) {
                                        logMessage("Module '" + md.displayName + "' is deselected. Completely skipping replication.", "info");
                                        continue;
                                    }

                                    List<Map<String, Object>> mData = discoveredData.getOrDefault("discovered_" + md.key, List.of());
                                    if (md.isSubmodule) {
                                        mData = discoveredData.getOrDefault(md.key + "_submodules", List.of());
                                    }
                                    Set<String> selectedIds = new HashSet<>();
                                    Object selObj = req.get("selected_" + md.key + "_ids");
                                    if (selObj instanceof List) {
                                        for (Object id : (List<?>) selObj) selectedIds.add(String.valueOf(id));
                                    }

                                    boolean syncFields = Boolean.TRUE.equals(syncOpts.getOrDefault(md.key + "_fields", true));
                                    boolean syncRecords = Boolean.TRUE.equals(syncOpts.getOrDefault(md.key + "_records", true));

                                    syncModule(md, mData, selectedIds, mDomain, cDomain, service, mOrg, cOrg, hM, hC, syncFields, syncRecords);
                                }
                                orgIdx++;
                                synchronized (STATE_LOCK) {
                                    progress = (int) (10 + (orgIdx / (double) childOrgs.size()) * 90);
                                }
                            }
                            synchronized (STATE_LOCK) {
                                progress = 100;
                                statusText = "Completed";
                            }
                            logMessage("Multi-Org Sync Completed Successfully.", "success");
                        } catch (Exception e) {
                            logMessage("Replication error: " + e.getMessage(), "error");
                        } finally {
                            synchronized (STATE_LOCK) { isRunning = false; }
                        }
                    });
                    sendCors(exchange, 200, "{\"status\":\"started\"}");
                }
            }
        }

        private void sendHtml(HttpExchange exchange, int status, String html) throws IOException {
            exchange.getResponseHeaders().set("Content-Type", "text/html; charset=UTF-8");
            exchange.getResponseHeaders().set("Access-Control-Allow-Origin", "*");
            byte[] bytes = html.getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(status, bytes.length);
            try (OutputStream os = exchange.getResponseBody()) { os.write(bytes); }
        }

        private void sendCors(HttpExchange exchange, int status, String resp) throws IOException {
            exchange.getResponseHeaders().set("Access-Control-Allow-Origin", "*");
            exchange.getResponseHeaders().set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
            exchange.getResponseHeaders().set("Access-Control-Allow-Headers", "Content-Type");
            exchange.getResponseHeaders().set("Content-Type", "application/json; charset=UTF-8");
            byte[] bytes = resp.getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(status, bytes.length);
            try (OutputStream os = exchange.getResponseBody()) { os.write(bytes); }
        }
    }

    // --- Embedded Clean Neutral Single-Page UI ---
    private static final String UI_TEMPLATE = """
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
                        <h3>Execution Console</h3>
                        <div class="progress"><div class="fill" id="pFill"></div></div>
                        <div class="console" id="console"></div>
                        <button onclick="replicate()" style="margin-top:12px; width:100%;">Start Replication</button>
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

                setInterval(async () => {
                    try {
                        const res = await fetch('/api/status');
                        const d = await res.json();
                        document.getElementById('status').innerText = d.status_text || 'Ready';
                        document.getElementById('pFill').style.width = (d.progress || 0) + '%';
                        const c = document.getElementById('console');
                        c.innerHTML = (d.logs||[]).map(l => `<div class="log-${l.level}"><span>${l.timestamp}</span> ${l.text}</div>`).join('');
                        c.scrollTop = c.scrollHeight;
                        renderDiscoveredModules(d);
                    } catch (e) {}
                }, 1500);
            </script>
        </body>
        </html>
        """;

    // --- Robust Character-by-Character JSON Parser / Serializer ---
    public static class SimpleJson {
        public static String serialize(Object o) {
            if (o == null) return "null";
            if (o instanceof String) return "\"" + escape((String) o) + "\"";
            if (o instanceof Number || o instanceof Boolean) return o.toString();
            if (o instanceof Map) {
                StringBuilder sb = new StringBuilder("{");
                boolean first = true;
                for (Map.Entry<?, ?> e : ((Map<?, ?>) o).entrySet()) {
                    if (!first) sb.append(",");
                    sb.append("\"").append(escape(String.valueOf(e.getKey()))).append("\":").append(serialize(e.getValue()));
                    first = false;
                }
                return sb.append("}").toString();
            }
            if (o instanceof Collection) {
                StringBuilder sb = new StringBuilder("[");
                boolean first = true;
                for (Object item : (Collection<?>) o) {
                    if (!first) sb.append(",");
                    sb.append(serialize(item));
                    first = false;
                }
                return sb.append("]").toString();
            }
            return "\"" + escape(o.toString()) + "\"";
        }

        private static String escape(String s) {
            return s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "\\r");
        }

        public static Object parse(String json) {
            if (json == null || json.trim().isEmpty()) return new HashMap<String, Object>();
            json = json.trim();
            if (json.startsWith("{")) return parseObject(json);
            if (json.startsWith("[")) return parseArray(json);
            return json;
        }

        private static Map<String, Object> parseObject(String s) {
            Map<String, Object> map = new LinkedHashMap<>();
            if (s == null || !s.startsWith("{") || !s.endsWith("}")) return map;
            
            int i = 1;
            int len = s.length() - 1;
            while (i < len) {
                while (i < len && (Character.isWhitespace(s.charAt(i)) || s.charAt(i) == ',')) i++;
                if (i >= len) break;
                
                if (s.charAt(i) != '"') break;
                int keyStart = ++i;
                while (i < len && (s.charAt(i) != '"' || s.charAt(i - 1) == '\\')) i++;
                String key = s.substring(keyStart, i).replace("\\\"", "\"").replace("\\\\", "\\");
                i++;
                
                while (i < len && (Character.isWhitespace(s.charAt(i)) || s.charAt(i) == ':')) i++;
                if (i >= len) break;
                
                if (s.charAt(i) == '"') {
                    int valStart = ++i;
                    while (i < len && (s.charAt(i) != '"' || s.charAt(i - 1) == '\\')) i++;
                    String val = s.substring(valStart, i).replace("\\\"", "\"").replace("\\\\", "\\").replace("\\n", "\n").replace("\\r", "\r");
                    map.put(key, val);
                    i++;
                } else if (s.charAt(i) == '{') {
                    int depth = 1;
                    int valStart = i++;
                    while (i < len && depth > 0) {
                        if (s.charAt(i) == '{') depth++;
                        else if (s.charAt(i) == '}') depth--;
                        i++;
                    }
                    map.put(key, parseObject(s.substring(valStart, i)));
                } else if (s.charAt(i) == '[') {
                    int depth = 1;
                    int valStart = i++;
                    while (i < len && depth > 0) {
                        if (s.charAt(i) == '[') depth++;
                        else if (s.charAt(i) == ']') depth--;
                        i++;
                    }
                    map.put(key, parseArray(s.substring(valStart, i)));
                } else {
                    int valStart = i;
                    while (i < len && s.charAt(i) != ',' && s.charAt(i) != '}') i++;
                    String valStr = s.substring(valStart, i).trim();
                    if ("true".equals(valStr)) map.put(key, true);
                    else if ("false".equals(valStr)) map.put(key, false);
                    else if ("null".equals(valStr)) map.put(key, null);
                    else {
                        try { map.put(key, Double.parseDouble(valStr)); } catch (Exception e) { map.put(key, valStr); }
                    }
                }
            }
            return map;
        }

        private static List<Object> parseArray(String s) {
            List<Object> list = new ArrayList<>();
            if (s == null || !s.startsWith("[") || !s.endsWith("]")) return list;
            int i = 1;
            int len = s.length() - 1;
            while (i < len) {
                while (i < len && (Character.isWhitespace(s.charAt(i)) || s.charAt(i) == ',')) i++;
                if (i >= len) break;
                
                if (s.charAt(i) == '"') {
                    int valStart = ++i;
                    while (i < len && (s.charAt(i) != '"' || s.charAt(i - 1) == '\\')) i++;
                    String val = s.substring(valStart, i).replace("\\\"", "\"").replace("\\\\", "\\").replace("\\n", "\n").replace("\\r", "\r");
                    list.add(val);
                    i++;
                } else if (s.charAt(i) == '{') {
                    int depth = 1;
                    int valStart = i++;
                    while (i < len && depth > 0) {
                        if (s.charAt(i) == '{') depth++;
                        else if (s.charAt(i) == '}') depth--;
                        i++;
                    }
                    list.add(parseObject(s.substring(valStart, i)));
                } else if (s.charAt(i) == '[') {
                    int depth = 1;
                    int valStart = i++;
                    while (i < len && depth > 0) {
                        if (s.charAt(i) == '[') depth++;
                        else if (s.charAt(i) == ']') depth--;
                        i++;
                    }
                    list.add(parseArray(s.substring(valStart, i)));
                } else {
                    int valStart = i;
                    while (i < len && s.charAt(i) != ',' && s.charAt(i) != ']') i++;
                    String valStr = s.substring(valStart, i).trim();
                    if ("true".equals(valStr)) list.add(true);
                    else if ("false".equals(valStr)) list.add(false);
                    else if ("null".equals(valStr)) list.add(null);
                    else {
                        try { list.add(Double.parseDouble(valStr)); } catch (Exception e) { list.add(valStr); }
                    }
                }
            }
            return list;
        }
    }

    // --- Main Entrypoint ---
    public static void main(String[] args) throws IOException {
        int port = 5070;
        HttpServer server = HttpServer.create(new InetSocketAddress(port), 0);
        server.createContext("/", new AppHandler());
        server.setExecutor(EXECUTOR);
        server.start();
        System.out.println("Zoho Unified Java Replicator engine running at http://localhost:" + port + "/");
    }
}