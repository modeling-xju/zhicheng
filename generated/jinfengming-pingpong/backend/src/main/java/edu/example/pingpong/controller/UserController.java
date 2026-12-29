package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.service.UserService;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/api/users")
public class UserController {
    private final UserService userService;

    public UserController(UserService userService) {
        this.userService = userService;
    }

    @GetMapping
    public ApiResponse<PageData<Map<String, Object>>> list(@RequestParam(required = false) Integer page,
                                                           @RequestParam(required = false) Integer pageSize,
                                                           @RequestParam(required = false) String keyword,
                                                           @RequestParam(required = false) String role,
                                                           @RequestParam(required = false) Long collegeId,
                                                           @RequestParam(required = false) String status,
                                                           @RequestParam(required = false) String sort,
                                                           @RequestParam(required = false) String order) {
        return ApiResponse.ok(userService.list(page, pageSize, keyword, role, collegeId, status, sort, order));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(@PathVariable long id) {
        return ApiResponse.ok(userService.get(id));
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> create(@RequestBody Map<String, Object> body) {
        return ApiResponse.ok(userService.create(body));
    }

    @PutMapping("/{id}")
    public ApiResponse<Map<String, Object>> update(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(userService.update(id, body));
    }

    /** API-38：PUT /api/users/{id}/password（A07 契约）。 */
    @PutMapping("/{id}/password")
    public ApiResponse<Map<String, Object>> changePassword(@PathVariable long id, @RequestBody Map<String, Object> body) {
        userService.resetPassword(id, body);
        return ApiResponse.ok(Map.of("reset", true));
    }

    /** 兼容 A06 早期约定的 POST 路径；与 API-38 同义。 */
    @PostMapping("/{id}/reset-password")
    public ApiResponse<Map<String, Object>> resetPassword(@PathVariable long id, @RequestBody Map<String, Object> body) {
        userService.resetPassword(id, body);
        return ApiResponse.ok(Map.of("reset", true));
    }
}
