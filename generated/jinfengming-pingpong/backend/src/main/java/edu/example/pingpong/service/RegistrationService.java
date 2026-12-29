package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.Event;
import edu.example.pingpong.entity.Registration;
import edu.example.pingpong.entity.University;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.mapper.RegistrationMapper;
import edu.example.pingpong.mapper.UniversityMapper;
import edu.example.pingpong.mapper.UserMapper;
import edu.example.pingpong.security.AuthContext;
import edu.example.pingpong.security.Authz;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

@Service
public class RegistrationService {
    private static final Set<String> STATUSES = Set.of("pending", "confirmed", "cancelled");

    private final RegistrationMapper registrationMapper;
    private final EventMapper eventMapper;
    private final UserMapper userMapper;
    private final UniversityMapper universityMapper;
    private final AuditService auditService;

    public RegistrationService(RegistrationMapper registrationMapper, EventMapper eventMapper,
                               UserMapper userMapper, UniversityMapper universityMapper,
                               AuditService auditService) {
        this.registrationMapper = registrationMapper;
        this.eventMapper = eventMapper;
        this.userMapper = userMapper;
        this.universityMapper = universityMapper;
        this.auditService = auditService;
    }

    public PageData<Map<String, Object>> list(Integer page, Integer pageSize, Long eventId, String status,
                                              Long userId, String sort, String order) {
        AuthContext.CurrentUser current = Authz.current();
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        Long forcedUser = userId;
        if ("athlete".equals(current.role())) forcedUser = current.id();
        QueryWrapper<Registration> wrapper = Wrappers.query();
        if (eventId != null) wrapper.eq("event_id", eventId);
        if (forcedUser != null) wrapper.eq("user_id", forcedUser);
        if (status != null && !status.isBlank()) {
            if (!STATUSES.contains(status)) throw Biz.badRequest("status 仅支持 pending/confirmed/cancelled");
            wrapper.eq("status", status);
        }
        if ("createdAt".equals(sort) && "asc".equalsIgnoreCase(order)) wrapper.orderByAsc("created_at");
        else wrapper.orderByDesc("created_at");
        List<Registration> all = registrationMapper.selectList(wrapper);
        List<Map<String, Object>> rows = all.stream().map(this::view).toList();
        return CollegeService.slice(rows, p, size);
    }

    /** API-41：指定赛事已通过报名下拉（仅 admin/staff）。 */
    public List<Map<String, Object>> options(long eventId) {
        Authz.require("admin", "staff");
        if (eventMapper.selectById(eventId) == null) throw Biz.notFound("赛事不存在");
        List<Registration> regs = registrationMapper.selectList(Wrappers.<Registration>query()
                .eq("event_id", eventId).eq("status", "confirmed").eq("active_flag", 1).orderByAsc("id"));
        return regs.stream().map(r -> {
            User u = userMapper.selectById(r.getUserId());
            University c = u == null || u.getCollegeId() == null ? null : universityMapper.selectById(u.getCollegeId());
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", r.getId());
            m.put("registrationNo", r.getRegistrationNo());
            m.put("realNameMasked", u == null ? null : u.getRealNameMasked());
            m.put("collegeName", c == null ? null : c.getName());
            return m;
        }).toList();
    }

    public Map<String, Object> get(long id) {
        Registration r = find(id);
        enforceSelf(r);
        return view(r);
    }

