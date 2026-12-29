package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;

@RestController
@RequestMapping("/api")
public class HealthController {
    private final JdbcTemplate jdbcTemplate;
    private final String appVersion;

    public HealthController(JdbcTemplate jdbcTemplate, @Value("${app.version:0.1.0}") String appVersion) {
        this.jdbcTemplate = jdbcTemplate;
        this.appVersion = appVersion;
    }

    @GetMapping("/healthz")
    public ApiResponse<Map<String, Object>> healthz() {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("status", "UP");
        m.put("timestamp", LocalDateTime.now().toString());
        m.put("service", "pingpong-backend");
        m.put("version", appVersion);
        try {
            Integer one = jdbcTemplate.queryForObject("SELECT 1", Integer.class);
            m.put("db", one != null && one == 1 ? "up" : "down");
        } catch (Exception ex) {
            m.put("db", "down");
        }
        return ApiResponse.ok(m);
    }
}
