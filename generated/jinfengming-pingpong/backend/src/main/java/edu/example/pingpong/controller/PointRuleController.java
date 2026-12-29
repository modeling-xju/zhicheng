package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.service.PointRuleService;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/point-rules")
public class PointRuleController {
    private final PointRuleService pointRuleService;

    public PointRuleController(PointRuleService pointRuleService) {
        this.pointRuleService = pointRuleService;
    }

    @GetMapping
    public ApiResponse<List<Map<String, Object>>> list() {
        return ApiResponse.ok(pointRuleService.list());
    }

    @GetMapping("/active")
    public ApiResponse<Map<String, Object>> active() {
        return ApiResponse.ok(pointRuleService.active());
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> create(@RequestBody Map<String, Object> body) {
        return ApiResponse.ok(pointRuleService.create(body));
    }

    @PatchMapping("/{id}/activate")
    public ApiResponse<Map<String, Object>> activate(@PathVariable long id) {
        return ApiResponse.ok(pointRuleService.activate(id));
    }
}
