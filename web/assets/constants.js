/**
 * constants.js — 前端兜底元数据与表单结构。
 * 运行期一律以 GET /api/meta 为准；此处仅保证后端字段偶发缺失时界面仍可工作。
 */

export const APP_FALLBACK = {
  name: '智程提示词工坊',
  english: 'ZHICHENG PROMPT WORKSHOP',
  tagline: '把项目流程，炼成提示词',
  subtitle: '软件工程 + 项目管理双标准，十三道工序的提示词工作台',
  version: '1.0.0',
  port: 8787,
};

export const STAGES_FALLBACK = [
  { key: 'initiation', no: 1, verb: '立', label: '立项与规划', english: 'INITIATE', subtitle: '把想法立成可验收的项目基线', agents: ['privacy', 'requirements', 'evm'] },
  { key: 'design', no: 2, verb: '绘', label: '规划设计', english: 'DESIGN', subtitle: '先画图，再写代码', agents: ['diagrams', 'database'] },
  { key: 'build', no: 3, verb: '造', label: '开发实现', english: 'BUILD', subtitle: '前端、后端、版本、日志同频落地', agents: ['frontend', 'backend', 'version', 'logging'] },
  { key: 'assure', no: 4, verb: '守', label: '测试运维', english: 'ASSURE', subtitle: '把安全、质量、文档与回滚守成底线', agents: ['security', 'docs'] },
  { key: 'retro', no: 5, verb: '炼', label: '复盘迭代', english: 'REFLECT', subtitle: '让每一次使用结果，都炼成下一次的顺手', agents: ['change', 'feedback'] },
];

export const AGENTS_FALLBACK = [
  { key: 'privacy', id: 'A01', stage: 'initiation', name: '脱敏预检 Agent', glyph: '脱', en: 'Privacy Preflight', tagline: '先给敏感信息上锁，再让提示词出门', deps: [] },
  { key: 'requirements', id: 'A02', stage: 'initiation', name: '需求立项 Agent', glyph: '需', en: 'Requirements & Charter', tagline: '把模糊想法，立成可验收的需求基线', deps: ['privacy'] },
  { key: 'evm', id: 'A03', stage: 'initiation', name: '挣值分析 Agent', glyph: '挣', en: 'WBS & Earned Value', tagline: '用 WBS 和挣值，把计划变成可体检的基线', deps: ['requirements'] },
  { key: 'diagrams', id: 'A04', stage: 'design', name: '图纸生成 Agent', glyph: '图', en: 'Diagram Studio', tagline: '五张图纸先行，让 AI 和你看到同一张蓝图', deps: ['requirements', 'evm'] },
  { key: 'database', id: 'A05', stage: 'design', name: '数据库设计 Agent', glyph: '库', en: 'Database Design', tagline: '把 ER 图，落成能迁移、能回滚的表结构', deps: ['requirements', 'diagrams'] },
  { key: 'frontend', id: 'A06', stage: 'build', name: '前端开发 Agent', glyph: '前', en: 'Frontend Engineering', tagline: '从页面地图到接口需求，先把前端契约讲清', deps: ['requirements', 'diagrams', 'database'] },
  { key: 'backend', id: 'A07', stage: 'build', name: '后端开发 Agent', glyph: '后', en: 'Backend Engineering', tagline: '定稿接口契约，把事务、异常与权限写进代码骨架', deps: ['requirements', 'diagrams', 'database', 'frontend'] },
  { key: 'version', id: 'A08', stage: 'build', name: '版本管理 Agent', glyph: '版', en: 'Version & Release', tagline: '分支、提交、发布、回滚，一套规则管到底', deps: ['requirements', 'database', 'frontend', 'backend'] },
  { key: 'logging', id: 'A09', stage: 'build', name: '日志规范 Agent', glyph: '日', en: 'Logging & Observability', tagline: '从埋点到排障，让日志能回答“发生了什么”', deps: ['requirements', 'database', 'frontend', 'backend', 'version'] },
  { key: 'security', id: 'A10', stage: 'assure', name: '安全质量 Agent', glyph: '安', en: 'Security · Quality · Resilience', tagline: '把上线风险，关进可验证的笼子', deps: ['privacy', 'requirements', 'evm', 'diagrams', 'database', 'frontend', 'backend', 'version', 'logging'] },
  { key: 'docs', id: 'A11', stage: 'assure', name: '文档对齐 Agent', glyph: '档', en: 'Documentation Alignment', tagline: '把散落的产物，对齐成一套可交作业的文档', deps: ['requirements', 'evm', 'diagrams', 'database', 'frontend', 'backend', 'version', 'logging', 'security'] },
  { key: 'change', id: 'A12', stage: 'retro', name: '变更感知 Agent', glyph: '变', en: 'Change Awareness', tagline: '改一处，只重算该重算的那几处', deps: ['requirements', 'evm', 'diagrams', 'database', 'frontend', 'backend', 'version', 'logging', 'security', 'docs'] },
  { key: 'feedback', id: 'A13', stage: 'retro', name: '反馈迭代 Agent', glyph: '馈', en: 'Feedback Synthesis', tagline: '让每一次使用结果，都变成下一次更顺手', deps: ['docs', 'change'] },
];

