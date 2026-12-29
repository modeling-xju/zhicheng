-- =====================================================================
-- A05 DDL · 高校乒乓球赛事管理系统 · MySQL 8.0
-- 库：pingpong_league ｜ 引擎：InnoDB ｜ 字符集：utf8mb4
-- 说明：仅模拟数据；L3 字段密文/哈希/掩码；禁止明文入库
-- =====================================================================

CREATE DATABASE IF NOT EXISTS `pingpong_league`
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE `pingpong_league`;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------------
-- 1. universities 高校
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `universities` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `code`        VARCHAR(32)     NOT NULL COMMENT '高校代码（唯一）',
  `name`        VARCHAR(100)    NOT NULL COMMENT '高校名称',
  `region`      VARCHAR(64)     NOT NULL COMMENT '所在地区',
  `status`      VARCHAR(16)     NOT NULL DEFAULT 'active' COMMENT '状态：active/inactive',
  `created_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_universities_code` (`code`),
  KEY `idx_universities_name` (`name`),
  KEY `idx_universities_region_status` (`region`, `status`),
  CONSTRAINT `chk_universities_status` CHECK (`status` IN ('active','inactive'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='高校信息';

-- ---------------------------------------------------------------------
-- 2. users 用户
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `users` (
  `id`                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `username`          VARCHAR(64)     NOT NULL COMMENT '登录账号（唯一）',
  `password_hash`     VARCHAR(100)    NOT NULL COMMENT '口令哈希（BCrypt，禁止明文）',
  `real_name`         VARCHAR(64)     NOT NULL COMMENT '姓名（L3，禁止明文展示/日志）',
  `real_name_masked`  VARCHAR(64)     NOT NULL COMMENT '姓名掩码（如 王**）',
  `role`              VARCHAR(16)     NOT NULL DEFAULT 'athlete' COMMENT '角色：admin/staff/athlete',
  `phone_cipher`      VARBINARY(256)  NULL COMMENT '手机号密文（AES-GCM）',
  `phone_hash`        CHAR(64)        NULL COMMENT '手机号检索哈希（HMAC-SHA256）',
  `phone_masked`      VARCHAR(20)     NULL COMMENT '手机号掩码（如 138****8000）',
  `email_cipher`      VARBINARY(256)  NULL COMMENT '邮箱密文（AES-GCM）',
  `email_hash`        CHAR(64)        NULL COMMENT '邮箱检索哈希（HMAC-SHA256）',
  `email_masked`      VARCHAR(64)     NULL COMMENT '邮箱掩码（如 li***@example.edu.cn）',
  `student_no_cipher` VARBINARY(256)  NULL COMMENT '学号密文（虚构编号）',
  `student_no_hash`   CHAR(64)        NULL COMMENT '学号检索哈希（HMAC-SHA256）',
  `student_no_masked` VARCHAR(20)     NULL COMMENT '学号掩码（如 20****01）',
  `college_id`        BIGINT UNSIGNED NOT NULL COMMENT '所属高校',
  `status`            VARCHAR(16)     NOT NULL DEFAULT 'active' COMMENT '状态：active/banned',
  `last_login_at`     DATETIME        NULL COMMENT '最近登录时间',
  `created_at`        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_users_username` (`username`),
  UNIQUE KEY `uk_users_phone_hash` (`phone_hash`),
  UNIQUE KEY `uk_users_email_hash` (`email_hash`),
  UNIQUE KEY `uk_users_student_no_hash` (`student_no_hash`),
  KEY `idx_users_college_role_status` (`college_id`, `role`, `status`),
  KEY `idx_users_role_created` (`role`, `created_at`),
  KEY `idx_users_status_last_login` (`status`, `last_login_at`),
  CONSTRAINT `fk_users_college` FOREIGN KEY (`college_id`) REFERENCES `universities` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_users_role` CHECK (`role` IN ('admin','staff','athlete')),
  CONSTRAINT `chk_users_status` CHECK (`status` IN ('active','banned'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='用户账号与角色';

-- ---------------------------------------------------------------------
-- 3. events 赛事
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `events` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `name`        VARCHAR(120)    NOT NULL COMMENT '赛事名称',
  `start_time`  DATETIME        NOT NULL COMMENT '开始时间',
  `end_time`    DATETIME        NOT NULL COMMENT '结束时间',
  `location`    VARCHAR(120)    NOT NULL COMMENT '地点',
  `format`      VARCHAR(32)     NOT NULL DEFAULT 'single_elimination' COMMENT '赛制：single_elimination/round_robin',
  `status`      VARCHAR(16)     NOT NULL DEFAULT 'draft' COMMENT '状态：draft/open/ongoing/finished',
  `college_id`  BIGINT UNSIGNED NOT NULL COMMENT '主办高校',
  `created_by`  BIGINT UNSIGNED NOT NULL COMMENT '创建人',
  `created_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_events_college_status_start` (`college_id`, `status`, `start_time`),
  KEY `idx_events_status_start` (`status`, `start_time`),
  KEY `idx_events_created_by` (`created_by`),
  CONSTRAINT `fk_events_college` FOREIGN KEY (`college_id`) REFERENCES `universities` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_events_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_events_status` CHECK (`status` IN ('draft','open','ongoing','finished')),
  CONSTRAINT `chk_events_format` CHECK (`format` IN ('single_elimination','round_robin')),
  CONSTRAINT `chk_events_time` CHECK (`end_time` > `start_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='赛事信息';

-- ---------------------------------------------------------------------
-- 4. registrations 报名
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `registrations` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `registration_no` VARCHAR(32)     NOT NULL COMMENT '报名编号（唯一）',
  `event_id`        BIGINT UNSIGNED NOT NULL COMMENT '赛事',
  `user_id`         BIGINT UNSIGNED NOT NULL COMMENT '用户',
  `status`          VARCHAR(16)     NOT NULL DEFAULT 'pending' COMMENT '状态：pending/confirmed/cancelled',
  `active_flag`     TINYINT         NOT NULL DEFAULT 1 COMMENT '有效报名标记：1=有效，0=已取消',
  `idempotency_key` VARCHAR(64)     NULL COMMENT '幂等键（重复提交去重）',
  `created_by`      BIGINT UNSIGNED NOT NULL COMMENT '登记人',
  `created_at`      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_registrations_no` (`registration_no`),
  UNIQUE KEY `uk_registrations_idem` (`idempotency_key`),
  UNIQUE KEY `uk_registrations_active` (`event_id`, `user_id`, `active_flag`),
  KEY `idx_registrations_user_status` (`user_id`, `status`, `created_at`),
  KEY `idx_registrations_event_status` (`event_id`, `status`, `created_at`),
  KEY `idx_registrations_created_by` (`created_by`),
  CONSTRAINT `fk_registrations_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_registrations_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_registrations_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_registrations_status` CHECK (`status` IN ('pending','confirmed','cancelled')),
  CONSTRAINT `chk_registrations_active_flag` CHECK (`active_flag` IN (0,1)),
  CONSTRAINT `chk_registrations_status_flag` CHECK (
    (`status` = 'cancelled' AND `active_flag` = 0) OR
    (`status` IN ('pending','confirmed') AND `active_flag` = 1)
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='报名记录';

-- ---------------------------------------------------------------------
-- 5. match_results 比赛成绩
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `match_results` (
  `id`                        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `event_id`                  BIGINT UNSIGNED NOT NULL COMMENT '赛事',
  `registration_id`           BIGINT UNSIGNED NOT NULL COMMENT '参赛方报名',
  `round`                     VARCHAR(32)     NOT NULL COMMENT '轮次（如 R16/QF/SF/F）',
  `opponent_registration_id`  BIGINT UNSIGNED NULL COMMENT '对手方报名',
  `score_a`                   INT             NOT NULL COMMENT '参赛方比分',
  `score_b`                   INT             NOT NULL COMMENT '对手方比分',
  `result`                    VARCHAR(8)      NOT NULL COMMENT '结果：win/lose/walkover',
  `active_flag`               TINYINT         NOT NULL DEFAULT 1 COMMENT '有效成绩标记：1=有效，0=作废',
  `idempotency_key`           VARCHAR(64)     NULL COMMENT '幂等键（重复录入去重）',
  `recorded_by`               BIGINT UNSIGNED NOT NULL COMMENT '录入人',
  `created_at`                DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`                DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_results_idem` (`idempotency_key`),
  UNIQUE KEY `uk_results_active` (`event_id`, `registration_id`, `round`, `active_flag`),
  KEY `idx_results_event_round` (`event_id`, `round`, `created_at`),
  KEY `idx_results_registration` (`registration_id`, `active_flag`),
  KEY `idx_results_opponent` (`opponent_registration_id`),
  KEY `idx_results_recorded_by` (`recorded_by`),
  CONSTRAINT `fk_results_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_results_registration` FOREIGN KEY (`registration_id`) REFERENCES `registrations` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_results_opponent` FOREIGN KEY (`opponent_registration_id`) REFERENCES `registrations` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_results_recorded_by` FOREIGN KEY (`recorded_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_results_scores` CHECK (`score_a` >= 0 AND `score_b` >= 0),
  CONSTRAINT `chk_results_result` CHECK (`result` IN ('win','lose','walkover')),
  CONSTRAINT `chk_results_active_flag` CHECK (`active_flag` IN (0,1)),
  CONSTRAINT `chk_results_result_score` CHECK (
    (`result` = 'win'  AND `score_a` > `score_b`) OR
    (`result` = 'lose' AND `score_a` < `score_b`) OR
    (`result` = 'walkover')
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='比赛成绩';

-- ---------------------------------------------------------------------
-- 6. rankings 积分排名
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `rankings` (
  `id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `event_id`      BIGINT UNSIGNED NOT NULL COMMENT '赛事',
  `user_id`       BIGINT UNSIGNED NOT NULL COMMENT '用户',
  `points`        INT             NOT NULL DEFAULT 0 COMMENT '积分',
  `rank_no`       INT             NOT NULL COMMENT '排名',
  `rule_version`  VARCHAR(16)     NOT NULL COMMENT '积分规则版本',
  `calculated_at` DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '计算时间',
  `created_at`    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_rankings_event_user` (`event_id`, `user_id`),
  KEY `idx_rankings_event_points` (`event_id`, `points` DESC, `rank_no` ASC),
  KEY `idx_rankings_user` (`user_id`),
  CONSTRAINT `fk_rankings_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_rankings_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_rankings_points` CHECK (`points` >= 0),
  CONSTRAINT `chk_rankings_rank_no` CHECK (`rank_no` >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='积分排名';

-- ---------------------------------------------------------------------
-- 7. announcements 公告
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `announcements` (
  `id`           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `event_id`     BIGINT UNSIGNED NULL COMMENT '关联赛事（可空）',
  `title`        VARCHAR(150)    NOT NULL COMMENT '标题',
  `content`      TEXT            NOT NULL COMMENT '正文（禁止夹带个人信息）',
  `status`       VARCHAR(16)     NOT NULL DEFAULT 'draft' COMMENT '状态：draft/published/archived',
  `published_at` DATETIME        NULL COMMENT '发布时间',
  `created_by`   BIGINT UNSIGNED NOT NULL COMMENT '创建人',
  `created_at`   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_announcements_status_published` (`status`, `published_at`),
  KEY `idx_announcements_event_status` (`event_id`, `status`),
  KEY `idx_announcements_created_by` (`created_by`),
  CONSTRAINT `fk_announcements_event` FOREIGN KEY (`event_id`) REFERENCES `events` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `fk_announcements_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_announcements_status` CHECK (`status` IN ('draft','published','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='赛事公告';

-- ---------------------------------------------------------------------
-- 8. audit_logs 审计日志（辅助表）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `audit_logs` (
  `id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `operator_id`     BIGINT UNSIGNED NULL COMMENT '操作人（可空，系统任务）',
  `operator_masked` VARCHAR(64)     NOT NULL COMMENT '操作人掩码（如 u***01）',
  `action`          VARCHAR(64)     NOT NULL COMMENT '动作：login/logout/create/update/delete/export/calculate/backup',
  `target_type`     VARCHAR(32)     NOT NULL COMMENT '对象类型：universities/users/events/registrations/match_results/rankings/announcements',
  `target_id`       BIGINT UNSIGNED NULL COMMENT '对象主键',
  `detail`          VARCHAR(500)    NULL COMMENT '脱敏摘要（禁止 L3 原文）',
  `result`          VARCHAR(16)     NOT NULL DEFAULT 'success' COMMENT '结果：success/fail',
  `created_at`      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_audit_created` (`created_at`),
  KEY `idx_audit_operator_created` (`operator_id`, `created_at`),
  KEY `idx_audit_action_created` (`action`, `created_at`),
  KEY `idx_audit_target` (`target_type`, `target_id`),
  CONSTRAINT `fk_audit_operator` FOREIGN KEY (`operator_id`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE SET NULL,
  CONSTRAINT `chk_audit_result` CHECK (`result` IN ('success','fail'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='审计日志（脱敏）';

-- ---------------------------------------------------------------------
-- 9. point_rules 积分规则版本（辅助表）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `point_rules` (
  `id`               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
  `version`          VARCHAR(16)     NOT NULL COMMENT '规则版本（唯一）',
  `win_points`       INT             NOT NULL DEFAULT 2 COMMENT '胜场积分',
  `lose_points`      INT             NOT NULL DEFAULT 1 COMMENT '负场积分',
  `walkover_points`  INT             NOT NULL DEFAULT 0 COMMENT '弃权积分',
  `is_active`        TINYINT         NOT NULL DEFAULT 1 COMMENT '是否当前生效：1=是，0=否',
  `created_by`       BIGINT UNSIGNED NOT NULL COMMENT '创建人',
  `created_at`       DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_point_rules_version` (`version`),
  KEY `idx_point_rules_active` (`is_active`, `created_at`),
  KEY `idx_point_rules_created_by` (`created_by`),
  CONSTRAINT `fk_point_rules_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT `chk_point_rules_points` CHECK (`win_points` >= 0 AND `lose_points` >= 0 AND `walkover_points` >= 0),
  CONSTRAINT `chk_point_rules_active` CHECK (`is_active` IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='积分规则版本';

-- ---------------------------------------------------------------------
-- 10. 脱敏视图（供导出/评阅只读，禁止 L3 原文）
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW `v_users_masked` AS
SELECT
  u.`id`,
  CONCAT('U-', LPAD(u.`id`, 4, '0')) AS `user_no`,
  u.`username`,
  u.`real_name_masked` AS `real_name`,
  u.`role`,
  u.`phone_masked` AS `phone`,
  u.`email_masked` AS `email`,
  u.`student_no_masked` AS `student_no`,
  u.`college_id`,
  u.`status`,
  u.`created_at`
FROM `users` u;

CREATE OR REPLACE VIEW `v_registrations_masked` AS
SELECT
  r.`id`,
  r.`registration_no`,
  r.`event_id`,
  CONCAT('U-', LPAD(r.`user_id`, 4, '0')) AS `user_no`,
  u.`real_name_masked` AS `real_name`,
  u.`college_id`,
  r.`status`,
  r.`created_at`
FROM `registrations` r
JOIN `users` u ON u.`id` = r.`user_id`;

CREATE OR REPLACE VIEW `v_rankings_masked` AS
SELECT
  k.`id`,
  k.`event_id`,
  CONCAT('U-', LPAD(k.`user_id`, 4, '0')) AS `user_no`,
  u.`real_name_masked` AS `real_name`,
  u.`college_id`,
  k.`points`,
  k.`rank_no`,
  k.`rule_version`,
  k.`calculated_at`
FROM `rankings` k
JOIN `users` u ON u.`id` = k.`user_id`;
