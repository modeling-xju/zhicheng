package edu.example.pingpong.common;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/** PII 掩码与哈希的纯单元测试（不依赖 Spring/MySQL）。 */
class MasksTest {
    @Test
    void nameKeepsFirstCharOnly() {
        assertEquals("金**", Masks.name("金凤鸣"));
        assertEquals("***", Masks.name("  "));
    }

    @Test
    void phoneKeepsPrefixAndSuffix() {
        assertEquals("138****8000", Masks.phone("13800138000"));
        assertEquals("***", Masks.phone("12345"));
    }

    @Test
    void emailKeepsPrefixAndDomain() {
        assertEquals("li***@example.com", Masks.email("linda@example.com"));
        assertEquals("a***@example.com", Masks.email("a@example.com"));
        assertNull(Masks.email(""));
    }

    @Test
    void studentNoKeepsHeadAndTail() {
        assertEquals("20****63", Masks.studentNo("20232501063"));
        assertEquals("***", Masks.studentNo("1234"));
    }

    @Test
    void sha256IsStableAndTrims() {
        assertEquals(Masks.sha256("13800138000"), Masks.sha256(" 13800138000 "));
        assertEquals(64, Masks.sha256("13800138000").length());
        assertNotEquals(Masks.sha256("13800138000"), Masks.sha256("13800138001"));
        assertNull(Masks.sha256(" "));
    }

    @Test
    void personalDataDetection() {
        assertTrue(Masks.containsPersonalData("请联系 13800138000 报名"));
        assertTrue(Masks.containsPersonalData("邮箱 linda@example.com"));
        assertFalse(Masks.containsPersonalData("赛程 2026-03-01 至 2026-03-03"));
    }
}