export const OPTIONS_FALLBACK = {
  project_types: [
    { value: 'course', label: '课程设计', hint: '对齐课程评分点、答辩与文档模板' },
    { value: 'capstone', label: '毕业设计 / 综合项目', hint: '强调工作量、创新点与完整交付' },
    { value: 'web', label: 'Web 应用', hint: '真实上线视角，重接口、安全与性能' },
    { value: 'mini', label: '小程序 / 移动端', hint: '重端侧交互、包体与接口约束' },
    { value: 'research', label: '科研 / 算法原型', hint: '重实验可复现、数据与评测' },
    { value: 'other', label: '其他项目', hint: '按通用软件工程流程处理' },
  ],
  course_profiles: [
    { value: 'dual', label: '软件工程 + 项目管理（双标准）' },
    { value: 'se', label: '软件工程' },
    { value: 'pm', label: '项目管理' },
  ],
  frontend_stacks: [
    { value: 'vue3', label: 'Vue 3', detail: 'Vue 3 + Vite + Pinia + Vue Router' },
    { value: 'react', label: 'React 18', detail: 'React 18 + Vite + Zustand/Redux + React Router' },
    { value: 'uni', label: 'uni-app（小程序 / H5）', detail: 'uni-app + Vue 3 + Pinia，一套代码多端发布' },
    { value: 'vanilla', label: '原生 HTML / CSS / JS', detail: 'HTML5 + CSS3 + ES Modules，零框架' },
  ],
  backend_stacks: [
    { value: 'fastapi', label: 'Python · FastAPI', detail: 'Python 3.11+ + FastAPI + SQLAlchemy 2.0 + Pydantic v2' },
    { value: 'spring', label: 'Java · Spring Boot 3', detail: 'Java 17 + Spring Boot 3 + MyBatis-Plus / Spring Data JPA + Maven' },
    { value: 'express', label: 'Node.js · Express', detail: 'Node.js 20 + Express + Prisma + Zod' },
    { value: 'flask', label: 'Python · Flask', detail: 'Python 3.11+ + Flask + SQLAlchemy + Marshmallow' },
  ],
  databases: [
    { value: 'postgres', label: 'PostgreSQL 16', detail: 'PostgreSQL 16，支持 JSONB、事务与行级锁' },
    { value: 'mysql', label: 'MySQL 8.0', detail: 'MySQL 8.0，InnoDB、utf8mb4、事务与索引' },
    { value: 'sqlite', label: 'SQLite 3', detail: 'SQLite 3，本地文件库，适合轻量课程项目' },
  ],
  diagram_tools: [
    { value: 'both', label: 'Mermaid + Draw.io（推荐）', detail: 'Mermaid 负责可渲染预览，Draw.io 负责可继续编辑' },
    { value: 'mermaid', label: 'Mermaid', detail: '代码化、可版本管理，直接导入 Markdown / 文档' },
    { value: 'drawio', label: 'Draw.io', detail: '可视化拖拽编辑，导出 PNG / PDF' },
  ],
  deployments: [
    { value: 'docker', label: 'Docker Compose 单机编排', detail: '应用 + 数据库 + 反向代理容器化，一条命令启动' },
    { value: 'server', label: 'Linux 单机 + systemd', detail: '传统单机部署，Nginx + 进程守护' },
    { value: 'cloud', label: '云服务器 / 托管服务', detail: '云主机、托管数据库与对象存储' },
    { value: 'serverless', label: 'Serverless / 托管平台', detail: '函数计算、边缘部署或课程演示托管平台' },
  ],
  sensitivity_levels: [
    { value: 'public', label: '公开（无敏感信息）', detail: '仅含公开信息，仍建议使用模拟数据' },
    { value: 'internal', label: '内部（仅模拟数据）', detail: '课程 / 内部项目，使用虚构或脱敏数据' },
    { value: 'sensitive', label: '敏感（严格脱敏）', detail: '涉及真实个人信息或业务数据，全链路强制脱敏' },
  ],
  detail_levels: [
    { value: 'concise', label: '精简', budget: 3200, desc: '保留骨架、硬约束与验收，适合上下文紧张或小模型' },
    { value: 'standard', label: '标准', budget: 5000, desc: '推荐：结构完整、细节均衡，日常课程与项目通用' },
    { value: 'detailed', label: '详尽', budget: 6800, desc: '追加示例与扩展检查，适合复杂项目或高质量交付' },
  ],
};

