package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.service.StatisticsService;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/statistics")
public class StatisticsController {
    private final StatisticsService statisticsService;

    public StatisticsController(StatisticsService statisticsService) {
        this.statisticsService = statisticsService;
    }

    /** A07 兼容入口：GET /api/statistics → {participantCount,eventCount,collegeCount,matchCount,winLose}。 */
    @GetMapping
    public ApiResponse<Map<String, Object>> overview(@RequestParam(required = false) Long collegeId) {
        Map<String, Object> s = statisticsService.summary(null, collegeId);
        Map<String, Object> winLose = new java.util.LinkedHashMap<>();
        winLose.put("win", s.get("winCount"));
        winLose.put("lose", s.get("loseCount"));
        winLose.put("walkover", s.get("walkoverCount"));
        Map<String, Object> out = new java.util.LinkedHashMap<>();
        out.put("participantCount", s.get("participantCount"));
        out.put("eventCount", s.get("eventCount"));
        out.put("collegeCount", s.get("collegeCount"));
        out.put("matchCount", s.get("matchCount"));
        out.put("winLose", winLose);
        out.put("byCollege", statisticsService.byCollege());
        return ApiResponse.ok(out);
    }

    @GetMapping("/summary")
    public ApiResponse<Map<String, Object>> summary(@RequestParam(required = false) Long eventId,
                                                    @RequestParam(required = false) Long collegeId) {
        return ApiResponse.ok(statisticsService.summary(eventId, collegeId));
    }

    @GetMapping("/by-college")
    public ApiResponse<List<Map<String, Object>>> byCollege() {
        return ApiResponse.ok(statisticsService.byCollege());
    }
}
