package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.entity.Event;
import edu.example.pingpong.entity.MatchResult;
import edu.example.pingpong.entity.Ranking;
import edu.example.pingpong.entity.Registration;
import edu.example.pingpong.entity.University;
import edu.example.pingpong.entity.User;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.mapper.MatchResultMapper;
import edu.example.pingpong.mapper.RankingMapper;
import edu.example.pingpong.mapper.RegistrationMapper;
import edu.example.pingpong.mapper.UniversityMapper;
import edu.example.pingpong.mapper.UserMapper;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Service
public class StatisticsService {
    private final EventMapper eventMapper;
    private final UniversityMapper universityMapper;
    private final UserMapper userMapper;
    private final RegistrationMapper registrationMapper;
    private final MatchResultMapper resultMapper;
    private final RankingMapper rankingMapper;

    public StatisticsService(EventMapper eventMapper, UniversityMapper universityMapper,
                             UserMapper userMapper, RegistrationMapper registrationMapper,
                             MatchResultMapper resultMapper, RankingMapper rankingMapper) {
        this.eventMapper = eventMapper;
        this.universityMapper = universityMapper;
        this.userMapper = userMapper;
        this.registrationMapper = registrationMapper;
        this.resultMapper = resultMapper;
        this.rankingMapper = rankingMapper;
    }

    public Map<String, Object> summary(Long eventId, Long collegeId) {
        List<Registration> regs = registrationMapper.selectList(Wrappers.<Registration>lambdaQuery()
                .eq(Registration::getActiveFlag, 1).eq(Registration::getStatus, "confirmed"));
        List<Event> events = eventMapper.selectList(Wrappers.<Event>lambdaQuery());
        List<MatchResult> results = resultMapper.selectList(Wrappers.<MatchResult>lambdaQuery()
                .eq(MatchResult::getActiveFlag, 1));
        List<User> athletes = userMapper.selectList(Wrappers.<User>lambdaQuery().eq(User::getRole, "athlete"));
        Set<Long> memberIds = null;
        if (collegeId != null) {
            memberIds = new HashSet<>(userMapper.selectList(Wrappers.<User>lambdaQuery()
                    .eq(User::getCollegeId, collegeId)).stream().map(User::getId).toList());
        }
        if (eventId != null) {
            regs = regs.stream().filter(r -> eventId.equals(r.getEventId())).toList();
            events = events.stream().filter(e -> eventId.equals(e.getId())).toList();
            results = results.stream().filter(r -> eventId.equals(r.getEventId())).toList();
        }
        if (memberIds != null) {
            Set<Long> members = memberIds;
            regs = regs.stream().filter(r -> members.contains(r.getUserId())).toList();
            events = events.stream().filter(e -> collegeId.equals(e.getCollegeId())).toList();
            Set<Long> regIds = new HashSet<>(regs.stream().map(Registration::getId).toList());
            results = results.stream().filter(r -> regIds.contains(r.getRegistrationId())).toList();
        }
        long participants = regs.stream().map(Registration::getUserId).distinct().count();
        long wins = results.stream().filter(r -> "win".equals(r.getResult())).count();
        long loses = results.stream().filter(r -> "lose".equals(r.getResult())).count();
        long walkovers = results.stream().filter(r -> "walkover".equals(r.getResult())).count();
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("eventCount", events.size());
        out.put("collegeCount", collegeId == null ? universityMapper.selectCount(Wrappers.<University>lambdaQuery()) : 1L);
        out.put("participantCount", participants);
        out.put("athleteCount", athletes.size());
        out.put("matchCount", results.size());
        out.put("winCount", wins);
        out.put("loseCount", loses);
        out.put("walkoverCount", walkovers);
        return out;
    }

    /** 附加：按高校聚合（不改变 A07 契约；供统计图使用）。 */
    public List<Map<String, Object>> byCollege() {
        List<University> colleges = universityMapper.selectList(Wrappers.<University>lambdaQuery().orderByAsc(University::getName));
        List<User> users = userMapper.selectList(Wrappers.<User>lambdaQuery());
        List<Registration> regs = registrationMapper.selectList(Wrappers.<Registration>lambdaQuery()
                .eq(Registration::getActiveFlag, 1).eq(Registration::getStatus, "confirmed"));
        List<MatchResult> results = resultMapper.selectList(Wrappers.<MatchResult>lambdaQuery()
                .eq(MatchResult::getActiveFlag, 1));
        List<Ranking> rankings = rankingMapper.selectList(Wrappers.<Ranking>lambdaQuery());
        Map<Long, Long> collegeByUser = new HashMap<>();
        for (User u : users) if (u.getCollegeId() != null) collegeByUser.put(u.getId(), u.getCollegeId());
        Map<Long, Long> userByReg = new HashMap<>();
        for (Registration r : regs) userByReg.put(r.getId(), r.getUserId());
        List<Map<String, Object>> rows = new ArrayList<>();
        for (University c : colleges) {
            Set<Long> members = new HashSet<>();
            for (User u : users) if (c.getId().equals(u.getCollegeId())) members.add(u.getId());
            long participantCount = regs.stream().filter(r -> members.contains(r.getUserId())).map(Registration::getUserId).distinct().count();
            long wins = results.stream().filter(r -> {
                Long uid = userByReg.get(r.getRegistrationId());
                return uid != null && members.contains(uid) && "win".equals(r.getResult());
            }).count();
            long points = rankings.stream().filter(r -> members.contains(r.getUserId()))
                    .mapToLong(r -> r.getPoints() == null ? 0 : r.getPoints()).sum();
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("collegeId", c.getId());
            m.put("collegeName", c.getName());
            m.put("participantCount", participantCount);
            m.put("winCount", wins);
            m.put("points", points);
            rows.add(m);
        }
        return rows;
    }
}