export const FIELD_LABELS_FALLBACK = {
  name: '项目名称', project_type: '项目类型', course_profile: '课程 / 标准档位', description: '项目背景与目标',
  target_users: '目标用户 / 干系人', scope: '核心范围 / 模块', entities: '核心业务实体', frontend_stack: '前端技术栈',
  backend_stack: '后端技术栈', database: '数据库', diagram_tool: '绘图工具', deployment: '部署方式', team_size: '团队人数',
  planned_weeks: '计划周数', elapsed_weeks: '当前周', percent_complete: '当前完成度（%）', budget: '预算 BAC（元）',
  actual_cost: '实际成本 AC（元）', compliance: '合规要求', sensitivity_level: '敏感级别', raw_notes: '补充信息（自动脱敏）',
  extra_requirements: '额外要求', settings: '生成偏好',
};

export const TEMPLATES_FALLBACK = [
  {
    id: 'campus-market',
    name: '校园二手交易平台',
    tagline: '双标准 · 课程设计 · 前后端 + 数据库 + 版本 + 日志全链路',
    data: {
      name: '拾光集市 · 校园二手交易平台', project_type: 'course', course_profile: 'dual',
      description: '面向在校学生的校园闲置物品交易平台，支持商品发布、搜索筛选、下单交易、站内消息与评价信用；课程设计需要完整软件工程文档，并用项目管理十大知识领域与挣值分析展示过程管理。',
      target_users: '在校学生（买家/卖家）、学院管理员、课程评阅教师',
      scope: '商品发布、搜索筛选、下单交易、站内消息、评价信用、后台管理',
      entities: '用户、商品、订单、评价、消息',
      frontend_stack: 'vue3', backend_stack: 'fastapi', database: 'postgres', diagram_tool: 'both', deployment: 'docker',
      team_size: 4, planned_weeks: 12, elapsed_weeks: 8, percent_complete: 55, budget: 6400, actual_cost: 4100,
      sensitivity_level: 'internal',
      compliance: '等保 2.0 二级（课程模拟）；遵守《个人信息保护法》最小必要原则；演示数据必须脱敏。',
      raw_notes: '',
      extra_requirements: '需支持课程答辩演示；提供 Mermaid 图纸与测试报告模板；前后端接口字段必须一致；所有关键操作可回滚。',
    },
  },
  {
    id: 'lab-booking',
    name: '实验室设备预约系统',
    tagline: '软件工程 · 课程设计 · 预约/审批/归还/报修',
    data: {
      name: '实验室设备预约系统', project_type: 'course', course_profile: 'se',
      description: '面向学院实验室的设备预约与借还管理系统，覆盖设备浏览、预约申请、审批流转、归还登记与故障报修，强调软件工程全生命周期文档与可维护性。',
      target_users: '在校学生、实验室管理员、学院教师',
      scope: '设备浏览、预约申请、审批流转、归还登记、故障报修、后台管理',
      entities: '用户、设备、预约、报修',
      frontend_stack: 'vue3', backend_stack: 'spring', database: 'mysql', diagram_tool: 'both', deployment: 'server',
      team_size: 3, planned_weeks: 8, elapsed_weeks: 4, percent_complete: 45, budget: 3200, actual_cost: 1500,
      sensitivity_level: 'internal',
      compliance: '校内系统；仅使用模拟设备与模拟用户数据；操作留痕，敏感字段脱敏。',
      raw_notes: '',
      extra_requirements: '需要设备借还状态机与审批时限；提供可执行的数据库迁移脚本与回滚顺序；测试报告需覆盖边界与并发预约。',
    },
  },
];

