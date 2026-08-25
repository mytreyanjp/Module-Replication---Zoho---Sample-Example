package javaengine;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.*;

public class ApiClient {

    private static final HttpClient HTTP_CLIENT = HttpClient.newBuilder()
            .version(HttpClient.Version.HTTP_1_1)
            .connectTimeout(Duration.ofSeconds(15))
            .followRedirects(HttpClient.Redirect.NORMAL)
            .build();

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
                    AppState.logMessage("Rate limit reached. Pausing for " + waitSec + "s (Attempt " + (attempt + 1) + "/5)...", "warning");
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
                        AppState.logMessage("Failed to fetch " + desc.displayName + " from Org " + orgId + ": HTTP " + res.statusCode + " - " + res.getMessage(), "error");
                        break;
                    }
                } else {
                    AppState.logMessage("Failed to fetch " + desc.displayName + " from Org " + orgId + ": HTTP " + res.statusCode + " - " + res.getMessage(), "error");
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

    public static List<Map<String, Object>> fetchSubmoduleRecords(String apiEndpoint, String submodApi, String rootListKey, String domain, String service, String orgId, Map<String, String> headers) {
        List<Map<String, Object>> results = new ArrayList<>();
        int page = 1;
        boolean hasMore = true;
        while (hasMore && page <= 10) {
            String url = String.format("https://%s.%s/api/v3/%s?organization_id=%s&submodule=%s&page=%d&per_page=200",
                    service, domain, apiEndpoint, orgId, submodApi, page);
            ApiResponse res = sendRequest("GET", url, headers, null, null);
            if (!res.isSuccess()) {
                break;
            }

            List<Object> rawList = (List<Object>) res.json.get(rootListKey);
            if (rawList == null && rootListKey.equals("purchaserequests")) rawList = (List<Object>) res.json.get("purchase_requests");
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
}
