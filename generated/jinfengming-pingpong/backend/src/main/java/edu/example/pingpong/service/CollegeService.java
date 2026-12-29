package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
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

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Service
public class CollegeService {
    private static final Set<String> SORTS = Set.of("name", "code", "createdAt");

    private final UniversityMapper universityMapper;
    private final EventMapper eventMapper;
    private final UserMapper userMapper;
    private final AuditService auditService;

    public CollegeService(UniversityMapper universityMapper, EventMapper eventMapper,
                          UserMapper userMapper, AuditService auditService) {
        this.universityMapper = universityMapper;
        this.eventMapper = eventMapper;
        this.userMapper = userMapper;
        this.auditService = auditService;
    }

    public PageData<Map<String, Object>> list(Integer page, Integer pageSize, String name, String region,
                                              String status, String sort, String order) {
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        String sortCol = sort == null || sort.isBlank() ? "name" : sort;
        if (!SORTS.contains(sortCol)) throw Biz.badRequest("排序字段不在白名单：" + sortCol);
        String dir = "desc".equalsIgnoreCase(order) ? "DESC" : "ASC";
        QueryWrapper<University> wrapper = Wrappers.query();
        if (name != null && !name.isBlank()) wrapper.like("name", name.trim());
        if (region != null && !region.isBlank()) wrapper.like("region", region.trim());
        if (status != null && !status.isBlank()) {
            if (!Set.of("active", "inactive").contains(status)) throw Biz.badRequest("status 仅支持 active/inactive");
            wrapper.eq("status", status);
        }
        String dbCol = switch (sortCol) {
            case "createdAt" -> "created_at";
            case "code" -> "code";
            default -> "name";
        };
        wrapper.orderBy(true, "ASC".equals(dir), dbCol);
        List<University> all = universityMapper.selectList(wrapper);
        List<Map<String, Object>> rows = all.stream().map(CollegeService::view).toList();
        return slice(rows, p, size);
    }

    public Map<String, Object> get(long id) {
        return view(find(id));
    }

    public List<Map<String, Object>> options() {
        List<University> rows = universityMapper.selectList(Wrappers.<University>lambdaQuery()
                .eq(University::getStatus, "active").orderByAsc(University::getName));
        return rows.stream().map(u -> {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", u.getId());
            m.put("code", u.getCode());
            m.put("name", u.getName());
            return m;
        }).toList();
    }

    @Transactional
    public Map<String, Object> create(Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        University u = new University();
        u.setCode(validateCode(Req.str(body, "code", 32), null));
        u.setName(Req.str(body, "name", 100));
        u.setRegion(Req.str(body, "region", 64));
        String status = Req.optStr(body, "status", 16);
        u.setStatus(status == null ? "active" : validateStatus(status));
        universityMapper.insert(u);
        auditService.log(op, "create", "universities", u.getId(), "新增高校 " + u.getCode());
        return view(u);
    }

    @Transactional
    public Map<String, Object> update(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        University u = find(id);
        if (body.containsKey("code")) u.setCode(validateCode(Req.str(body, "code", 32), id));
        if (body.containsKey("name")) u.setName(Req.str(body, "name", 100));
        if (body.containsKey("region")) u.setRegion(Req.str(body, "region", 64));
        if (body.containsKey("status")) u.setStatus(validateStatus(Req.str(body, "status", 16)));
        universityMapper.updateById(u);
        auditService.log(op, "update", "universities", u.getId(), "编辑高校 " + u.getCode());
        return view(find(id));
    }

    @Transactional
    public void delete(long id) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        University u = find(id);
        Long events = eventMapper.selectCount(Wrappers.<Event>lambdaQuery().eq(Event::getCollegeId, id));
        Long users = userMapper.selectCount(Wrappers.<User>lambdaQuery().eq(User::getCollegeId, id));
        if ((events != null && events > 0) || (users != null && users > 0)) {
            throw Biz.unprocessable("高校已被赛事或用户引用，无法删除");
        }
        universityMapper.deleteById(id);
        auditService.log(op, "delete", "universities", id, "删除高校 " + u.getCode());
    }

    private University find(long id) {
        University u = universityMapper.selectById(id);
        if (u == null) throw Biz.notFound("高校不存在");
        return u;
    }

    private String validateCode(String code, Long selfId) {
        if (!code.matches("^[A-Za-z0-9_-]+$")) throw Biz.badRequest("code 仅支持字母、数字、下划线、短横线");
        University existing = universityMapper.selectOne(Wrappers.<University>lambdaQuery()
                .eq(University::getCode, code).last("LIMIT 1"));
        if (existing != null && (selfId == null || !existing.getId().equals(selfId))) {
            throw Biz.conflict("高校代码已存在");
        }
        return code;
    }

    private String validateStatus(String status) {
        if (!Set.of("active", "inactive").contains(status)) throw Biz.badRequest("status 仅支持 active/inactive");
        return status;
    }

    public static Map<String, Object> view(University u) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", u.getId());
        m.put("code", u.getCode());
        m.put("name", u.getName());
        m.put("region", u.getRegion());
        m.put("status", u.getStatus());
        m.put("createdAt", u.getCreatedAt());
        m.put("updatedAt", u.getUpdatedAt());
        return m;
    }

    public static <T> PageData<T> slice(List<T> all, int page, int pageSize) {
        int from = Math.min((page - 1) * pageSize, all.size());
        int to = Math.min(from + pageSize, all.size());
        return new PageData<>(all.subList(from, to), all.size(), page, pageSize);
    }
}
