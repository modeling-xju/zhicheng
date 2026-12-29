package edu.example.pingpong.controller;

import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.service.CollegeService;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/colleges")
public class CollegeController {
    private final CollegeService collegeService;

    public CollegeController(CollegeService collegeService) {
        this.collegeService = collegeService;
    }

    @GetMapping
    public ApiResponse<PageData<Map<String, Object>>> list(@RequestParam(required = false) Integer page,
                                                           @RequestParam(required = false) Integer pageSize,
                                                           @RequestParam(required = false) String name,
                                                           @RequestParam(required = false) String region,
                                                           @RequestParam(required = false) String status,
                                                           @RequestParam(required = false) String sort,
                                                           @RequestParam(required = false) String order) {
        return ApiResponse.ok(collegeService.list(page, pageSize, name, region, status, sort, order));
    }

    @GetMapping("/options")
    public ApiResponse<List<Map<String, Object>>> options() {
        return ApiResponse.ok(collegeService.options());
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(@PathVariable long id) {
        return ApiResponse.ok(collegeService.get(id));
    }

    @PostMapping
    public ApiResponse<Map<String, Object>> create(@RequestBody Map<String, Object> body) {
        return ApiResponse.ok(collegeService.create(body));
    }

    @PutMapping("/{id}")
    public ApiResponse<Map<String, Object>> update(@PathVariable long id, @RequestBody Map<String, Object> body) {
        return ApiResponse.ok(collegeService.update(id, body));
    }

    @DeleteMapping("/{id}")
    public ApiResponse<Map<String, Object>> delete(@PathVariable long id) {
        collegeService.delete(id);
        return ApiResponse.ok(Map.of("deleted", true));
    }
}
