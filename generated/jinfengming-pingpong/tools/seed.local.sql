SET NAMES utf8mb4;
-- =====================================================================
-- A05 种子数据 · 仅虚构/脱敏数据 · 禁止真实 PII
-- 演示账号口令统一为虚构值 Demo@2026（BCrypt 哈希见下）
-- =====================================================================
USE `pingpong_league`;

-- 高校（3 所，虚构）
INSERT INTO `universities` (`id`,`code`,`name`,`region`,`status`) VALUES
 (1,'U001','示例大学A','华东','active'),
 (2,'U002','示例大学B','华北','active'),
 (3,'U003','示例大学C','华南','active');

-- 用户（6 个：1 管理员、2 工作人员、3 运动员；口令哈希为虚构 BCrypt 示例）
-- 注意：password_hash 为 BCrypt 哈希占位（Demo@2026 的哈希需由后端生成后替换）
INSERT INTO `users`
 (`id`,`username`,`password_hash`,`real_name`,`real_name_masked`,`role`,
  `phone_cipher`,`phone_hash`,`phone_masked`,
  `email_cipher`,`email_hash`,`email_masked`,
  `student_no_cipher`,`student_no_hash`,`student_no_masked`,
  `college_id`,`status`) VALUES
 (1,'admin01','$2a$10$.H6O3rM9enLpHtJes6m82.WpP0udBt0KU911u6sGrlCuNdzmxQMcq','管理员甲','管**','admin',
  NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,1,'active'),
 (2,'staff01','$2a$10$.H6O3rM9enLpHtJes6m82.WpP0udBt0KU911u6sGrlCuNdzmxQMcq','工作人员乙','工**','staff',
  NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,1,'active'),
 (3,'staff02','$2a$10$.H6O3rM9enLpHtJes6m82.WpP0udBt0KU911u6sGrlCuNdzmxQMcq','工作人员丙','工**','staff',
  NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,2,'active'),
 (4,'athlete01','$2a$10$.H6O3rM9enLpHtJes6m82.WpP0udBt0KU911u6sGrlCuNdzmxQMcq','运动员丁','运**','athlete',
  NULL,NULL,'138****8000',NULL,NULL,'li***@example.edu.cn',NULL,NULL,'20****01',1,'active'),
 (5,'athlete02','$2a$10$.H6O3rM9enLpHtJes6m82.WpP0udBt0KU911u6sGrlCuNdzmxQMcq','运动员戊','运**','athlete',
  NULL,NULL,'138****8001',NULL,NULL,'wang***@example.edu.cn',NULL,NULL,'20****02',2,'active'),
 (6,'athlete03','$2a$10$.H6O3rM9enLpHtJes6m82.WpP0udBt0KU911u6sGrlCuNdzmxQMcq','运动员己','运**','athlete',
  NULL,NULL,'138****8002',NULL,NULL,'zhao***@example.edu.cn',NULL,NULL,'20****03',3,'active');

-- 赛事（2 场）
INSERT INTO `events` (`id`,`name`,`start_time`,`end_time`,`location`,`format`,`status`,`college_id`,`created_by`) VALUES
 (1,'2026 示例大学A乒乓球联赛','2026-03-01 09:00:00','2026-03-03 18:00:00','示例大学A体育馆','single_elimination','finished',1,2),
 (2,'2026 示例大学B乒乓球邀请赛','2026-04-10 09:00:00','2026-04-12 18:00:00','示例大学B体育馆','round_robin','draft',2,3);

-- 报名（4 条）
INSERT INTO `registrations` (`id`,`registration_no`,`event_id`,`user_id`,`status`,`active_flag`,`idempotency_key`,`created_by`) VALUES
 (1,'R-0001',1,4,'confirmed',1,'seed-reg-1',2),
 (2,'R-0002',1,5,'confirmed',1,'seed-reg-2',2),
 (3,'R-0003',1,6,'pending',1,'seed-reg-3',2),
 (4,'R-0004',2,4,'pending',1,'seed-reg-4',3);

-- 比赛成绩（2 条）
INSERT INTO `match_results` (`id`,`event_id`,`registration_id`,`round`,`opponent_registration_id`,`score_a`,`score_b`,`result`,`active_flag`,`idempotency_key`,`recorded_by`) VALUES
 (1,1,1,'R16',2,3,1,'win',1,'seed-res-1',2),
 (2,1,2,'R16',1,1,3,'lose',1,'seed-res-2',2);

-- 积分排名（2 条）
INSERT INTO `rankings` (`id`,`event_id`,`user_id`,`points`,`rank_no`,`rule_version`) VALUES
 (1,1,4,2,1,'v1'),
 (2,1,5,1,2,'v1');

-- 公告（2 条）
INSERT INTO `announcements` (`id`,`event_id`,`title`,`content`,`status`,`published_at`,`created_by`) VALUES
 (1,1,'2026 示例大学A乒乓球联赛报名通知','请各参赛运动员于 2026-02-20 前完成报名。','published','2026-02-01 10:00:00',1),
 (2,NULL,'系统使用说明','本系统仅用于课程演示，数据均为虚构。','published','2026-01-15 09:00:00',1);

-- 积分规则（1 条）
INSERT INTO `point_rules` (`id`,`version`,`win_points`,`lose_points`,`walkover_points`,`is_active`,`created_by`) VALUES
 (1,'v1',2,1,0,1,1);

-- 审计日志（2 条，脱敏）
INSERT INTO `audit_logs` (`id`,`operator_id`,`operator_masked`,`action`,`target_type`,`target_id`,`detail`,`result`) VALUES
 (1,1,'u***01','create','universities',1,'新增高校 U001','success'),
 (2,2,'u***02','create','registrations',1,'登记报名 R-0001','success');
