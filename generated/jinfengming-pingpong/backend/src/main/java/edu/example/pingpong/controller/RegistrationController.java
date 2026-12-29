package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.service.RegistrationService;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/api/registrations")
public class RegistrationController {
    private final RegistrationService registrationService;

    public RegistrationController(RegistrationService registrationService) {
        this.registrationService = registrationService;
    }

    @GetMapping
    public ApiResponse<PageData<Map<String, Object>>> list(@RequestParam(required = false) Integer page,
                                                           @RequestParam(required = false) Integer pageSize,
                                                           @RequestParam(required = false) Long eventId,
                                                           @RequestParam(required = false) String status,
                                                           @RequestParam(required = false) Long userId,
                                                           @RequestParam(required = false) String sort,
                                                           @RequestParam(required = false) String order) {
        return ApiResponse.ok(registrationService.list(page, pageSize, eventId, status, userId, sort, order));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(@PathVariable long id) {
        return ApiResponse.ok(registrationService.get(id));
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> create(@RequestBody Map<String, Object> body,
                                                   @RequestHeader(value = "X-Idempotency-Key", required = false) String key1,
                                                   @RequestHeader(value = "Idempotency-Key", required = false) String key2) {
        return ApiResponse.ok(registrationService.create(body, key1 != null ? key1 : key2));
    }

    @PatchMapping("/{id}")
    public ApiResponse<Map<String, Object>> patch(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(registrationService.patchStatus(id, body));
    }

    @PatchMapping("/{id}/status")
    public ApiResponse<Map<String, Object>> patchStatus(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(registrationService.patchStatus(id, body));
    }
}
