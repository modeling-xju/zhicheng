package edu.example.pingpong.service;

import edu.example.pingpong.entity.AuditLog;
import edu.example.pingpong.mapper.AuditLogMapper;
import edu.example.pingpong.security.AuthContext;
import org.springframework.stereotype.Service;

/** 审计留痕：只记录脱敏摘要，禁止 L3 原文与口令。 */
@Service
public class AuditService {
    private final AuditLogMapper auditLogMapper;

    public AuditService(AuditLogMapper auditLogMapper) {
        this.auditLogMapper = auditLogMapper;
    }

    public void log(AuthContext.CurrentUser operator, String action, String targetType, Long targetId, String detail) {
        log(operator, action, targetType, targetId, detail, "success");
    }

    public void log(AuthContext.CurrentUser operator, String action, String targetType, Long targetId,
                    String detail, String result) {
        AuditLog row = new AuditLog();
        row.setOperatorId(operator == null ? null : operator.id());
        row.setOperatorMasked(operator == null ? "system" : "u***" + String.format("%02d", Math.floorMod(operator.id(), 100)));
        row.setAction(action);
        row.setTargetType(targetType);
        row.setTargetId(targetId);
        String text = detail == null ? "" : detail;
        row.setDetail(text.length() > 500 ? text.substring(0, 500) : text);
        row.setResult(result == null ? "success" : result);
        auditLogMapper.insert(row);
    }
}
