package edu.example.pingpong.common;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.Map;

/** 轻量请求体字段读取与校验（统一抛 40001）。 */
public final class Req {
    private Req() {}

    public static Map<String, Object> map(Object body) {
        if (body instanceof Map<?, ?> m) {
            @SuppressWarnings("unchecked")
            Map<String, Object> cast = (Map<String, Object>) m;
            return cast;
        }
        throw Biz.badRequest("请求体必须为 JSON 对象");
    }

    public static String str(Map<String, Object> body, String key, int maxLen) {
        Object raw = body == null ? null : body.get(key);
        if (raw == null || raw.toString().isBlank()) throw Biz.badRequest("缺少参数：" + key);
        String value = raw.toString().trim();
        if (value.length() > maxLen) throw Biz.badRequest(key + " 长度不能超过 " + maxLen);
        return value;
    }

    public static String optStr(Map<String, Object> body, String key, int maxLen) {
        Object raw = body == null ? null : body.get(key);
        if (raw == null || raw.toString().isBlank()) return null;
        String value = raw.toString().trim();
        if (value.length() > maxLen) throw Biz.badRequest(key + " 长度不能超过 " + maxLen);
        return value;
    }

    public static Long lng(Map<String, Object> body, String key) {
        Object raw = body == null ? null : body.get(key);
        if (raw == null || raw.toString().isBlank()) throw Biz.badRequest("缺少参数：" + key);
        return parseLong(raw, key);
    }

    public static Long optLng(Map<String, Object> body, String key) {
        Object raw = body == null ? null : body.get(key);
        if (raw == null || raw.toString().isBlank()) return null;
        return parseLong(raw, key);
    }

    private static Long parseLong(Object raw, String key) {
        try {
            return Long.parseLong(raw.toString().trim());
        } catch (NumberFormatException e) {
            throw Biz.badRequest(key + " 必须为整数");
        }
    }

    public static Integer integer(Map<String, Object> body, String key, int min) {
        Long value = lng(body, key);
        if (value < min || value > Integer.MAX_VALUE) throw Biz.badRequest(key + " 必须为不小于 " + min + " 的整数");
        return value.intValue();
    }

    public static int intVal(Map<String, Object> body, String key, int min, int max) {
        Long value = lng(body, key);
        if (value < min || value > max) throw Biz.badRequest(key + " 必须为 " + min + "-" + max + " 的整数");
        return value.intValue();
    }

    public static Integer optInt(Map<String, Object> body, String key, int min) {
        Long value = optLng(body, key);
        if (value == null) return null;
        if (value < min || value > Integer.MAX_VALUE) throw Biz.badRequest(key + " 必须为不小于 " + min + " 的整数");
        return value.intValue();
    }

    public static LocalDateTime dt(Map<String, Object> body, String key) {
        Object raw = body == null ? null : body.get(key);
        if (raw == null || raw.toString().isBlank()) throw Biz.badRequest("缺少参数：" + key);
        return parseDateTime(raw.toString().trim(), key);
    }

    public static LocalDateTime optDt(Map<String, Object> body, String key) {
        Object raw = body == null ? null : body.get(key);
        if (raw == null || raw.toString().isBlank()) return null;
        return parseDateTime(raw.toString().trim(), key);
    }

    public static LocalDateTime parseDateTime(String text, String key) {
        String value = text.trim().replace(' ', 'T');
        try {
            return LocalDateTime.parse(value, DateTimeFormatter.ISO_LOCAL_DATE_TIME);
        } catch (DateTimeParseException ignored) {
            try {
                return LocalDate.parse(value, DateTimeFormatter.ISO_LOCAL_DATE).atStartOfDay();
            } catch (DateTimeParseException e) {
                throw Biz.badRequest(key + " 必须为 ISO-8601 日期时间，如 2026-03-01T09:00:00");
            }
        }
    }

    public static int page(Integer page) {
        return page == null || page < 1 ? 1 : page;
    }

    public static int pageSize(Integer size) {
        if (size == null || size < 1) return 10;
        return Math.min(size, 100);
    }
}
