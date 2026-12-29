package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.service.AnnouncementService;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/api/announcements")
public class AnnouncementController {
    private final AnnouncementService announcementService;

    public AnnouncementController(AnnouncementService announcementService) {
        this.announcementService = announcementService;
    }

    @GetMapping
    public ApiResponse<PageData<Map<String, Object>>> list(@RequestParam(required = false) Integer page,
                                                           @RequestParam(required = false) Integer pageSize,
                                                           @RequestParam(required = false) Long eventId,
                                                           @RequestParam(required = false) String status,
                                                           @RequestParam(required = false) String keyword) {
        return ApiResponse.ok(announcementService.list(page, pageSize, eventId, status, keyword));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(@PathVariable long id) {
        return ApiResponse.ok(announcementService.get(id));
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> create(@RequestBody Map<String, Object> body) {
        return ApiResponse.ok(announcementService.create(body));
    }

    @PutMapping("/{id}")
    public ApiResponse<Map<String, Object>> update(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(announcementService.update(id, body));
    }

    @PatchMapping("/{id}")
    public ApiResponse<Map<String, Object>> patch(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(announcementService.patchStatus(id, body));
    }

    @PatchMapping("/{id}/status")
    public ApiResponse<Map<String, Object>> patchStatus(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(announcementService.patchStatus(id, body));
    }
}
