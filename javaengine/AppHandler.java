package javaengine;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class AppHandler implements HttpHandler {

    private static final ExecutorService EXECUTOR = Executors.newCachedThreadPool();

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
                sendHtml(exchange, 200, UiTemplate.UI_TEMPLATE);
            } else if (path.equals("/api/config")) {
                String cfgContent = "{}";
                try {
                    if (Files.exists(Paths.get(AppState.CONFIG_FILE))) {
                        cfgContent = Files.readString(Paths.get(AppState.CONFIG_FILE), StandardCharsets.UTF_8);
                    }
                } catch (Exception ignored) {}
                sendCors(exchange, 200, cfgContent);
            } else if (path.equals("/api/status")) {
                Map<String, Object> resp = new HashMap<>();
                synchronized (AppState.STATE_LOCK) {
                    resp.put("is_running", AppState.isRunning);
                    resp.put("progress", AppState.progress);
                    resp.put("status_text", AppState.statusText);
                    resp.put("logs", new ArrayList<>(AppState.logs));
                    resp.put("stats", new HashMap<>(AppState.stats));
                    resp.putAll(AppState.discoveredData);
                }
                sendCors(exchange, 200, SimpleJson.serialize(resp));
            }
        } else if ("POST".equalsIgnoreCase(method)) {
            String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            Map<String, Object> req = (Map<String, Object>) SimpleJson.parse(body);

            if (path.equals("/api/config")) {
                try {
                    Files.writeString(Paths.get(AppState.CONFIG_FILE), body, StandardCharsets.UTF_8);
                    sendCors(exchange, 200, "{\"status\":\"success\"}");
                } catch (Exception e) {
                    sendCors(exchange, 500, "{\"status\":\"error\",\"message\":\"" + e.getMessage() + "\"}");
                }
            } else if (path.equals("/api/discover")) {
                EXECUTOR.submit(() -> DiscoveryService.discoverMasterMetadata(req));
                sendCors(exchange, 200, "{\"status\":\"started\"}");
            } else if (path.equals("/api/replicate")) {
                synchronized (AppState.STATE_LOCK) {
                    if (AppState.isRunning) {
                        sendCors(exchange, 200, "{\"status\":\"error\",\"message\":\"Replication already running.\"}");
                        return;
                    }
                    AppState.isRunning = true;
                    AppState.progress = 5;
                    AppState.statusText = "Replication running...";
                    AppState.stats.clear();
                }
                EXECUTOR.submit(() -> ReplicationService.executeReplication(req));
                sendCors(exchange, 200, "{\"status\":\"started\"}");
            } else if (path.equals("/api/logs/clear")) {
                synchronized (AppState.STATE_LOCK) {
                    AppState.logs.clear();
                }
                sendCors(exchange, 200, "{\"status\":\"success\"}");
            } else if (path.equals("/api/stop")) {
                synchronized (AppState.STATE_LOCK) {
                    if (AppState.isRunning) {
                        AppState.isStopRequested = true;
                        AppState.statusText = "Stopping process...";
                        AppState.logMessage("User requested execution stop. Cancelling operations...", "warning");
                    }
                }
                sendCors(exchange, 200, "{\"status\":\"stopping\"}");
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