    @Transactional
    public Map<String, Object> create(Map<String, Object> body, String idempotencyKey) {
        AuthContext.CurrentUser current = Authz.current();
        long eventId = Req.lng(body, "eventId");
        Event event = eventMapper.selectById(eventId);
        if (event == null) throw Biz.notFound("赛事不存在");
        if (!"open".equals(event.getStatus())) throw Biz.unprocessable("仅报名中的赛事可报名");

        long targetUserId;
        if ("athlete".equals(current.role())) {
            targetUserId = current.id();
            Long claimed = Req.optLng(body, "userId");
            if (claimed != null && !claimed.equals(current.id())) throw Biz.forbidden("运动员只能为本人报名");
        } else {
            targetUserId = Req.lng(body, "userId");
        }
        User user = userMapper.selectById(targetUserId);
        if (user == null || !"athlete".equals(user.getRole())) throw Biz.badRequest("报名用户必须为运动员");
        if (!"active".equals(user.getStatus())) throw Biz.unprocessable("运动员账号已停用，无法报名");

        if (idempotencyKey != null && !idempotencyKey.isBlank()) {
            Registration existing = registrationMapper.selectOne(Wrappers.<Registration>lambdaQuery()
                    .eq(Registration::getIdempotencyKey, idempotencyKey).last("LIMIT 1"));
            if (existing != null && existing.getUserId().equals(targetUserId)) return view(existing);
        }
        Long dup = registrationMapper.selectCount(Wrappers.<Registration>lambdaQuery()
                .eq(Registration::getEventId, eventId).eq(Registration::getUserId, targetUserId)
                .eq(Registration::getActiveFlag, 1));
        if (dup != null && dup > 0) throw Biz.conflict("该运动员已报名该赛事");

        Registration r = new Registration();
        r.setEventId(eventId);
        r.setUserId(targetUserId);
        r.setStatus("pending");
        r.setActiveFlag(1);
        r.setCreatedBy(current.id());
        r.setIdempotencyKey(idempotencyKey == null || idempotencyKey.isBlank() ? null : idempotencyKey.trim());
        // registration_no 为 NOT NULL + UNIQUE；先写临时唯一值，拿到自增 id 后再回填 R-000001 形式。
        r.setRegistrationNo("TMP-" + UUID.randomUUID().toString().replace("-", "").substring(0, 24));
        registrationMapper.insert(r);
        r.setRegistrationNo("R-" + String.format("%06d", r.getId()));
        registrationMapper.updateById(r);
        auditService.log(current, "create", "registrations", r.getId(), "新增报名 " + r.getRegistrationNo());
        return view(find(r.getId()));
    }

    @Transactional
    public Map<String, Object> patchStatus(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        Registration r = find(id);
        String target = Req.str(body, "status", 16);
        if (!Set.of("confirmed", "cancelled").contains(target)) throw Biz.badRequest("status 仅支持 confirmed/cancelled");
        Event event = eventMapper.selectById(r.getEventId());
        if (event == null) throw Biz.notFound("赛事不存在");
        if ("finished".equals(event.getStatus()) || "draft".equals(event.getStatus())) {
            throw Biz.unprocessable("仅报名中或进行中的赛事可调整报名状态");
        }
        if ("cancelled".equals(r.getStatus())) throw Biz.unprocessable("已取消的报名不可恢复");
        if ("confirmed".equals(target)) {
            r.setStatus("confirmed");
            r.setActiveFlag(1);
        } else {
            r.setStatus("cancelled");
            r.setActiveFlag(0);
        }
        registrationMapper.updateById(r);
        auditService.log(op, "update", "registrations", r.getId(), "报名状态 " + target);
        return view(find(id));
    }

    private Registration find(long id) {
        Registration r = registrationMapper.selectById(id);
        if (r == null) throw Biz.notFound("报名不存在");
        return r;
    }

    private void enforceSelf(Registration r) {
        AuthContext.CurrentUser current = Authz.current();
        if ("athlete".equals(current.role()) && current.id() != r.getUserId()) {
            throw Biz.forbidden("无权查看其他运动员的报名");
        }
    }

    public Map<String, Object> view(Registration r) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", r.getId());
        m.put("registrationNo", r.getRegistrationNo());
        m.put("eventId", r.getEventId());
        Event event = r.getEventId() == null ? null : eventMapper.selectById(r.getEventId());
        m.put("eventName", event == null ? null : event.getName());
        m.put("userId", r.getUserId());
        User user = r.getUserId() == null ? null : userMapper.selectById(r.getUserId());
        m.put("userNo", user == null ? null : UserService.userNo(user.getId()));
        m.put("realNameMasked", user == null ? null : user.getRealNameMasked());
        m.put("collegeId", user == null ? null : user.getCollegeId());
        University college = user == null || user.getCollegeId() == null ? null : universityMapper.selectById(user.getCollegeId());
        m.put("collegeName", college == null ? null : college.getName());
        m.put("status", r.getStatus());
        m.put("activeFlag", r.getActiveFlag());
        m.put("createdAt", r.getCreatedAt());
        m.put("updatedAt", r.getUpdatedAt());
        return m;
    }
}
