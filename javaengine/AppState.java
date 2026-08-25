package javaengine;

import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;

public class AppState {

    public static final Object STATE_LOCK = new Object();
    public static boolean isRunning = false;
    public static volatile boolean isStopRequested = false;
    public static int progress = 0;
    public static String statusText = "Ready";
    public static final List<Map<String, String>> logs = new ArrayList<>();
    public static final Map<String, Integer> stats = new ConcurrentHashMap<>();
    public static final Map<String, List<Map<String, Object>>> discoveredData = new ConcurrentHashMap<>();

    public static final String CONFIG_FILE = "config.json";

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
}
