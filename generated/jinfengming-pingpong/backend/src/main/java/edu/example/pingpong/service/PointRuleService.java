package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.PointRule;
import edu.example.pingpong.mapper.PointRuleMapper;
import edu.example.pingpong.security.AuthContext;
import edu.example.pingpong.security.Authz;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

@Service
public class PointRuleService {
    private static final Pattern VERSION = Pattern.compile("^v\\d+(\\.\\d+)?$");

    private final PointRuleMapper pointRuleMapper;
    private final AuditService auditService;

    public PointRuleService(PointRuleMapper pointRuleMapper, AuditService auditService) {
        this.pointRuleMapper = pointRuleMapper;
        this.auditService = auditService;
    }

    public List<Map<String, Object>> list() {
        Authz.requireAdmin();
        return pointRuleMapper.selectList(Wrappers.<PointRule>lambdaQuery().orderByDesc(PointRule::getId))
                .stream().map(this::view).toList();
    }

    public Map<String, Object> active() {
        PointRule r = pointRuleMapper.selectOne(Wrappers.<PointRule>lambdaQuery()
                .eq(PointRule::getIsActive, 1).orderByDesc(PointRule::getId).last("LIMIT 1"));
        return r == null ? null : view(r);
    }

    @Transactional
    public Map<String, Object> create(Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        String version = Req.str(body, "version", 16);
        if (!VERSION.matcher(version).matches()) throw Biz.badRequest("version 需形如 v1 或 v1.1");
        Long dup = pointRuleMapper.selectCount(Wrappers.<PointRule>lambdaQuery().eq(PointRule::getVersion, version));
        if (dup != null && dup > 0) throw Biz.conflict("规则版本 " + version + " 已存在");
        PointRule r = new PointRule();
        r.setVersion(version);
        r.setWinPoints(Req.intVal(body, "winPoints", 0, 99));
        r.setLosePoints(Req.intVal(body, "losePoints", 0, 99));
        r.setWalkoverPoints(Req.intVal(body, "walkoverPoints", 0, 99));
        r.setIsActive(0);
        r.setCreatedBy(op.id());
        pointRuleMapper.insert(r);
        auditService.log(op, "create", "point_rules", r.getId(), "新增积分规则 " + version);
        return view(pointRuleMapper.selectById(r.getId()));
    }

    @Transactional
    public Map<String, Object> activate(long id) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        PointRule target = pointRuleMapper.selectById(id);
        if (target == null) throw Biz.notFound("规则版本不存在");
        pointRuleMapper.update(null, Wrappers.<PointRule>lambdaUpdate().set(PointRule::getIsActive, 0));
        target.setIsActive(1);
        pointRuleMapper.updateById(target);
        auditService.log(op, "activate", "point_rules", id, "启用积分规则 " + target.getVersion());
        return view(pointRuleMapper.selectById(id));
    }

    private Map<String, Object> view(PointRule r) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", r.getId());
        m.put("version", r.getVersion());
        m.put("winPoints", r.getWinPoints());
        m.put("losePoints", r.getLosePoints());
        m.put("walkoverPoints", r.getWalkoverPoints());
        m.put("isActive", r.getIsActive());
        m.put("createdAt", r.getCreatedAt());
        return m;
    }
}