export const FEEDBACK_TAGS_FALLBACK = [
  { value: 'too_long', label: '太长 / 抓不住重点' },
  { value: 'too_short', label: '太短 / 细节不足' },
  { value: 'missing_detail', label: '缺少关键细节' },
  { value: 'off_stack', label: '技术栈不适配' },
  { value: 'missing_rubric', label: '未对齐课程评分点' },
  { value: 'unclear_output', label: '输出格式不清晰' },
  { value: 'weak_constraints', label: '约束 / 验收标准偏弱' },
  { value: 'diagram_error', label: '图纸 / 语法有问题' },
  { value: 'generic', label: '内容太泛，不够贴合项目' },
  { value: 'other', label: '其他' },
];

export const FEEDBACK_OUTCOMES_FALLBACK = [
  { value: 'success', label: '有效，可直接使用', short: '有效' },
  { value: 'partial', label: '部分可用，需要修改', short: '部分可用' },
  { value: 'failed', label: '效果不佳，需要重做', short: '效果不佳' },
];

export const DETAIL_LEVELS_FALLBACK = OPTIONS_FALLBACK.detail_levels;

/** 项目档案表单分区。字段的顺序、留白与成组关系即档案页的阅读节奏。 */
export const PROFILE_SECTIONS = [
  {
    id: 'basic', no: '01', title: '项目基本盘', english: 'IDENTITY & SCOPE',
    desc: '先把「为谁、做什么、做到什么程度」讲清楚——这决定 13 条提示词里每一段的上下文。',
    fields: [
      { key: 'name', kind: 'text', required: true, span: 2, max: 60, placeholder: '如：拾光集市 · 校园二手交易平台', hint: '可拆成「主名 · 副名」，工作台标题会分两行排版。' },
      { key: 'project_type', kind: 'select', optionsKey: 'project_types', required: true, hint: '决定课程评分口径与交付物侧重。' },
      { key: 'course_profile', kind: 'select', optionsKey: 'course_profiles', required: true, hint: '双标准会同时覆盖软件工程生命周期与 PMBOK 十大知识领域。' },
      { key: 'description', kind: 'textarea', required: true, span: 2, rows: 4, max: 3000, placeholder: '项目缘起、要解决的真实问题、目标与成功标准……', hint: '写得越具体，A02 需求立项与 A04 图纸就越贴合你的项目。' },
      { key: 'target_users', kind: 'textarea', required: true, rows: 2, max: 300, placeholder: '如：在校学生（买家/卖家）、学院管理员、课程评阅教师', hint: '谁使用、谁验收，决定角色权限与干系人登记册。' },
      { key: 'scope', kind: 'textarea', required: true, rows: 2, max: 500, placeholder: '如：商品发布、搜索筛选、下单交易、站内消息、评价信用、后台管理', hint: '列出本期要做的核心模块；「不做什么」同样重要。' },
      { key: 'entities', kind: 'text', required: true, max: 300, placeholder: '如：用户、商品、订单、评价、消息', hint: '用顿号或逗号分隔；直接进入 A04 概念 ER 与 A05 表结构。' },
      { key: 'sensitivity_level', kind: 'select', optionsKey: 'sensitivity_levels', required: true, hint: '决定脱敏强度与日志红线。' },
      { key: 'compliance', kind: 'textarea', required: true, span: 2, rows: 2, max: 500, placeholder: '如：等保 2.0 二级（课程模拟）；遵守《个人信息保护法》最小必要原则；演示数据必须脱敏。', hint: '硬约束会被写进 A01 脱敏、A10 安全质量与 A11 文档对齐。' },
    ],
  },
  {
    id: 'stack', no: '02', title: '技术与交付', english: 'STACK & DELIVERY',
    desc: '技术栈不是装饰：它会同时出现在 A04 架构图、A05 DDL、A06/A07 代码骨架与验收口径里。',
    fields: [
      { key: 'frontend_stack', kind: 'select', optionsKey: 'frontend_stacks', required: true, hint: '前端框架与工程化路线。' },
      { key: 'backend_stack', kind: 'select', optionsKey: 'backend_stacks', required: true, hint: '服务端语言、框架与数据访问层。' },
      { key: 'database', kind: 'select', optionsKey: 'databases', required: true, hint: 'A05 会按目标数据库生成 DDL、索引与迁移脚本。' },
      { key: 'deployment', kind: 'select', optionsKey: 'deployments', required: true, hint: '部署方式影响运维、回滚与安全设计。' },
      { key: 'diagram_tool', kind: 'segmented', optionsKey: 'diagram_tools', span: 2, required: true, hint: 'Mermaid 用于页面内渲染预览；Draw.io 生成可继续编辑的源文件。' },
    ],
  },
  {
    id: 'plan', no: '03', title: '项目管理计划', english: 'PLAN & EARNED VALUE',
    desc: '这组数字驱动 A03 挣值基线与 A11 项目报告，也是本页挣值体检的唯一数据源。',
    fields: [
      { key: 'team_size', kind: 'number', required: true, min: 1, max: 50, step: 1, unit: '人', hint: '1–50 人；影响 RACI 与沟通计划。' },
      { key: 'planned_weeks', kind: 'number', required: true, min: 1, max: 104, step: 1, unit: '周', hint: '1–104 周；PV 以计划周数为分母。' },
      { key: 'elapsed_weeks', kind: 'number', required: true, min: 0, max: 104, step: 1, unit: '周', hint: '当前第几周，不能超过计划周数。' },
      { key: 'percent_complete', kind: 'percent', required: true, min: 0, max: 100, step: 1, unit: '%', hint: 'EV = BAC × 完成度；请按真实可验收进度填写。' },
      { key: 'budget', kind: 'number', required: true, min: 0, max: 100000000, step: 100, unit: '元', hint: 'BAC：项目总预算，挣值分析的基准。' },
      { key: 'actual_cost', kind: 'number', required: true, min: 0, max: 100000000, step: 100, unit: '元', hint: 'AC：截至当前周已发生的实际成本。' },
    ],
  },
  {
    id: 'extra', no: '04', title: '补充与红线', english: 'NOTES & CONSTRAINTS',
    desc: '会议纪要、零散要求都可以放进来；原始值只留在本机，进入提示词与图纸前会自动脱敏。',
    fields: [
      { key: 'raw_notes', kind: 'textarea', span: 2, rows: 3, max: 2000, placeholder: '可粘贴会议纪要、需求碎片、老师口头要求……手机号、邮箱、身份证、银行卡、学号等会自动脱敏。', hint: '自动脱敏：原始值仅保存在本机 SQLite，不会出现在提示词、图纸、API 响应与导出包中。' },
      { key: 'extra_requirements', kind: 'textarea', span: 2, rows: 3, max: 800, placeholder: '如：需支持课程答辩演示；前后端接口字段必须一致；所有关键操作可回滚。', hint: '额外硬要求会进入相关 Agent 的约束与验收清单。' },
    ],
  },
];

