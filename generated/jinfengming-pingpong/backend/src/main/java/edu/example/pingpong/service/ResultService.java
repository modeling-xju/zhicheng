package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.Event;
import edu.example.pingpong.entity.MatchResult;
import edu.example.pingpong.entity.Registration;
import edu.example.pingpong.entity.University;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.mapper.MatchResultMapper;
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

@Service
public class ResultService {
    private static final Set<String> ROUNDS = Set.of("R16", "QF", "SF", "F");
    private static final Set<String> RESULTS = Set.of("win", "lose", "walkover");
    private static final Map<String, String> ROUND_LABELS = Map.of("R16", "16 强", "QF", "八强", "SF", "半决赛", "F", "决赛");

    private final MatchResultMapper resultMapper;
    private final RegistrationMapper registrationMapper;
    private final EventMapper eventMapper;
    private final UserMapper userMapper;
    private final UniversityMapper universityMapper;
    private final AuditService auditService;

    public ResultService(MatchResultMapper resultMapper, RegistrationMapper registrationMapper,
                         EventMapper eventMapper, UserMapper userMapper, UniversityMapper universityMapper,
                         AuditService auditService) {
        this.resultMapper = resultMapper;
        this.registrationMapper = registrationMapper;
        this.eventMapper = eventMapper;
        this.userMapper = userMapper;
        this.universityMapper = universityMapper;
        this.auditService = auditService;
    }

    public PageData<Map<String, Object>> list(Integer page, Integer pageSize, Long eventId, String round,
                                              Long registrationId) {
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        QueryWrapper<MatchResult> wrapper = Wrappers.query();
        wrapper.eq("active_flag", 1);
        if (eventId != null) wrapper.eq("event_id", eventId);
        if (registrationId != null) wrapper.eq("registration_id", registrationId);
        if (round != null && !round.isBlank()) {
            if (!ROUNDS.contains(round)) throw Biz.badRequest("round 仅支持 R16/QF/SF/F");
            wrapper.eq("round", round);
        }
        wrapper.orderByDesc("created_at").orderByDesc("id");
        List<MatchResult> all = resultMapper.selectList(wrapper);
        return CollegeService.slice(all.stream().map(this::view).toList(), p, size);
    }

    public Map<String, Object> get(long id) {
        return view(find(id));
    }

    @Transactional
    public Map<String, Object> create(Map<String, Object> body, String idempotencyKey) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        MatchResult r = new MatchResult();
        r.setEventId(Req.lng(body, "eventId"));
        r.setRegistrationId(Req.lng(body, "registrationId"));
        Long opponentId = Req.optLng(body, "opponentRegistrationId");
        r.setOpponentRegistrationId(opponentId);
        r.setRound(validateRound(Req.str(body, "round", 8)));
        r.setScoreA(Req.intVal(body, "scoreA", 0, 99));
        r.setScoreB(Req.intVal(body, "scoreB", 0, 99));
        r.setResult(validateResult(Req.str(body, "result", 12)));
        r.setRecordedBy(op.id());
        r.setActiveFlag(1);
        r.setIdempotencyKey(idempotencyKey == null || idempotencyKey.isBlank() ? null : idempotencyKey.trim());

