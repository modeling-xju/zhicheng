package edu.example.pingpong.security;

import edu.example.pingpong.common.Biz;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.UserMapper;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

@Component
public class AuthInterceptor implements HandlerInterceptor {
    private final TokenStore tokenStore;
    private final UserMapper userMapper;

    public AuthInterceptor(TokenStore tokenStore, UserMapper userMapper) {
        this.tokenStore = tokenStore;
        this.userMapper = userMapper;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        if ("OPTIONS".equalsIgnoreCase(request.getMethod())) return true;
        String header = request.getHeader("Authorization");
        String token = null;
        if (header != null && header.regionMatches(true, 0, "Bearer ", 0, 7)) {
            token = header.substring(7).trim();
        }
        Long userId = tokenStore.resolve(token);
        if (userId == null) {
            // A07 §0：未登录可读公开赛事、排名、公告与统计摘要
            if ("GET".equalsIgnoreCase(request.getMethod()) && isPublicRead(request.getRequestURI())) {
                return true;
            }
            throw Biz.unauthorized("未登录或令牌已过期");
        }
        User user = userMapper.selectById(userId);
        if (user == null) throw Biz.unauthorized("未登录或令牌已过期");
        if (!"active".equals(user.getStatus())) throw Biz.forbidden("账号已停用");
        AuthContext.set(new AuthContext.CurrentUser(
                user.getId(), user.getUsername(), user.getRole(),
                user.getRealNameMasked() == null ? "***" : user.getRealNameMasked(),
                user.getCollegeId() == null ? 0L : user.getCollegeId()));
        return true;
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response, Object handler, Exception ex) {
        AuthContext.clear();
    }

    private boolean isPublicRead(String uri) {
        if (uri == null) return false;
        return uri.matches("^/api/(events|rankings|announcements)(/\\d+)?$")
                || uri.equals("/api/events")
                || uri.equals("/api/events/options")
                || uri.equals("/api/rankings")
                || uri.equals("/api/announcements")
                || uri.equals("/api/colleges")
                || uri.equals("/api/colleges/options")
                || uri.equals("/api/statistics/summary")
                || uri.equals("/api/statistics/by-college");
    }
}