export const ALL_FIELDS = PROFILE_SECTIONS.flatMap((s) => s.fields);

export const CHANGE_NOTE_PRESETS = [
  '范围调整：新增或裁剪了核心模块',
  '进度/成本口径更新：按本周实际进展修正',
  '技术栈或部署方式调整',
  '合规或敏感级别变化',
  '补充了新的硬性要求',
];

export const VIEW_META = {
  overview: { key: 'overview', label: '工作台', en: 'OVERVIEW', title: '工作台', icon: 'compass', hash: '#/overview' },
  canvas: { key: 'canvas', label: '项目画布', en: 'CANVAS', title: '项目画布', icon: 'grid', hash: '#/canvas' },
  pipeline: { key: 'pipeline', label: '提示词流水线', en: 'PIPELINE', title: '提示词流水线', icon: 'spine', hash: '#/pipeline' },
  diagrams: { key: 'diagrams', label: '图纸工坊', en: 'BLUEPRINTS', title: '图纸工坊', icon: 'blueprint', hash: '#/diagrams' },
  evm: { key: 'evm', label: '挣值体检', en: 'EARNED VALUE', title: '挣值体检', icon: 'chart', hash: '#/evm' },
  changes: { key: 'changes', label: '变更感知', en: 'CHANGE MATRIX', title: '变更感知', icon: 'branch', hash: '#/changes' },
  feedback: { key: 'feedback', label: '反馈迭代', en: 'FEEDBACK LOOP', title: '反馈迭代', icon: 'bubble', hash: '#/feedback' },
  runs: { key: 'runs', label: '运行记录', en: 'RUN LEDGER', title: '运行记录', icon: 'history', hash: '#/runs' },
  profile: { key: 'profile', label: '项目档案', en: 'PROJECT DOSSIER', title: '项目档案', icon: 'file', hash: '#/profile' },
  assistant: { key: 'assistant', label: '工坊 Agent', en: 'ATELIER AGENT', title: '工坊 Agent', icon: 'spark', hash: '#/assistant', hidden: true },
  /* v3：账号、社区、钱包与后台 */
  login: { key: 'login', label: '登录', en: 'SIGN IN', title: '登录', icon: 'lock', hash: '#/login', hidden: true },
  community: { key: 'community', label: '社区', en: 'COMMUNITY', title: '社区', icon: 'globe', hash: '#/community', secondary: true },
  account: { key: 'account', label: '钱包与密钥', en: 'WALLET & KEYS', title: '钱包与密钥', icon: 'wallet', hash: '#/account', secondary: true },
  wallet: { key: 'wallet', label: '钱包与密钥', en: 'WALLET & KEYS', title: '钱包与密钥', icon: 'wallet', hash: '#/account', hidden: true, alias: 'account' },
  admin: { key: 'admin', label: '管理后台', en: 'ADMIN', title: '管理后台', icon: 'shield', hash: '#/admin', secondary: true },
};

