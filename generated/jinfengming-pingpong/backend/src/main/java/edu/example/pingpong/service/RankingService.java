package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.Event;
import edu.example.pingpong.entity.MatchResult;
import edu.example.pingpong.entity.PointRule;
import edu.example.pingpong.entity.Ranking;
import edu.example.pingpong.entity.Registration;
import edu.example.pingpong.entity.University;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.mapper.MatchResultMapper;
import edu.example.pingpong.mapper.PointRuleMapper;
import edu.example.pingpong.mapper.RankingMapper;
import edu.example.pingpong.mapper.RegistrationMapper;
import edu.example.pingpong.mapper.UniversityMapper;
import edu.example.pingpong.mapper.UserMapper;
import edu.example.pingpong.security.AuthContext;
import edu.example.pingpong.security.Authz;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 积分榜：持久化列严格对齐 A05 DDL（points/rank_no/rule_version/calculated_at）；
 * A07 响应要求的 wins/losses/walkovers/collegeId/collegeName 由有效成绩与用户档案实时派生，不额外加列。
 */
@Service
public class RankingService {
    private static final Set<String> SORTS = Set.of("rankNo", "points", "wins");

    private final RankingMapper rankingMapper;
    private final EventMapper eventMapper;
    private final RegistrationMapper registrationMapper;
    private final MatchResultMapper resultMapper;
    private final PointRuleMapper pointRuleMapper;
    private final UserMapper userMapper;
    private final UniversityMapper universityMapper;
    private final AuditService auditService;

    public RankingService(RankingMapper rankingMapper, EventMapper eventMapper,
                          RegistrationMapper registrationMapper, MatchResultMapper resultMapper,
                          PointRuleMapper pointRuleMapper, UserMapper userMapper,
                          UniversityMapper universityMapper, AuditService auditService) {
        this.rankingMapper = rankingMapper;
        this.eventMapper = eventMapper;
        this.registrationMapper = registrationMapper;
        this.resultMapper = resultMapper;
        this.pointRuleMapper = pointRuleMapper;
        this.userMapper = userMapper;
        this.universityMapper = universityMapper;
        this.auditService = auditService;
    }

    public PageData<Map<String, Object>> list(Integer page, Integer pageSize, Long eventId, Long collegeId,
                                              String sort, String order) {
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        String sortCol = sort == null || sort.isBlank() ? "rankNo" : sort;
        if (!SORTS.contains(sortCol)) throw Biz.badRequest("排序字段不在白名单：" + sortCol);
        QueryWrapper<Ranking> wrapper = Wrappers.query();
        if (eventId != null) wrapper.eq("event_id", eventId);
        List<Ranking> all = rankingMapper.selectList(wrapper);

        Map<Long, Long> userByReg = new HashMap<>();
        for (Registration r : registrationMapper.selectList(Wrappers.<Registration>lambdaQuery()
                .eq(Registration::getActiveFlag, 1))) {
            userByReg.put(r.getId(), r.getUserId());
        }
        Map<Long, int[]> tally = new HashMap<>();
        for (MatchResult r : resultMapper.selectList(Wrappers.<MatchResult>lambdaQuery()
                .eq(MatchResult::getActiveFlag, 1))) {
            Long uid = userByReg.get(r.getRegistrationId());
            if (uid == null || (eventId != null && !eventId.equals(r.getEventId()))) continue;
            int[] t = tally.computeIfAbsent(uid, k -> new int[3]);
            switch (r.getResult()) {
                case "win" -> t[0] += 1;
                case "lose" -> t[1] += 1;
                case "walkover" -> t[2] += 1;
                default -> { }
            }
        }
        List<Map<String, Object>> rows = new ArrayList<>();
        for (Ranking r : all) {
            User user = r.getUserId() == null ? null : userMapper.selectById(r.getUserId());
            Long cid = user == null ? null : user.getCollegeId();
            if (collegeId != null && !collegeId.equals(cid)) continue;
            int[] t = tally.getOrDefault(r.getUserId(), new int[]{0, 0, 0});
            rows.add(view(r, user, cid, t));
        }
        boolean asc = order == null ? "rankNo".equals(sortCol) : "asc".equalsIgnoreCase(order);
        rows.sort((x, y) -> {
            int c = switch (sortCol) {
                case "points" -> Integer.compare((int) x.get("points"), (int) y.get("points"));
                case "wins" -> Integer.compare((int) x.get("wins"), (int) y.get("wins"));
                default -> Integer.compare((int) x.get("rankNo"), (int) y.get("rankNo"));
            };
            if (c != 0) return asc ? c : -c;
            int r = Integer.compare((int) x.get("rankNo"), (int) y.get("rankNo"));
            return r != 0 ? r : Long.compare((long) x.get("userId"), (long) y.get("userId"));
        });
        return CollegeService.slice(rows, p, size);
    }

    public Map<String, Object> get(long id) {
        Ranking r = rankingMapper.selectById(id);
        if (r == null) throw Biz.notFound("排名记录不存在");
        return viewWithDerived(r);
    }

