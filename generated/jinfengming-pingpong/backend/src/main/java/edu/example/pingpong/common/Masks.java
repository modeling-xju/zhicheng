package edu.example.pingpong.common;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HexFormat;

/** PII 掩码与单向哈希：明文不落库、不返回、不写日志。 */
public final class Masks {
    private Masks() {}

    public static String name(String value) {
        if (value == null || value.isBlank()) return "***";
        String v = value.trim();
        return v.charAt(0) + "**";
    }

    public static String phone(String value) {
        if (value == null) return null;
        String digits = value.replaceAll("\\D", "");
        if (digits.length() == 11) return digits.substring(0, 3) + "****" + digits.substring(7);
        return "***";
    }

    public static String email(String value) {
        if (value == null || value.isBlank()) return null;
        int at = value.indexOf('@');
        if (at <= 0) return "***";
        String local = value.substring(0, at);
        String prefix = local.length() <= 2 ? local.substring(0, 1) : local.substring(0, 2);
        return prefix + "***" + value.substring(at);
    }

    public static String studentNo(String value) {
        if (value == null || value.isBlank()) return null;
        String v = value.trim();
        if (v.length() <= 4) return "***";
        return v.substring(0, 2) + "****" + v.substring(v.length() - 2);
    }

    public static String operator(String role, long userId) {
        return "u***" + String.format("%02d", Math.floorMod(userId, 100));
    }

    public static String sha256(String value) {
        if (value == null || value.isBlank()) return null;
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest(value.trim().getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    private static final java.util.regex.Pattern PHONE = java.util.regex.Pattern.compile("(?<!\\d)1[3-9]\\d{9}(?!\\d)");
    private static final java.util.regex.Pattern EMAIL = java.util.regex.Pattern.compile("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}");
    private static final java.util.regex.Pattern ID_CARD = java.util.regex.Pattern.compile("(?<!\\d)\\d{17}[\\dXx](?!\\d)");

    /** 公告正文禁止携带手机号/邮箱/身份证；命中返回 true。 */
    public static boolean containsPersonalData(String text) {
        if (text == null || text.isBlank()) return false;
        return PHONE.matcher(text).find() || EMAIL.matcher(text).find() || ID_CARD.matcher(text).find();
    }
}
