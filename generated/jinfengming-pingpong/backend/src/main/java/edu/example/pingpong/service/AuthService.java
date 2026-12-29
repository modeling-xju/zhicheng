package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.UserMapper;
import edu.example.pingpong.security.AuthContext;
import edu.example.pingpong.security.Authz;
import edu.example.pingpong.security.TokenStore;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.Map;

@Service
public class AuthService {
    private final UserMapper userMapper;
    private final PasswordEncoder passwordEncoder;
    private final TokenStore tokenStore;
    private final AuditService auditService;

    public AuthService(UserMapper userMapper, PasswordEncoder passwordEncoder,
                       TokenStore tokenStore, AuditService auditService) {
        this.userMapper = userMapper;
        this.passwordEncoder = passwordEncoder;
        this.tokenStore = tokenStore;
        this.auditService = auditService;
    }

    public Map<String, Object> login(String username, String password) {
        User user = userMapper.selectOne(Wrappers.<User>lambdaQuery().eq(User::getUsername, username).last("LIMIT 1"));
        if (user == null || !passwordEncoder.matches(password, user.getPasswordHash())) {
            throw Biz.unauthorized("账号或口令错误");
        }
        if (!"active".equals(user.getStatus())) throw Biz.forbidden("账号已停用");
        user.setLastLoginAt(LocalDateTime.now());
        userMapper.updateById(user);
        String token = tokenStore.issue(user.getId());
        AuthContext.CurrentUser current = new AuthContext.CurrentUser(user.getId(), user.getUsername(), user.getRole(),
                user.getRealNameMasked(), user.getCollegeId() == null ? 0L : user.getCollegeId());
        auditService.log(current, "login", "users", user.getId(), "登录成功");
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("token", token);
        data.put("expiresIn", tokenStore.ttlSeconds());
        data.put("user", view(user));
        return data;
    }

    public void logout(String token) {
        AuthContext.CurrentUser current = Authz.current();
        tokenStore.revoke(token);
        auditService.log(current, "logout", "users", current.id(), "退出登录");
    }

    public Map<String, Object> me() {
        AuthContext.CurrentUser current = Authz.current();
        User user = userMapper.selectById(current.id());
        if (user == null) throw Biz.unauthorized("未登录或令牌已过期");
        return view(user);
    }

    public static Map<String, Object> view(User user) {
        Map<String, Object> view = new LinkedHashMap<>();
        view.put("id", user.getId());
        view.put("username", user.getUsername());
        view.put("role", user.getRole());
        view.put("realNameMasked", user.getRealNameMasked());
        view.put("collegeId", user.getCollegeId());
        return view;
    }
}