    /** A07 §4.1：仅进行中/已结束赛事可重算；按有效成绩胜/负/轮空统计积分，重算后覆盖旧榜单。 */
    @Transactional
    public Map<String, Object> calculate(long eventId) {
        AuthContext.CurrentUser op = Authz.requireAdminOrStaff();
        Event event = eventMapper.selectById(eventId);
        if (event == null) throw Biz.notFound("赛事不存在");
        if (!Set.of("ongoing", "finished").contains(event.getStatus())) {
            throw Biz.unprocessable("仅进行中或已结束的赛事可重算积分");
        }
        PointRule rule = pointRuleMapper.selectOne(Wrappers.<PointRule>lambdaQuery()
                .eq(PointRule::getIsActive, 1).orderByDesc(PointRule::getId).last("LIMIT 1"));
        if (rule == null) throw Biz.unprocessable("缺少生效的积分规则，无法计算排名");

        List<Registration> regs = registrationMapper.selectList(Wrappers.<Registration>lambdaQuery()
                .eq(Registration::getEventId, eventId)
                .eq(Registration::getActiveFlag, 1)
                .eq(Registration::getStatus, "confirmed"));
        List<MatchResult> results = resultMapper.selectList(Wrappers.<MatchResult>lambdaQuery()
                .eq(MatchResult::getEventId, eventId)
                .eq(MatchResult::getActiveFlag, 1));

        Map<Long, int[]> tally = new LinkedHashMap<>();
        for (Registration reg : regs) tally.put(reg.getId(), new int[]{0, 0, 0});
        for (MatchResult r : results) {
            int[] self = tally.get(r.getRegistrationId());
            if (self == null) continue;
            switch (r.getResult()) {
                case "win" -> self[0] += 1;
                case "lose" -> self[1] += 1;
                case "walkover" -> self[2] += 1;
                default -> { }
            }
        }
        List<Map<String, Object>> ranked = new ArrayList<>();
        for (Registration reg : regs) {
            int[] t = tally.get(reg.getId());
            int points = t[0] * rule.getWinPoints() + t[1] * rule.getLosePoints() + t[2] * rule.getWalkoverPoints();
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("reg", reg);
            row.put("wins", t[0]);
            row.put("losses", t[1]);
            row.put("walkovers", t[2]);
            row.put("points", points);
            ranked.add(row);
        }
        // 排序：积分降序 → 胜场降序 → 用户 id 升序
        ranked.sort((x, y) -> {
            int c = Integer.compare((int) y.get("points"), (int) x.get("points"));
            if (c != 0) return c;
            c = Integer.compare((int) y.get("wins"), (int) x.get("wins"));
            if (c != 0) return c;
            return Long.compare(((Registration) x.get("reg")).getUserId(), ((Registration) y.get("reg")).getUserId());
        });

        rankingMapper.delete(Wrappers.<Ranking>lambdaQuery().eq(Ranking::getEventId, eventId));
        int rank = 0;
        LocalDateTime now = LocalDateTime.now();
        for (Map<String, Object> row : ranked) {
            rank += 1;
            Registration reg = (Registration) row.get("reg");
            Ranking rk = new Ranking();
            rk.setEventId(eventId);
            rk.setUserId(reg.getUserId());
            rk.setRankNo(rank);
            rk.setPoints((int) row.get("points"));
            rk.setRuleVersion(rule.getVersion());
            rk.setCalculatedAt(now);
            rankingMapper.insert(rk);
        }
        auditService.log(op, "calculate", "rankings", eventId, "重算积分榜 " + rank + " 条，规则 " + rule.getVersion());
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("eventId", eventId);
        out.put("count", rank);
        out.put("ruleVersion", rule.getVersion());
        out.put("calculatedAt", now);
        return out;
    }

    private Map<String, Object> viewWithDerived(Ranking r) {
        User user = r.getUserId() == null ? null : userMapper.selectById(r.getUserId());
        Long cid = user == null ? null : user.getCollegeId();
        int[] t = new int[]{0, 0, 0};
        List<Registration> regs = registrationMapper.selectList(Wrappers.<Registration>lambdaQuery()
                .eq(Registration::getUserId, r.getUserId()).eq(Registration::getActiveFlag, 1));
        Set<Long> regIds = new java.util.HashSet<>(regs.stream().map(Registration::getId).toList());
        for (MatchResult m : resultMapper.selectList(Wrappers.<MatchResult>lambdaQuery()
                .eq(MatchResult::getEventId, r.getEventId()).eq(MatchResult::getActiveFlag, 1))) {
            if (!regIds.contains(m.getRegistrationId())) continue;
            switch (m.getResult()) {
                case "win" -> t[0] += 1;
                case "lose" -> t[1] += 1;
                case "walkover" -> t[2] += 1;
                default -> { }
            }
        }
        return view(r, user, cid, t);
    }

    private Map<String, Object> view(Ranking r, User user, Long cid, int[] t) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", r.getId());
        m.put("eventId", r.getEventId());
        Event event = r.getEventId() == null ? null : eventMapper.selectById(r.getEventId());
        m.put("eventName", event == null ? null : event.getName());
        m.put("rankNo", r.getRankNo());
        m.put("userId", r.getUserId());
        m.put("userNo", UserService.userNo(r.getUserId()));
        m.put("realNameMasked", user == null ? null : user.getRealNameMasked());
        m.put("collegeId", cid);
        University college = cid == null ? null : universityMapper.selectById(cid);
        m.put("collegeName", college == null ? null : college.getName());
        m.put("wins", t[0]);
        m.put("losses", t[1]);
        m.put("walkovers", t[2]);
        m.put("points", r.getPoints());
        m.put("ruleVersion", r.getRuleVersion());
        m.put("updatedAt", r.getCalculatedAt());
        m.put("calculatedAt", r.getCalculatedAt());
        return m;
    }
}
