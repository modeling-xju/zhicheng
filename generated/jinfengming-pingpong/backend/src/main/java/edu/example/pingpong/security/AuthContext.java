package edu.example.pingpong.security;

/** 当前请求的登录用户（ThreadLocal，由 AuthInterceptor 设置）。 */
public final class AuthContext {
    private AuthContext() {}

    public record CurrentUser(long id, String username, String role, String realNameMasked, long collegeId) {}

    private static final ThreadLocal<CurrentUser> HOLDER = new ThreadLocal<>();

    public static void set(CurrentUser user) { HOLDER.set(user); }
    public static CurrentUser get() { return HOLDER.get(); }
    public static void clear() { HOLDER.remove(); }
}
