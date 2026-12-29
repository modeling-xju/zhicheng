package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.Masks;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.Event;
import edu.example.pingpong.entity.University;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.mapper.UniversityMapper;
import edu.example.pingpong.mapper.UserMapper;
import edu.example.pingpong.security.AuthContext;
import edu.example.pingpong.security.Authz;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.time.format.DateTimeParseException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Service
public class EventService {
    private static final Set<String> FORMATS = Set.of("single_elimination", "round_robin");
    private static final Set<String> STATUSES = Set.of("draft", "open", "ongoing", "finished");
    private static final Set<String> SORTS = Set.of("startTime", "createdAt", "name");
    private static final Map<String, String> NEXT = Map.of("draft", "open", "open", "ongoing", "ongoing", "finished");

    private final EventMapper eventMapper;
    private final UniversityMapper universityMapper;
    private final UserMapper userMapper;
    private final AuditService auditService;

    public EventService(EventMapper eventMapper, UniversityMapper universityMapper,
                        UserMapper userMapper, AuditService auditService) {
        this.eventMapper = eventMapper;
        this.universityMapper = universityMapper;
        this.userMapper = userMapper;
        this.auditService = auditService;
    }

    public PageData<Map<String, Object>> list(Integer page, Integer pageSize, String keyword, String status,
                                              Long collegeId, String sort, String order) {
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        String sortCol = sort == null || sort.isBlank() ? "startTime" : sort;
        if (!SORTS.contains(sortCol)) throw Biz.badRequest("排序字段不在白名单：" + sortCol);
        QueryWrapper<Event> wrapper = Wrappers.query();
        if (keyword != null && !keyword.isBlank()) {
            String kw = keyword.trim();
            wrapper.and(w -> w.like("name", kw).or().like("location", kw));
        }
        if (status != null && !status.isBlank()) {
            if (!STATUSES.contains(status)) throw Biz.badRequest("status 仅支持 draft/open/ongoing/finished");
            wrapper.eq("status", status);
        }
        if (collegeId != null) wrapper.eq("college_id", collegeId);
        boolean asc = "asc".equalsIgnoreCase(order);
        String dbCol = switch (sortCol) {
            case "createdAt" -> "created_at";
            case "name" -> "name";
            default -> "start_time";
        };
        wrapper.orderBy(true, asc, dbCol);
        List<Event> all = eventMapper.selectList(wrapper);
        List<Map<String, Object>> rows = all.stream().map(this::view).toList();
        return CollegeService.slice(rows, p, size);
    }

    public Map<String, Object> get(long id) {
        return view(find(id));
    }

    @Transactional
    public Map<String, Object> create(Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        Event e = new Event();
        e.setName(Req.str(body, "name", 120));
        e.setCollegeId(requireCollege(body));
        e.setLocation(Req.str(body, "location", 160));
        e.setStartTime(parseTime(Req.str(body, "startTime", 40), "startTime"));
        e.setEndTime(parseTime(Req.str(body, "endTime", 40), "endTime"));
        if (!e.getEndTime().isAfter(e.getStartTime())) throw Biz.badRequest("endTime 必须晚于 startTime");
        e.setFormat(validateFormat(Req.str(body, "format", 32)));
        e.setStatus("draft");
        e.setCreatedBy(op.id());
        eventMapper.insert(e);
        auditService.log(op, "create", "events", e.getId(), "新增赛事 " + e.getName());
        return view(find(e.getId()));
    }

    @Transactional
    public Map<String, Object> update(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        Event e = find(id);
        if ("finished".equals(e.getStatus())) throw Biz.unprocessable("已结束赛事关键字段不可修改");
        if (body.containsKey("name")) e.setName(Req.str(body, "name", 120));
        if (body.containsKey("collegeId")) e.setCollegeId(requireCollege(body));
        if (body.containsKey("location")) e.setLocation(Req.str(body, "location", 160));
        if (body.containsKey("startTime")) e.setStartTime(parseTime(Req.str(body, "startTime", 40), "startTime"));
        if (body.containsKey("endTime")) e.setEndTime(parseTime(Req.str(body, "endTime", 40), "endTime"));
        if (!e.getEndTime().isAfter(e.getStartTime())) throw Biz.badRequest("endTime 必须晚于 startTime");
        if (body.containsKey("format")) e.setFormat(validateFormat(Req.str(body, "format", 32)));
        eventMapper.updateById(e);
        auditService.log(op, "update", "events", e.getId(), "编辑赛事 " + e.getName());
        return view(find(id));
    }

    @Transactional
    public Map<String, Object> patchStatus(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        Event e = find(id);
        String target = Req.str(body, "status", 16);
        if (!STATUSES.contains(target)) throw Biz.badRequest("status 仅支持 draft/open/ongoing/finished");
        String allowed = NEXT.get(e.getStatus());
        if (allowed == null || !allowed.equals(target)) {
            throw Biz.unprocessable("赛事状态只能按 draft→open→ongoing→finished 正向流转");
        }
        e.setStatus(target);
        eventMapper.updateById(e);
        auditService.log(op, "update", "events", e.getId(), "赛事状态 " + e.getStatus());
        return view(find(id));
    }

    private long requireCollege(Map<String, Object> body) {
        long id = Req.lng(body, "collegeId");
        University u = universityMapper.selectById(id);
        if (u == null) throw Biz.badRequest("赛事所属高校不存在");
        return id;
    }

    private String validateFormat(String format) {
        if (!FORMATS.contains(format)) throw Biz.badRequest("format 仅支持 single_elimination/round_robin");
        return format;
    }

    private LocalDateTime parseTime(String value, String field) {
        try {
            return LocalDateTime.parse(value.trim());
        } catch (DateTimeParseException ex) {
            throw Biz.badRequest(field + " 需为 ISO 本地时间，例如 2026-09-15T09:00:00");
        }
    }

    public Event find(long id) {
        Event e = eventMapper.selectById(id);
        if (e == null) throw Biz.notFound("赛事不存在");
        return e;
    }

    public Map<String, Object> view(Event e) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", e.getId());
        m.put("name", e.getName());
        m.put("collegeId", e.getCollegeId());
        University u = universityMapper.selectById(e.getCollegeId());
        m.put("collegeName", u == null ? null : u.getName());
        m.put("startTime", e.getStartTime());
        m.put("endTime", e.getEndTime());
        m.put("location", e.getLocation());
        m.put("format", e.getFormat());
        m.put("status", e.getStatus());
        m.put("createdBy", e.getCreatedBy());
        User creator = e.getCreatedBy() == null ? null : userMapper.selectById(e.getCreatedBy());
        m.put("createdByNameMasked", creator == null ? null : creator.getRealNameMasked());
        m.put("createdAt", e.getCreatedAt());
        m.put("updatedAt", e.getUpdatedAt());
        return m;
    }
}
