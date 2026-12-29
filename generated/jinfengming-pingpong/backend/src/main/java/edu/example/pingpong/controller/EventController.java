package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.service.EventService;
import edu.example.pingpong.service.RegistrationService;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/events")
public class EventController {
    private final EventService eventService;
    private final RegistrationService registrationService;

    public EventController(EventService eventService, RegistrationService registrationService) {
        this.eventService = eventService;
        this.registrationService = registrationService;
    }

    /** API-41：指定赛事已通过报名下拉（仅 admin/staff）。 */
    @GetMapping("/{id}/registrations/options")
    public ApiResponse<List<Map<String, Object>>> registrationOptions(@PathVariable long id) {
        return ApiResponse.ok(registrationService.options(id));
    }

    @GetMapping
    public ApiResponse<PageData<Map<String, Object>>> list(@RequestParam(required = false) Integer page,
                                                           @RequestParam(required = false) Integer pageSize,
                                                           @RequestParam(required = false) String keyword,
                                                           @RequestParam(required = false) String status,
                                                           @RequestParam(required = false) Long collegeId,
                                                           @RequestParam(required = false) String sort,
                                                           @RequestParam(required = false) String order) {
        return ApiResponse.ok(eventService.list(page, pageSize, keyword, status, collegeId, sort, order));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(@PathVariable long id) {
        return ApiResponse.ok(eventService.get(id));
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> create(@RequestBody Map<String, Object> body) {
        return ApiResponse.ok(eventService.create(body));
    }

    @PutMapping("/{id}")
    public ApiResponse<Map<String, Object>> update(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(eventService.update(id, body));
    }

    @PatchMapping("/{id}")
    public ApiResponse<Map<String, Object>> patch(@PathVariable long id, @RequestBody Map<String, Object> body) {
        if (body.containsKey("status")) return ApiResponse.ok(eventService.patchStatus(id, body));
        return ApiResponse.ok(eventService.update(id, body));
    }

    @PatchMapping("/{id}/status")
    public ApiResponse<Map<String, Object>> patchStatus(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(eventService.patchStatus(id, body));
    }
}