/** 侧栏导航顺序（v2 九项：新增 项目画布 与 运行记录）。 */
export const NAV_ORDER = ['overview', 'canvas', 'pipeline', 'diagrams', 'evm', 'changes', 'feedback', 'runs', 'profile'];

/** v3 次级导航（工坊与账户）：管理后台仅 admin 可见。 */
export const SECONDARY_NAV = ['community', 'account', 'admin'];

/** 社区排序。 */
export const COMMUNITY_SORTS = [
  { key: 'stars', label: '最多 Star' },
  { key: 'recent', label: '最近发布' },
  { key: 'forks', label: '最多 Fork' },
];

/** 账号页标签（钱包与密钥）。 */
export const ACCOUNT_TABS = [
  { key: 'wallet', label: '钱包充值', icon: 'wallet' },
  { key: 'keys', label: 'API Key', icon: 'key' },
  { key: 'providers', label: '模型密钥', icon: 'sliders' },
  { key: 'ai', label: 'AI 设置', icon: 'spark' },
  { key: 'executions', label: '执行记录', icon: 'play' },
  { key: 'bridge', label: 'Bridge 任务', icon: 'share' },
];

/** 管理后台标签。 */
export const ADMIN_TABS = [
  { key: 'overview', label: '总览', icon: 'compass' },
  { key: 'users', label: '用户管理', icon: 'users' },
  { key: 'orders', label: '订单流水', icon: 'credit-card' },
  { key: 'showcases', label: '社区内容', icon: 'globe' },
];

/* ------------------------------- v2 兜底常量 ------------------------------- */

export const RUN_KINDS_FALLBACK = {
  generate_all: '全量生成',
  generate_agent: '单节点生成',
  regenerate: '变更重算',
  recalculate: '待办重算',
  feedback_apply: '建议应用',
};

export const RUN_TRIGGERS_FALLBACK = {
  ui: '界面操作',
  canvas: '项目画布',
  pipeline: '提示词流水线',
  changes: '变更感知',
  feedback: '反馈迭代',
  assistant: '工坊 Agent',
  seed: '演示种子',
  test: '自动化测试',
  api: '接口调用',
};

export const RUN_STATUSES_FALLBACK = {
  success: '成功',
  partial: '部分成功',
  failed: '失败',
};

export const ASSISTANT_FALLBACK = {
  engine: 'local-rule',
  model: null,
  mode_label: '本地规则引擎',
  notice: '工坊 Agent 只会改写脱敏后的档案字段；所有生成、重算与建议采纳都需要你确认后才会执行。',
  examples: [
    '项目现在进度怎么样？',
    '把预算改成 6500 并重算',
    '帮我生成 A04 图纸提示词',
    '有哪些反馈建议可以采纳？',
  ],
  tools: [
    { name: 'propose_patch', label: '修改档案字段', risk: 'medium' },
    { name: 'propose_generate_agent', label: '生成单节点提示词', risk: 'low' },
    { name: 'propose_apply_suggestions', label: '采纳反馈建议', risk: 'medium' },
    { name: 'propose_feedback', label: '记录一条反馈', risk: 'low' },
  ],
  risk_levels: { low: '低风险', medium: '中风险', high: '高风险' },
};

/** 五阶段在总览与图纸页的短名。 */
export const STAGE_EN_FALLBACK = ['INITIATE', 'DESIGN', 'BUILD', 'ASSURE', 'REFLECT'];

export const CHART = {
  pv: '#2f6b5a',
  ev: '#b78a3c',
  ac: '#c0532b',
  sv: '#5f665c',
  cv: '#5f665c',
};
