package edu.example.pingpong.security;

import edu.example.pingpong.common.Biz;

import java.util.Arrays;

/** 角色校验：ADMIN / STAFF / ATHLETE。 */
public final class Authz {
    private Authz() {}

    public static AuthContext.CurrentUser current() {
        AuthContext.CurrentUser user = AuthContext.get();
        if (user == null) throw Biz.unauthorized("未登录或令牌已过期");
        return user;
    }

    public static boolean hasRole(String... roles) {
        AuthContext.CurrentUser user = current();
        return Arrays.asList(roles).contains(user.role());
    }

    public static void require(String... roles) {
        if (!hasRole(roles)) throw Biz.forbidden("无权限执行该操作");
    }

    public static AuthContext.CurrentUser requireAdmin() {
        require("admin");
        return current();
    }

    public static AuthContext.CurrentUser requireAdminOrStaff() {
        require("admin", "staff");
        return current();
    }
}
