package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.service.RankingService;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/api/rankings")
public class RankingController {
    private final RankingService rankingService;

    public RankingController(RankingService rankingService) {
        this.rankingService = rankingService;
    }

    @GetMapping
    public ApiResponse<PageData<Map<String, Object>>> list(@RequestParam(required = false) Integer page,
                                                           @RequestParam(required = false) Integer pageSize,
                                                           @RequestParam(required = false) Long eventId,
                                                           @RequestParam(required = false) Long collegeId,
                                                           @RequestParam(required = false) String sort,
                                                           @RequestParam(required = false) String order) {
        return ApiResponse.ok(rankingService.list(page, pageSize, eventId, collegeId, sort, order));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(@PathVariable long id) {
        return ApiResponse.ok(rankingService.get(id));
    }

    @PostMapping("/calculate")
    public ApiResponse<Map<String, Object>> calculate(@RequestBody Map<String, Object> body) {
        Object v = body == null ? null : body.get("eventId");
        if (v == null) throw edu.example.pingpong.common.Biz.badRequest("eventId 必填");
        long eventId;
        try {
            eventId = Long.parseLong(String.valueOf(v));
        } catch (NumberFormatException ex) {
            throw edu.example.pingpong.common.Biz.badRequest("eventId 必须为数字");
        }
        return ApiResponse.ok(rankingService.calculate(eventId));
    }
}
