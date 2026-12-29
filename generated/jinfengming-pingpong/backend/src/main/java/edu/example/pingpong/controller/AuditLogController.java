package edu.example.pingpong.controller;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.ApiResponse;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.AuditLog;
import edu.example.pingpong.mapper.AuditLogMapper;
import edu.example.pingpong.security.Authz;
import org.springframework.web.bind.annotation.*;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@RestController
@RequestMapping("/api/audit-logs")
public class AuditLogController {
    private static final Set<String> SORTS = Set.of("createdAt");

    private final AuditLogMapper auditLogMapper;

    public AuditLogController(AuditLogMapper auditLogMapper) {
        this.auditLogMapper = auditLogMapper;
    }

    @GetMapping
    public ApiResponse<PageData<Map<String, Object>>> list(@RequestParam(required = false) Integer page,
                                                           @RequestParam(required = false) Integer pageSize,
                                                           @RequestParam(required = false) String action,
                                                           @RequestParam(required = false) String targetType,
                                                           @RequestParam(required = false) String result,
                                                           @RequestParam(required = false) Long operatorId,
                                                           @RequestParam(required = false) String sort,
                                                           @RequestParam(required = false) String order) {
        Authz.require("admin");
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        String sortCol = sort == null || sort.isBlank() ? "createdAt" : sort;
        if (!SORTS.contains(sortCol)) throw Biz.badRequest("排序字段不在白名单：" + sortCol);
        QueryWrapper<AuditLog> wrapper = Wrappers.query();
        if (action != null && !action.isBlank()) wrapper.eq("action", action.trim());
        if (targetType != null && !targetType.isBlank()) wrapper.eq("target_type", targetType.trim());
        if (result != null && !result.isBlank()) wrapper.eq("result", result.trim());
        if (operatorId != null) wrapper.eq("operator_id", operatorId);
        wrapper.orderBy(true, "asc".equalsIgnoreCase(order), "created_at").orderBy(true, "asc".equalsIgnoreCase(order), "id");
        List<Map<String, Object>> rows = auditLogMapper.selectList(wrapper).stream().map(this::view).toList();
        return ApiResponse.ok(edu.example.pingpong.service.CollegeService.slice(rows, p, size));
    }

    @GetMapping("/{id}")
    public ApiResponse<Map<String, Object>> get(@PathVariable long id) {
        Authz.require("admin");
        AuditLog log = auditLogMapper.selectById(id);
        if (log == null) throw Biz.notFound("审计日志不存在");
        return ApiResponse.ok(view(log));
    }

    private Map<String, Object> view(AuditLog log) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", log.getId());
        m.put("operatorId", log.getOperatorId());
        m.put("operatorMasked", log.getOperatorMasked());
        m.put("action", log.getAction());
        m.put("targetType", log.getTargetType());
        m.put("targetId", log.getTargetId());
        m.put("detail", log.getDetail());
        m.put("result", log.getResult());
        m.put("createdAt", log.getCreatedAt());
        return m;
    }
}
