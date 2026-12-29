package edu.example.pingpong.common;

import org.springframework.http.HttpStatus;

/** 业务错误码工厂（A07 §2.2：40001/40101/40301/40401/40901/40902/42201/42901/50001）。 */
public final class Biz {
    private Biz() {}

    public static BusinessException badRequest(String message) {
        return new BusinessException(40001, HttpStatus.BAD_REQUEST, message);
    }

    public static BusinessException unauthorized(String message) {
        return new BusinessException(40101, HttpStatus.UNAUTHORIZED, message);
    }

    public static BusinessException forbidden(String message) {
        return new BusinessException(40301, HttpStatus.FORBIDDEN, message);
    }

    public static BusinessException notFound(String message) {
        return new BusinessException(40401, HttpStatus.NOT_FOUND, message);
    }

    public static BusinessException conflict(String message) {
        return new BusinessException(40901, HttpStatus.CONFLICT, message);
    }

    public static BusinessException unprocessable(String message) {
        return new BusinessException(42201, HttpStatus.UNPROCESSABLE_ENTITY, message);
    }
}
