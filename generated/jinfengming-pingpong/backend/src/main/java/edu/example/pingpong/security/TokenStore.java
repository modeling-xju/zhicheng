package edu.example.pingpong.security;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.security.SecureRandom;
import java.util.HexFormat;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/** 内存会话令牌：不透明随机串，TTL 到期或登出即失效；单机演示足够。 */
@Component
public class TokenStore {
    public record Session(long userId, long expiresAt) {}

    private final Map<String, Session> sessions = new ConcurrentHashMap<>();
    private final SecureRandom random = new SecureRandom();
    private final long ttlSeconds;

    public TokenStore(@Value("${app.session.ttl-seconds:7200}") long ttlSeconds) {
        this.ttlSeconds = ttlSeconds;
    }

    public String issue(long userId) {
        byte[] bytes = new byte[24];
        random.nextBytes(bytes);
        String token = HexFormat.of().formatHex(bytes);
        sessions.put(token, new Session(userId, System.currentTimeMillis() + ttlSeconds * 1000));
        return token;
    }

    public Long resolve(String token) {
        if (token == null || token.isBlank()) return null;
        Session session = sessions.get(token);
        if (session == null) return null;
        if (session.expiresAt() < System.currentTimeMillis()) {
            sessions.remove(token);
            return null;
        }
        return session.userId();
    }

    public void revoke(String token) {
        if (token != null) sessions.remove(token);
    }

    public long ttlSeconds() { return ttlSeconds; }
}