        if (r.getIdempotencyKey() != null) {
            MatchResult existing = resultMapper.selectOne(Wrappers.<MatchResult>lambdaQuery()
                    .eq(MatchResult::getIdempotencyKey, r.getIdempotencyKey()).last("LIMIT 1"));
            if (existing != null) return view(existing);
        }
        validateConsistency(r);
        Long dup = resultMapper.selectCount(Wrappers.<MatchResult>lambdaQuery()
                .eq(MatchResult::getEventId, r.getEventId())
                .eq(MatchResult::getRegistrationId, r.getRegistrationId())
                .eq(MatchResult::getRound, r.getRound())
                .eq(MatchResult::getActiveFlag, 1));
        if (dup != null && dup > 0) throw Biz.conflict("该报名在该轮次已有有效成绩");
        resultMapper.insert(r);
        autoCounterpart(r);
        auditService.log(op, "create", "match_results", r.getId(), "录入成绩 " + r.getRound());
        return view(find(r.getId()));
    }

    @Transactional
    public Map<String, Object> update(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        MatchResult r = find(id);
        Map<String, Object> before = Map.of("scoreA", r.getScoreA(), "scoreB", r.getScoreB(), "result", r.getResult());
        if (body.containsKey("scoreA")) r.setScoreA(Req.intVal(body, "scoreA", 0, 99));
        if (body.containsKey("scoreB")) r.setScoreB(Req.intVal(body, "scoreB", 0, 99));
        if (body.containsKey("result")) r.setResult(validateResult(Req.str(body, "result", 12)));
        if (body.containsKey("opponentRegistrationId")) r.setOpponentRegistrationId(Req.optLng(body, "opponentRegistrationId"));
        validateConsistency(r);
        resultMapper.updateById(r);
        syncCounterpart(r);
        auditService.log(op, "update", "match_results", r.getId(), "修正成绩 " + r.getRound());
        return view(find(id));
    }

    @Transactional
    public void delete(long id) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        MatchResult r = find(id);
        r.setActiveFlag(0);
        resultMapper.updateById(r);
        MatchResult counterpart = findCounterpart(r);
        if (counterpart != null) {
            counterpart.setActiveFlag(0);
            resultMapper.updateById(counterpart);
        }
        auditService.log(op, "delete", "match_results", r.getId(), "作废成绩 " + r.getRound());
    }

    /** 单条成绩 = 一个参赛方视角；当指定对手且非轮空时，自动补齐对手的相反视角，保证胜/负场与积分一致。 */
    private void autoCounterpart(MatchResult r) {
        if (r.getOpponentRegistrationId() == null || "walkover".equals(r.getResult())) return;
        if (findCounterpart(r) != null) return;
        MatchResult o = new MatchResult();
        o.setEventId(r.getEventId());
        o.setRegistrationId(r.getOpponentRegistrationId());
        o.setOpponentRegistrationId(r.getRegistrationId());
        o.setRound(r.getRound());
        o.setScoreA(r.getScoreB());
        o.setScoreB(r.getScoreA());
        o.setResult("win".equals(r.getResult()) ? "lose" : "win");
        o.setRecordedBy(r.getRecordedBy());
        o.setActiveFlag(1);
        resultMapper.insert(o);
    }

    private void syncCounterpart(MatchResult r) {
        MatchResult counterpart = findCounterpart(r);
        if ("walkover".equals(r.getResult())) {
            if (counterpart != null) {
                counterpart.setActiveFlag(0);
                resultMapper.updateById(counterpart);
            }
            return;
        }
        if (r.getOpponentRegistrationId() == null) return;
        if (counterpart == null) {
            autoCounterpart(r);
            return;
        }
        counterpart.setScoreA(r.getScoreB());
        counterpart.setScoreB(r.getScoreA());
        counterpart.setResult("win".equals(r.getResult()) ? "lose" : "win");
        resultMapper.updateById(counterpart);
    }

    private MatchResult findCounterpart(MatchResult r) {
        if (r.getOpponentRegistrationId() == null) return null;
        return resultMapper.selectOne(Wrappers.<MatchResult>lambdaQuery()
                .eq(MatchResult::getEventId, r.getEventId())
                .eq(MatchResult::getRound, r.getRound())
                .eq(MatchResult::getRegistrationId, r.getOpponentRegistrationId())
                .eq(MatchResult::getOpponentRegistrationId, r.getRegistrationId())
                .eq(MatchResult::getActiveFlag, 1)
                .last("LIMIT 1"));
    }

    private void validateConsistency(MatchResult r) {
        Event event = eventMapper.selectById(r.getEventId());
        if (event == null) throw Biz.notFound("赛事不存在");
        if (!Set.of("ongoing", "finished").contains(event.getStatus())) {
            throw Biz.unprocessable("仅进行中或已结束的赛事可录入成绩");
        }
        Registration reg = registrationMapper.selectById(r.getRegistrationId());
        if (reg == null || !r.getEventId().equals(reg.getEventId())) throw Biz.badRequest("参赛方报名不属于该赛事");
        if (!"confirmed".equals(reg.getStatus()) || reg.getActiveFlag() == null || reg.getActiveFlag() != 1) {
            throw Biz.unprocessable("仅已确认且有效的报名可录入成绩");
        }
        if (r.getOpponentRegistrationId() != null) {
            if (r.getOpponentRegistrationId().equals(r.getRegistrationId())) throw Biz.badRequest("对手不能是参赛方本人");
            Registration opp = registrationMapper.selectById(r.getOpponentRegistrationId());
            if (opp == null || !r.getEventId().equals(opp.getEventId())) throw Biz.badRequest("对手报名不属于该赛事");
            if (!"confirmed".equals(opp.getStatus()) || opp.getActiveFlag() == null || opp.getActiveFlag() != 1) {
                throw Biz.unprocessable("对手须为已确认且有效的报名");
            }
        }
        int a = r.getScoreA();
        int b = r.getScoreB();
        switch (r.getResult()) {
            case "win" -> {
                if (a <= b) throw Biz.unprocessable("result=win 时 scoreA 必须大于 scoreB");
            }
            case "lose" -> {
                if (a >= b) throw Biz.unprocessable("result=lose 时 scoreA 必须小于 scoreB");
            }
            case "walkover" -> {
                if (r.getOpponentRegistrationId() == null) throw Biz.unprocessable("walkover 必须填写对手报名");
                if (a == b) throw Biz.unprocessable("walkover 的比分不能相等");
            }
            default -> throw Biz.badRequest("result 仅支持 win/lose/walkover");
        }
    }

    private MatchResult find(long id) {
        MatchResult r = resultMapper.selectById(id);
        if (r == null || r.getActiveFlag() == null || r.getActiveFlag() != 1) throw Biz.notFound("成绩记录不存在");
        return r;
    }

    private String validateRound(String round) {
        if (!ROUNDS.contains(round)) throw Biz.badRequest("round 仅支持 R16/QF/SF/F");
        return round;
    }

    private String validateResult(String result) {
        if (!RESULTS.contains(result)) throw Biz.badRequest("result 仅支持 win/lose/walkover");
        return result;
    }

    public Map<String, Object> view(MatchResult r) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", r.getId());
        m.put("eventId", r.getEventId());
        Event event = r.getEventId() == null ? null : eventMapper.selectById(r.getEventId());
        m.put("eventName", event == null ? null : event.getName());
        m.put("registrationId", r.getRegistrationId());
        m.put("round", r.getRound());
        m.put("roundLabel", ROUND_LABELS.getOrDefault(r.getRound(), r.getRound()));
        m.put("player", participant(r.getRegistrationId()));
        m.put("opponent", r.getOpponentRegistrationId() == null ? null : participant(r.getOpponentRegistrationId()));
        m.put("scoreA", r.getScoreA());
        m.put("scoreB", r.getScoreB());
        m.put("result", r.getResult());
        m.put("createdAt", r.getCreatedAt());
        m.put("updatedAt", r.getUpdatedAt());
        return m;
    }

    private Map<String, Object> participant(Long registrationId) {
        Map<String, Object> p = new LinkedHashMap<>();
        Registration reg = registrationId == null ? null : registrationMapper.selectById(registrationId);
        User user = reg == null ? null : userMapper.selectById(reg.getUserId());
        p.put("registrationId", registrationId);
        p.put("userId", reg == null ? null : reg.getUserId());
        p.put("registrationNo", reg == null ? null : reg.getRegistrationNo());
        p.put("realNameMasked", user == null ? null : user.getRealNameMasked());
        University college = user == null || user.getCollegeId() == null ? null : universityMapper.selectById(user.getCollegeId());
        p.put("collegeName", college == null ? null : college.getName());
        return p;
    }
}
