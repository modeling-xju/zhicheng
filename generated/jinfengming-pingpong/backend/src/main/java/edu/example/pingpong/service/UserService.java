package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.Masks;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.University;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.UniversityMapper;
import edu.example.pingpong.mapper.UserMapper;
import edu.example.pingpong.security.AuthContext;
import edu.example.pingpong.security.Authz;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Service
public class UserService {
    private static final Set<String> ROLES = Set.of("admin", "staff", "athlete");
    private static final Set<String> SORTS = Set.of("createdAt", "username", "role");

    private final UserMapper userMapper;
    private final UniversityMapper universityMapper;
    private final PasswordEncoder passwordEncoder;
    private final AuditService auditService;

    public UserService(UserMapper userMapper, UniversityMapper universityMapper,
                       PasswordEncoder passwordEncoder, AuditService auditService) {
        this.userMapper = userMapper;
        this.universityMapper = universityMapper;
        this.passwordEncoder = passwordEncoder;
        this.auditService = auditService;
    }

    public PageData<Map<String, Object>> list(Integer page, Integer pageSize, String keyword, String role,
                                              Long collegeId, String status, String sort, String order) {
        Authz.require("admin", "staff");
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        String sortCol = sort == null || sort.isBlank() ? "createdAt" : sort;
        if (!SORTS.contains(sortCol)) throw Biz.badRequest("排序字段不在白名单：" + sortCol);
        boolean asc = "asc".equalsIgnoreCase(order);
        QueryWrapper<User> wrapper = Wrappers.query();
        if (keyword != null && !keyword.isBlank()) {
            String kw = keyword.trim();
            wrapper.and(w -> w.like("username", kw).or().like("real_name_masked", kw));
        }
        if (role != null && !role.isBlank()) {
            if (!ROLES.contains(role)) throw Biz.badRequest("role 仅支持 admin/staff/athlete");
            wrapper.eq("role", role);
        }
        if (collegeId != null) wrapper.eq("college_id", collegeId);
        if (status != null && !status.isBlank()) wrapper.eq("status", status);
        String dbCol = switch (sortCol) {
            case "username" -> "username";
            case "role" -> "role";
            default -> "created_at";
        };
        wrapper.orderBy(true, asc, dbCol);
        List<User> all = userMapper.selectList(wrapper);
        List<Map<String, Object>> rows = all.stream().map(this::view).toList();
        return CollegeService.slice(rows, p, size);
    }

    public Map<String, Object> get(long id) {
        Authz.require("admin", "staff");
        return view(find(id));
    }

    @Transactional
    public Map<String, Object> create(Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        String username = Req.str(body, "username", 64);
        if (!username.matches("^[A-Za-z0-9_]+$")) throw Biz.badRequest("username 仅支持字母、数字、下划线");
        String password = validatePassword(Req.str(body, "password", 64));
        String realName = Req.str(body, "realName", 64);
        String role = validateRole(Req.str(body, "role", 16));
        long collegeId = Req.lng(body, "collegeId");
        University college = universityMapper.selectById(collegeId);
        if (college == null) throw Biz.badRequest("所属高校不存在");
        Long count = userMapper.selectCount(Wrappers.<User>lambdaQuery().eq(User::getUsername, username));
        if (count != null && count > 0) throw Biz.conflict("用户名已存在");

        String phone = Req.optStr(body, "phone", 20);
        if (phone != null && !phone.matches("^1[3-9]\\d{9}$")) throw Biz.badRequest("手机号格式不正确");
        String email = Req.optStr(body, "email", 120);
        if (email != null && !email.matches("^[^@\\s]+@[^@\\s]+\\.[A-Za-z]{2,}$")) throw Biz.badRequest("邮箱格式不正确");
        String studentNo = Req.optStr(body, "studentNo", 20);

        User u = new User();
        u.setUsername(username);
        u.setPasswordHash(passwordEncoder.encode(password));
        // 隐私优先：姓名也只落掩码，不保存 L3 明文
        u.setRealName(Masks.name(realName));
        u.setRealNameMasked(Masks.name(realName));
        u.setRole(role);
        u.setPhoneHash(Masks.sha256(phone));
        u.setPhoneMasked(Masks.phone(phone));
        u.setEmailHash(Masks.sha256(email));
        u.setEmailMasked(Masks.email(email));
        u.setStudentNoHash(Masks.sha256(studentNo));
        u.setStudentNoMasked(Masks.studentNo(studentNo));
        u.setCollegeId(collegeId);
        u.setStatus("active");
        userMapper.insert(u);
        auditService.log(op, "create", "users", u.getId(), "新增用户 " + username + "（" + role + "）");
        return view(find(u.getId()));
    }

