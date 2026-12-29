package edu.example.pingpong;

import edu.example.pingpong.controller.HealthController;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.http.ResponseEntity;

import static org.junit.jupiter.api.Assertions.*;

/** 启动冒烟：Spring 上下文可加载，/api/healthz 返回 A07 契约中的 UP + timestamp。 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class ApplicationSmokeTest {
    @LocalServerPort
    int port;

    @Autowired
    TestRestTemplate restTemplate;

    @Autowired
    HealthController healthController;

    @Test
    void contextLoads() {
        assertNotNull(healthController);
    }

    @Test
    void healthzMatchesContract() {
        ResponseEntity<String> res = restTemplate.getForEntity("http://127.0.0.1:" + port + "/api/healthz", String.class);
        assertEquals(200, res.getStatusCode().value());
        String body = res.getBody();
        assertNotNull(body);
        assertTrue(body.contains("\"status\":\"UP\""), body);
        assertTrue(body.contains("\"timestamp\""), body);
        assertTrue(body.contains("\"db\":\"up\""), body);
    }
}
