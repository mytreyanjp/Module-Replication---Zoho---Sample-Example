package javaengine;

import java.util.*;

public class SimpleJson {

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
