package edu.example.pingpong.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.toolkit.Wrappers;
import edu.example.pingpong.common.Biz;
import edu.example.pingpong.common.PageData;
import edu.example.pingpong.common.Req;
import edu.example.pingpong.entity.Announcement;
import edu.example.pingpong.entity.Event;
import edu.example.pingpong.mapper.AnnouncementMapper;
import edu.example.pingpong.mapper.EventMapper;
import edu.example.pingpong.security.AuthContext;
import edu.example.pingpong.security.Authz;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.time.format.DateTimeParseException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

@Service
public class AnnouncementService {
    private static final Set<String> STATUSES = Set.of("draft", "published", "archived");
    private static final Pattern PHONE = Pattern.compile("(?<!\\d)1[3-9]\\d{9}(?!\\d)");
    private static final Pattern EMAIL = Pattern.compile("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}");
    private static final Pattern ID_CARD = Pattern.compile("(?<!\\d)\\d{17}[\\dXx](?!\\d)");

    private final AnnouncementMapper announcementMapper;
    private final EventMapper eventMapper;
    private final AuditService auditService;

    public AnnouncementService(AnnouncementMapper announcementMapper, EventMapper eventMapper,
                               AuditService auditService) {
        this.announcementMapper = announcementMapper;
        this.eventMapper = eventMapper;
        this.auditService = auditService;
    }

    public PageData<Map<String, Object>> list(Integer page, Integer pageSize, Long eventId, String status, String keyword) {
        AuthContext.CurrentUser current = AuthContext.get();
        boolean privileged = current != null && Set.of("admin", "staff").contains(current.role());
        int p = Req.page(page);
        int size = Req.pageSize(pageSize);
        QueryWrapper<Announcement> wrapper = Wrappers.query();
        if (eventId != null) wrapper.eq("event_id", eventId);
        if (status != null && !status.isBlank()) {
            if (!STATUSES.contains(status)) throw Biz.badRequest("status 仅支持 draft/published/archived");
            wrapper.eq("status", status);
        } else if (!privileged) {
            wrapper.eq("status", "published");
        }
        if (keyword != null && !keyword.isBlank()) {
            String kw = keyword.trim();
            wrapper.and(w -> w.like("title", kw).or().like("content", kw));
        }
        wrapper.orderByDesc("published_at").orderByDesc("id");
        List<Announcement> all = announcementMapper.selectList(wrapper);
        return CollegeService.slice(all.stream().map(this::view).toList(), p, size);
    }

    public Map<String, Object> get(long id) {
        Announcement a = find(id);
        AuthContext.CurrentUser current = AuthContext.get();
        boolean privileged = current != null && Set.of("admin", "staff").contains(current.role());
        if (!"published".equals(a.getStatus()) && !privileged) throw Biz.notFound("公告不存在或尚未发布");
        return view(a);
    }

    @Transactional
    public Map<String, Object> create(Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        Announcement a = new Announcement();
        applyBody(a, body, true);
        a.setStatus("draft");
        a.setCreatedBy(op.id());
        announcementMapper.insert(a);
        auditService.log(op, "create", "announcements", a.getId(), "新增公告 " + a.getTitle());
        return view(find(a.getId()));
    }

    @Transactional
    public Map<String, Object> update(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        Announcement a = find(id);
        applyBody(a, body, false);
        announcementMapper.updateById(a);
        auditService.log(op, "update", "announcements", a.getId(), "编辑公告 " + a.getTitle());
        return view(find(id));
    }

    @Transactional
    public Map<String, Object> patchStatus(long id, Map<String, Object> body) {
        AuthContext.CurrentUser op = Authz.requireAdmin();
        Announcement a = find(id);
        String target = Req.str(body, "status", 16);
        if (!STATUSES.contains(target)) throw Biz.badRequest("status 仅支持 draft/published/archived");
        a.setStatus(target);
        if ("published".equals(target) && a.getPublishedAt() == null) a.setPublishedAt(LocalDateTime.now());
        if (!"published".equals(target)) a.setPublishedAt(null);
        announcementMapper.updateById(a);
        auditService.log(op, "update", "announcements", a.getId(), "公告状态 " + target);
        return view(find(id));
    }

    private void applyBody(Announcement a, Map<String, Object> body, boolean creating) {
        if (creating || body.containsKey("eventId")) {
            Long eventId = Req.optLng(body, "eventId");
            if (eventId != null && eventMapper.selectById(eventId) == null) throw Biz.badRequest("关联赛事不存在");
            a.setEventId(eventId);
        }
        if (creating || body.containsKey("title")) a.setTitle(Req.str(body, "title", 160));
        if (creating || body.containsKey("content")) a.setContent(Req.str(body, "content", 8000));
        if (containsPii(a.getTitle()) || containsPii(a.getContent())) {
            throw Biz.unprocessable("公告正文疑似包含手机号、邮箱或身份证号，请先脱敏后再发布");
        }
        if (body.containsKey("publishedAt") && body.get("publishedAt") != null) {
            try {
                a.setPublishedAt(LocalDateTime.parse(Req.str(body, "publishedAt", 40)));
            } catch (DateTimeParseException ex) {
                throw Biz.badRequest("publishedAt 需为 ISO 本地时间");
            }
        }
    }

    private boolean containsPii(String text) {
        if (text == null) return false;
        return PHONE.matcher(text).find() || EMAIL.matcher(text).find() || ID_CARD.matcher(text).find();
    }

    private Announcement find(long id) {
        Announcement a = announcementMapper.selectById(id);
        if (a == null) throw Biz.notFound("公告不存在");
        return a;
    }

    public Map<String, Object> view(Announcement a) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", a.getId());
        m.put("eventId", a.getEventId());
        Event event = a.getEventId() == null ? null : eventMapper.selectById(a.getEventId());
        m.put("eventName", event == null ? null : event.getName());
        m.put("title", a.getTitle());
        m.put("content", a.getContent());
        m.put("status", a.getStatus());
        m.put("publishedAt", a.getPublishedAt());
        m.put("createdBy", a.getCreatedBy());
        m.put("createdAt", a.getCreatedAt());
        m.put("updatedAt", a.getUpdatedAt());
        return m;
    }
}