    @Transactional
    public Map<String, Object> update(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        User u = find(id);
        if (body.containsKey("realName")) {
            String masked = Masks.name(Req.str(body, "realName", 64));
            u.setRealName(masked);
            u.setRealNameMasked(masked);
        }
        if (body.containsKey("role")) {
            String role = validateRole(Req.str(body, "role", 16));
            if (op.id() == id && !"admin".equals(role)) throw Biz.unprocessable("不能修改自己的管理员角色");
            u.setRole(role);
        }
        if (body.containsKey("collegeId")) {
            long collegeId = Req.lng(body, "collegeId");
            if (universityMapper.selectById(collegeId) == null) throw Biz.badRequest("所属高校不存在");
            u.setCollegeId(collegeId);
        }
        if (body.containsKey("status")) {
            String status = Req.str(body, "status", 16);
            if (!Set.of("active", "banned").contains(status)) throw Biz.badRequest("status 仅支持 active/banned");
            if (op.id() == id && !"active".equals(status)) throw Biz.unprocessable("不能停用自己的账号");
            u.setStatus(status);
        }
        userMapper.updateById(u);
        auditService.log(op, "update", "users", u.getId(), "编辑用户 " + u.getUsername());
        return view(find(id));
    }

    @Transactional
    public void resetPassword(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        User u = find(id);
        String newPassword = validatePassword(Req.str(body, "newPassword", 64));
        u.setPasswordHash(passwordEncoder.encode(newPassword));
        userMapper.updateById(u);
        auditService.log(op, "update", "users", u.getId(), "管理员重置口令：" + u.getUsername());
    }

    private String validateRole(String role) {
        if (!ROLES.contains(role)) throw Biz.badRequest("role 仅支持 admin/staff/athlete");
        return role;
    }

    private String validatePassword(String password) {
        if (password.length() < 8 || password.length() > 64 || !password.matches(".*[A-Za-z].*") || !password.matches(".*\\d.*")) {
            throw Biz.badRequest("口令需 8-64 位且同时包含字母与数字");
        }
        return password;
    }

    private User find(long id) {
        User u = userMapper.selectById(id);
        if (u == null) throw Biz.notFound("用户不存在");
        return u;
    }

    public Map<String, Object> view(User u) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", u.getId());
        m.put("userNo", userNo(u.getId()));
        m.put("username", u.getUsername());
        m.put("realNameMasked", u.getRealNameMasked());
        m.put("role", u.getRole());
        m.put("phoneMasked", u.getPhoneMasked());
        m.put("emailMasked", u.getEmailMasked());
        m.put("studentNoMasked", u.getStudentNoMasked());
        m.put("collegeId", u.getCollegeId());
        m.put("collegeName", collegeName(u.getCollegeId()));
        m.put("status", u.getStatus());
        m.put("lastLoginAt", u.getLastLoginAt());
        m.put("createdAt", u.getCreatedAt());
        return m;
    }

    public static String userNo(Long id) {
        return id == null ? null : String.format("U-%04d", id);
    }

    private final Map<Long, String> collegeCache = new HashMap<>();

    private String collegeName(Long collegeId) {
        if (collegeId == null) return null;
        return collegeCache.computeIfAbsent(collegeId, cid -> {
            University u = universityMapper.selectById(cid);
            return u == null ? null : u.getName();
        });
    }
}
