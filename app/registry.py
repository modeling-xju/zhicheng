"""智程提示词工坊 · 领域注册表

这里是整个系统的“单一事实源”：阶段、13 个 Agent、评分点、选项、字段影响面、
交接关系与默认生成偏好。后端编排、提示词编译、图纸引擎和前端展示都从这里取数，
避免多处硬编码导致口径漂移。
"""

from __future__ import annotations

APP = {
    "name": "智程提示词工坊",
    "english": "ZHICHENG PROMPT WORKSHOP",
    "tagline": "把项目流程，炼成提示词",
    "subtitle": "软件工程 + 项目管理双标准驱动的全流程提示词编排工作台",
    "version": "3.1.0",
    "port": 8787,
}

# ---------------------------------------------------------------------------
# 阶段与执行顺序
# ---------------------------------------------------------------------------

STAGES = [
    {
        "key": "initiation",
        "no": 1,
        "verb": "立",
        "label": "立项与规划",
        "english": "INITIATE",
        "subtitle": "把想法立成可验收的项目基线",
        "description": "先脱敏、再澄清需求，用 WBS 与挣值基线把范围、进度、成本、风险一次对齐。",
    },
    {
        "key": "design",
        "no": 2,
        "verb": "绘",
        "label": "规划设计",
        "english": "DESIGN",
        "subtitle": "先画图，再写代码",
        "description": "用例、模块、架构、顺序、ER 五张图纸先对齐，再把 ER 落成可迁移的物理表结构。",
    },
    {
        "key": "build",
        "no": 3,
        "verb": "造",
        "label": "开发实现",
        "english": "BUILD",
        "subtitle": "前后端、版本与日志同步落地",
        "description": "前端先出接口需求，后端定稿契约并回写差异；分支、版本与日志埋点同步设计。",
    },
    {
        "key": "assure",
        "no": 4,
        "verb": "守",
        "label": "测试运维",
        "english": "ASSURE",
        "subtitle": "把安全、质量与文档守成证据",
        "description": "威胁建模、测试矩阵、容灾回滚与文档追溯一起过门禁，把“能跑”守成“可交付”。",
    },
    {
        "key": "retro",
        "no": 5,
        "verb": "炼",
        "label": "复盘迭代",
        "english": "REFLECT",
        "subtitle": "让每一次变更和反馈都沉成经验",
        "description": "变更感知自动计算影响面与重生成顺序，效果反馈沉淀成个人模板与生成偏好。",
    },
]

AGENT_ORDER = [
    "privacy",
    "requirements",
    "evm",
    "diagrams",
    "database",
    "frontend",
    "backend",
    "version",
    "logging",
    "security",
    "docs",
    "change",
    "feedback",
]

# ---------------------------------------------------------------------------
# 评分点：软件工程 7 项 + 项目管理 10 项 + 变更专项 + 6 道工程门禁
# ---------------------------------------------------------------------------

SE_RUBRIC = [
    {"code": "SE-REQ", "title": "需求分析", "short": "需求", "align": "给出可验收的功能/非功能需求、用例与需求追溯 ID，并标注假设"},
    {"code": "SE-HLD", "title": "概要设计", "short": "概设", "align": "给出架构分层、模块边界、接口/数据流与关键选型理由"},
    {"code": "SE-DLD", "title": "详细设计", "short": "详设", "align": "落到表结构、ER/顺序图、事务边界、异常与回滚设计"},
    {"code": "SE-CODING", "title": "编码实现", "short": "编码", "align": "产出可运行、分层清晰、命名规范并符合声明技术栈的代码与配置"},
    {"code": "SE-TEST", "title": "测试验证", "short": "测试", "align": "提供测试用例、TDD 顺序、缺陷修复路径与可复核的测试证据"},
    {"code": "SE-MAINT", "title": "运行维护", "short": "运维", "align": "覆盖日志、版本、部署、回滚、监控与迭代维护"},
    {"code": "SE-DOC", "title": "文档规范", "short": "文档", "align": "对齐需求/设计/测试/运维/验收文档，并输出追溯矩阵与评分证据"},
]

PM_RUBRIC = [
    {"code": "PM-INTEGRATION", "title": "整合管理", "short": "整合", "align": "对齐项目章程/管理计划，明确变更控制与整体协同口径"},
    {"code": "PM-SCOPE", "title": "范围管理", "short": "范围", "align": "给出范围基线、WBS 与范围确认/验收边界"},
    {"code": "PM-SCHEDULE", "title": "进度管理", "short": "进度", "align": "给出里程碑、甘特图/关键路径与进度偏差（SV/SPI）"},
    {"code": "PM-COST", "title": "成本管理", "short": "成本", "align": "给出成本基线、挣值指标（EV/AC/CV/CPI）与完工预测"},
    {"code": "PM-QUALITY", "title": "质量管理", "short": "质量", "align": "给出质量计划、质量门禁、测试/验收标准与证据"},
    {"code": "PM-RESOURCE", "title": "资源管理", "short": "资源", "align": "给出团队角色、RACI 与资源投入计划"},
    {"code": "PM-COMMS", "title": "沟通管理", "short": "沟通", "align": "给出干系人沟通计划、会议节奏与文档同步机制"},
    {"code": "PM-RISK", "title": "风险管理", "short": "风险", "align": "给出风险登记册、概率/影响评估、应对与演练"},
    {"code": "PM-PROCUREMENT", "title": "采购管理", "short": "采购", "align": "列出外部工具/服务/云资源采购边界、成本与约束"},
    {"code": "PM-STAKEHOLDER", "title": "干系人管理", "short": "干系人", "align": "给出干系人登记册、参与策略与期望管理"},
    {"code": "PM-CHANGE", "title": "变更管理", "short": "变更", "align": "给出变更单、影响分析、基线更新与回滚口径"},
]

GATES = [
    {"code": "SEC", "title": "安全与隐私合规", "short": "安全", "align": "落实最小必要、脱敏、鉴权、审计与等保 2.0 要求，不输出真实敏感信息"},
    {"code": "TRACE", "title": "全链路追溯", "short": "追溯", "align": "使用稳定 ID，建立“上游 → 本阶段 → 下游”的可追溯交接"},
    {"code": "DIAGRAM", "title": "图纸可执行", "short": "图纸", "align": "Mermaid/DrawIO 语法可渲染，图例、实体与项目元数据一致"},
    {"code": "STACK", "title": "技术栈适配", "short": "栈", "align": "严格对齐项目声明的框架、数据库、部署方式，不静默替换"},
    {"code": "CHANGE", "title": "变更可重生成", "short": "变更", "align": "变更可定位、影响可计算、重生成有顺序、结果可回滚"},
    {"code": "FEEDBACK", "title": "反馈可迭代", "short": "反馈", "align": "反馈可归因、建议可应用、效果可验证且可回退"},
]

RUBRIC = {
    "se": SE_RUBRIC,
    "pm": PM_RUBRIC,
    "gates": GATES,
}

RUBRIC_INDEX = {item["code"]: item for item in SE_RUBRIC + PM_RUBRIC + GATES}

# ---------------------------------------------------------------------------
# 选项
# ---------------------------------------------------------------------------

PROJECT_TYPES = [
    {"value": "course", "label": "课程设计", "hint": "对齐课程评分点、答辩与文档模板"},
    {"value": "capstone", "label": "毕业设计 / 综合项目", "hint": "强调工作量、创新点与完整交付"},
    {"value": "web", "label": "Web 应用", "hint": "真实上线视角，重接口、安全与性能"},
    {"value": "mini", "label": "小程序 / 移动端", "hint": "重端侧交互、包体与接口约束"},
    {"value": "research", "label": "科研 / 算法原型", "hint": "重实验可复现、数据与评测"},
    {"value": "other", "label": "其他项目", "hint": "按通用软件工程流程处理"},
]

COURSE_PROFILES = [
    {
        "value": "dual",
        "label": "软件工程 + 项目管理（双标准）",
        "short": "双标准",
        "desc": "同时对齐软件工程生命周期与 PMBOK 十大知识领域，适合两门课合并交付或综合实战。",
    },
    {
        "value": "se",
        "label": "软件工程",
        "short": "软工",
        "desc": "对齐需求、概设、详设、编码、测试、维护与文档，项目管理内容作为工程管理输入。",
    },
    {
        "value": "pm",
        "label": "项目管理",
        "short": "项管",
        "desc": "对齐 PMBOK 十大知识领域与变更管理，软件工程产物作为项目交付物。",
    },
]

FRONTEND_STACKS = [
    {"value": "vue3", "label": "Vue 3", "detail": "Vue 3 + Vite + Pinia + Vue Router"},
    {"value": "react", "label": "React 18", "detail": "React 18 + Vite + Zustand/Redux + React Router"},
    {"value": "uni", "label": "uni-app（小程序 / H5）", "detail": "uni-app + Vue 3 + Pinia，一套代码多端发布"},
    {"value": "vanilla", "label": "原生 HTML / CSS / JS", "detail": "HTML5 + CSS3 + ES Modules，零框架"},
]

BACKEND_STACKS = [
    {"value": "stdlib", "label": "Python · 标准库", "detail": "Python 3.12 标准库（http.server + sqlite3），零第三方依赖、无 ORM、无 Web 框架"},
    {"value": "fastapi", "label": "Python · FastAPI", "detail": "Python 3.11+ + FastAPI + SQLAlchemy 2.0 + Pydantic v2"},
    {"value": "spring", "label": "Java · Spring Boot 3", "detail": "Java 17 + Spring Boot 3 + MyBatis-Plus / Spring Data JPA + Maven"},
    {"value": "express", "label": "Node.js · Express", "detail": "Node.js 20 + Express + Prisma + Zod"},
    {"value": "flask", "label": "Python · Flask", "detail": "Python 3.11+ + Flask + SQLAlchemy + Marshmallow"},
]

DATABASES = [
    {"value": "postgres", "label": "PostgreSQL 16", "detail": "PostgreSQL 16，支持 JSONB、事务与行级锁"},
    {"value": "mysql", "label": "MySQL 8.0", "detail": "MySQL 8.0，InnoDB、utf8mb4、事务与索引"},
    {"value": "sqlite", "label": "SQLite 3", "detail": "SQLite 3，本地文件库，适合轻量课程项目"},
]

DIAGRAM_TOOLS = [
    {"value": "both", "label": "Mermaid + Draw.io（推荐）", "detail": "Mermaid 负责可渲染预览，Draw.io 负责可继续编辑"},
    {"value": "mermaid", "label": "Mermaid", "detail": "代码化、可版本管理，直接导入 Markdown / 文档"},
    {"value": "drawio", "label": "Draw.io", "detail": "可视化拖拽编辑，导出 PNG / PDF"},
]

DEPLOYMENTS = [
    {"value": "local", "label": "本地单机进程", "detail": "本机直接运行（如 python run.py），监听 127.0.0.1，无 Nginx、容器或云服务"},
    {"value": "docker", "label": "Docker Compose 单机编排", "detail": "应用 + 数据库 + 反向代理容器化，一条命令启动"},
    {"value": "server", "label": "Linux 单机 + systemd", "detail": "传统单机部署，Nginx + 进程守护"},
    {"value": "cloud", "label": "云服务器 / 托管服务", "detail": "云主机、托管数据库与对象存储"},
    {"value": "serverless", "label": "Serverless / 托管平台", "detail": "函数计算、边缘部署或课程演示托管平台"},
]

SENSITIVITY_LEVELS = [
    {"value": "public", "label": "公开（无敏感信息）", "detail": "仅含公开信息，仍建议使用模拟数据"},
    {"value": "internal", "label": "内部（仅模拟数据）", "detail": "课程/内部项目，使用虚构或脱敏数据"},
    {"value": "sensitive", "label": "敏感（严格脱敏）", "detail": "涉及真实个人信息或业务数据，全链路强制脱敏"},
]

DETAIL_LEVELS = [
    {"value": "concise", "label": "精简", "budget": 3200, "desc": "保留骨架、硬约束与验收，适合上下文紧张或小模型"},
    {"value": "standard", "label": "标准", "budget": 5000, "desc": "推荐：结构完整、细节均衡，日常课程与项目通用"},
    {"value": "detailed", "label": "详尽", "budget": 6800, "desc": "追加示例与扩展检查，适合复杂项目或高质量交付"},
]

DETAIL_BUDGETS = {item["value"]: item["budget"] for item in DETAIL_LEVELS}
TOKEN_BUDGET_MIN = 1800
TOKEN_BUDGET_MAX = 7200

FEEDBACK_OUTCOMES = [
    {"value": "success", "label": "有效，可直接使用", "short": "有效"},
    {"value": "partial", "label": "部分可用，需要修改", "short": "部分可用"},
    {"value": "failed", "label": "效果不佳，需要重做", "short": "效果不佳"},
]

FEEDBACK_TAGS = [
    {"value": "too_long", "label": "太长 / 抓不住重点"},
    {"value": "too_short", "label": "太短 / 细节不足"},
    {"value": "missing_detail", "label": "缺少关键细节"},
    {"value": "off_stack", "label": "技术栈不适配"},
    {"value": "missing_rubric", "label": "未对齐课程评分点"},
    {"value": "unclear_output", "label": "输出格式不清晰"},
    {"value": "weak_constraints", "label": "约束 / 验收标准偏弱"},
    {"value": "diagram_error", "label": "图纸 / 语法有问题"},
    {"value": "generic", "label": "内容太泛，不够贴合项目"},
    {"value": "other", "label": "其他"},
]

SETTINGS_DEFAULTS = {
    "detail_level": "standard",
    "token_budget": 5000,
    "include_examples": True,
    "extra_checks": [],
}

# ---------------------------------------------------------------------------
# 字段、标签与影响面
# ---------------------------------------------------------------------------

PROJECT_META_FIELDS = [
    "name",
    "project_type",
    "course_profile",
    "description",
    "target_users",
    "scope",
    "entities",
    "frontend_stack",
    "backend_stack",
    "database",
    "diagram_tool",
    "deployment",
    "team_size",
    "planned_weeks",
    "elapsed_weeks",
    "percent_complete",
    "budget",
    "actual_cost",
    "compliance",
    "sensitivity_level",
    "raw_notes",
    "extra_requirements",
]

FIELD_LABELS = {
    "name": "项目名称",
    "project_type": "项目类型",
    "course_profile": "课程 / 标准档位",
    "description": "项目背景与目标",
    "target_users": "目标用户 / 干系人",
    "scope": "核心范围 / 模块",
    "entities": "核心业务实体",
    "frontend_stack": "前端技术栈",
    "backend_stack": "后端技术栈",
    "database": "数据库",
    "diagram_tool": "绘图工具",
    "deployment": "部署方式",
    "team_size": "团队人数",
    "planned_weeks": "计划周数",
    "elapsed_weeks": "当前周",
    "percent_complete": "当前完成度（%）",
    "budget": "预算 BAC（元）",
    "actual_cost": "实际成本 AC（元）",
    "compliance": "合规要求",
    "sensitivity_level": "敏感级别",
    "raw_notes": "补充信息（自动脱敏）",
    "extra_requirements": "额外要求",
    "settings": "生成偏好",
}

NUMERIC_FIELDS = [
    "team_size",
    "planned_weeks",
    "elapsed_weeks",
    "percent_complete",
    "budget",
    "actual_cost",
]

CORE_FIELDS = [
    "name",
    "project_type",
    "course_profile",
    "description",
    "target_users",
    "scope",
    "entities",
    "compliance",
    "sensitivity_level",
    "extra_requirements",
]

STACK_FIELDS = ["frontend_stack", "backend_stack", "database", "diagram_tool", "deployment"]
PLAN_FIELDS = [
    "team_size",
    "planned_weeks",
    "elapsed_weeks",
    "percent_complete",
    "budget",
    "actual_cost",
]

# 每个 Agent 实际读取的项目字段——变更影响面与上下文指纹都以此为准。
AGENT_FIELDS = {
    "privacy": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "compliance", "sensitivity_level", "raw_notes", "extra_requirements",
    ],
    "requirements": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "compliance", "sensitivity_level",
        "team_size", "raw_notes", "extra_requirements",
    ],
    "evm": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "team_size", "planned_weeks", "elapsed_weeks", "percent_complete", "budget", "actual_cost",
        "extra_requirements",
    ],
    "diagrams": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "diagram_tool", "deployment", "compliance",
        "sensitivity_level", "extra_requirements",
    ],
    "database": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "compliance", "sensitivity_level",
        "extra_requirements",
    ],
    "frontend": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "compliance", "sensitivity_level",
        "extra_requirements",
    ],
    "backend": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "compliance", "sensitivity_level",
        "extra_requirements",
    ],
    "version": [
        "name", "project_type", "course_profile", "description", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "team_size", "compliance",
        "extra_requirements",
    ],
    "logging": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "compliance", "sensitivity_level",
        "extra_requirements",
    ],
    "security": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "compliance", "sensitivity_level",
        "team_size", "extra_requirements",
    ],
    "docs": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "diagram_tool", "deployment", "team_size",
        "planned_weeks", "elapsed_weeks", "percent_complete", "budget", "actual_cost", "compliance",
        "sensitivity_level", "extra_requirements",
    ],
    "change": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "diagram_tool", "deployment", "team_size",
        "planned_weeks", "elapsed_weeks", "percent_complete", "budget", "actual_cost", "compliance",
        "sensitivity_level", "raw_notes", "extra_requirements",
    ],
    "feedback": [
        "name", "project_type", "course_profile", "description", "target_users", "scope", "entities",
        "frontend_stack", "backend_stack", "database", "deployment", "team_size", "planned_weeks",
        "elapsed_weeks", "percent_complete", "compliance", "extra_requirements",
    ],
}

# ---------------------------------------------------------------------------
# 交接关系（决定依赖图与上下游内容）
# ---------------------------------------------------------------------------

HANDOFFS = {
    ("privacy", "requirements"): "脱敏后的项目上下文、敏感字段清单与数据安全红线",
    ("privacy", "security"): "敏感字段清单、数据分级与隐私合规红线",
    ("requirements", "evm"): "范围基线、功能清单、干系人、验收标准与进度约束",
    ("requirements", "diagrams"): "角色/干系人、核心功能、业务实体与关键流程",
    ("requirements", "database"): "业务实体、数据需求、权限角色与数据合规要求",
    ("requirements", "frontend"): "页面信息架构、角色权限、关键交互与非功能约束",
    ("requirements", "backend"): "业务规则、数据实体、权限与接口范围",
    ("requirements", "version"): "范围基线、里程碑与配置项清单",
    ("requirements", "logging"): "审计要求、关键业务动作与合规边界",
    ("requirements", "security"): "资产清单、业务规则、合规要求与验收标准",
    ("requirements", "docs"): "需求基线与验收标准（文档对齐依据）",
    ("requirements", "change"): "需求基线（判断变更影响的依据）",
    ("evm", "diagrams"): "WBS/范围分解与里程碑（用于模块边界与图纸范围）",
    ("evm", "security"): "风险登记册、质量门禁与预算/进度约束",
    ("evm", "docs"): "项目管理计划、EVM 数据与风险/变更记录",
    ("evm", "change"): "进度/成本基线与变更影响口径",
    ("diagrams", "database"): "概念 ER、实体关系、架构与关键流程",
    ("diagrams", "frontend"): "页面/角色功能映射、模块边界与顺序图",
    ("diagrams", "backend"): "模块/架构划分、实体关系与调用时序",
    ("diagrams", "security"): "架构边界、信任边界与数据流（威胁建模输入）",
    ("diagrams", "docs"): "全套图纸（用例/模块/架构/顺序/ER）与图例说明",
    ("diagrams", "change"): "图纸基线（受影响模块/实体/流程）",
    ("database", "frontend"): "ER 实体/字段/枚举、状态机与数据约束（用于类型与表单校验）",
    ("database", "backend"): "表结构、字段类型、索引、事务边界与迁移回滚脚本",
    ("database", "version"): "数据库版本号、迁移脚本与回滚顺序",
    ("database", "logging"): "慢查询日志、数据变更审计字段与脱敏规则",
    ("database", "security"): "数据分级、敏感字段、权限与备份恢复方案",
    ("database", "docs"): "数据字典、ER 图、迁移与备份说明",
    ("database", "change"): "表结构/迁移基线（变更时同步）",
    ("frontend", "backend"): "页面/API 需求清单、字段与状态契约、交互时序（后端定稿并回写差异）",
    ("frontend", "version"): "前端工程配置、构建产物与功能清单（分支/提交拆分）",
    ("frontend", "logging"): "前端埋点事件、错误边界与用户行为日志",
    ("frontend", "security"): "前端输入校验、权限展示、XSS/CSRF 防护与敏感数据展示",
    ("frontend", "docs"): "页面清单、前端运行说明与测试证据",
    ("frontend", "change"): "前端页面/契约基线（接口或字段变更时同步）",
    ("backend", "version"): "后端模块、依赖与接口版本（提交/发布/回滚单元）",
    ("backend", "logging"): "异常拦截、traceId 透传、业务事件与日志埋点要求",
    ("backend", "security"): "鉴权/授权、输入校验、事务、异常处理与接口清单（渗透/审计输入）",
    ("backend", "docs"): "接口文档、后端运行说明与测试证据",
    ("backend", "change"): "接口/服务契约基线（前后端同步刷新依据）",
    ("version", "logging"): "版本号、发布批次、回滚点与分支信息（日志定位维度）",
    ("version", "security"): "发布回滚预案、依赖版本与制品清单（供应链审计）",
    ("version", "docs"): "版本记录、CHANGELOG、回滚与发布说明",
    ("version", "change"): "版本基线与发布批次（变更后版本与回滚更新）",
    ("logging", "security"): "审计日志、异常告警与慢查询线索（安全事件与性能风险输入）",
    ("logging", "docs"): "日志规范、埋点清单、告警与排障手册",
    ("logging", "change"): "日志/埋点基线（接口或字段变更后同步）",
    ("security", "docs"): "质量与安全门禁、测试报告、容灾/回滚演练结论",
    ("security", "change"): "安全/质量门禁与风险项（变更回归范围）",
    ("docs", "change"): "文档基线、追溯矩阵与当前文档清单",
    ("docs", "feedback"): "文档基线、追溯矩阵与验收/复盘素材",
    ("change", "feedback"): "变更记录、影响矩阵与重生成结果（复盘输入）",
}

# ---------------------------------------------------------------------------
# 13 个 Agent
# ---------------------------------------------------------------------------

_AGENT_DEFS = [
    {
        "key": "privacy",
        "id": "A01",
        "stage": "initiation",
        "name": "脱敏预检 Agent",
        "glyph": "脱",
        "en": "Privacy Preflight",
        "role": "数据合规官与安全前置审查员",
        "tagline": "先给敏感信息上锁，再让提示词出门",
        "mission": "在全流程最前端识别敏感信息、生成脱敏基线与安全红线，作为所有提示词和图纸的统一前置闸门。",
        "prompt_focus": "让 AI 以数据合规官视角完成敏感信息盘点、脱敏对照、最小必要裁剪、等保/个保法红线与可安全写入提示词的数据清单。",
        "standards": ["《个人信息保护法》", "等保 2.0 二级（课程模拟）", "OWASP 隐私风险", "最小必要原则"],
        "rubric": ["SE-MAINT", "PM-RISK"],
        "gates": ["SEC", "TRACE"],
        "produces": [
            {"id": "SEC-BASE", "label": "敏感信息盘点与分级", "desc": "按字段列出敏感类型、用途、最小必要裁剪建议"},
            {"id": "MASK-MAP", "label": "脱敏对照与展示规则", "desc": "哪些值可入提示词、如何掩码、哪些禁止外带"},
            {"id": "SAFE-RULES", "label": "安全红线与合规检查", "desc": "等保/个保法硬约束、失败回退与上报口径"},
        ],
    },
    {
        "key": "requirements",
        "id": "A02",
        "stage": "initiation",
        "name": "需求立项 Agent",
        "glyph": "需",
        "en": "Requirements & Charter",
        "role": "需求分析师 / 产品负责人（兼课程项目立项人）",
        "tagline": "把模糊想法，立成可验收的需求基线",
        "mission": "把一段项目想法拆成角色、功能/非功能需求、用例、干系人、风险与验收标准，形成后续所有环节可追溯的 REQ 基线。",
        "prompt_focus": "让 AI 产出可验收的需求规格、角色/用例清单、干系人登记册、初期风险与 REQ/UC/STK/ACC 追溯 ID，明确假设与不做什么。",
        "standards": ["SWEBOK 需求工程", "PMBOK 范围管理", "PMBOK 干系人管理", "用户故事与验收标准"],
        "rubric": ["SE-REQ", "PM-SCOPE", "PM-STAKEHOLDER", "PM-COMMS"],
        "gates": ["TRACE"],
        "produces": [
            {"id": "REQ", "label": "需求规格清单", "desc": "功能/非功能需求，含优先级、验收标准与假设"},
            {"id": "UC", "label": "角色与用例清单", "desc": "角色、用例、主成功场景与异常场景"},
            {"id": "STK", "label": "干系人登记册", "desc": "关注点、影响力、参与策略与沟通节奏"},
            {"id": "RISK", "label": "初期风险与假设", "desc": "范围/需求风险、待确认问题与假设清单"},
            {"id": "ACC", "label": "验收标准与范围边界", "desc": "做什么、不做什么、验收口径"},
        ],
    },
    {
        "key": "evm",
        "id": "A03",
        "stage": "initiation",
        "name": "挣值分析 Agent",
        "glyph": "挣",
        "en": "WBS & Earned Value",
        "role": "项目经理（PMP / PMBOK 实践者）",
        "tagline": "用 WBS 和挣值，把计划变成可体检的基线",
        "mission": "基于需求范围产出 WBS、里程碑/甘特图、EVM 基线、风险登记册、RACI、沟通与采购计划，并用挣值判断项目健康度。",
        "prompt_focus": "让 AI 在给定预算/周期/完成度/实际成本上计算 EVM（禁止改数），输出 WBS、排期、风险、RACI、沟通与采购计划，并给出偏差纠正动作。",
        "standards": ["PMBOK 十大知识领域", "挣值管理（EVM）", "关键路径法", "风险登记册"],
        "rubric": [
            "PM-INTEGRATION", "PM-SCOPE", "PM-SCHEDULE", "PM-COST", "PM-QUALITY",
            "PM-RESOURCE", "PM-COMMS", "PM-RISK", "PM-PROCUREMENT", "PM-STAKEHOLDER",
        ],
        "gates": ["TRACE"],
        "produces": [
            {"id": "WBS", "label": "WBS 与工作包", "desc": "范围分解、工作包、负责人、依赖与验收物"},
            {"id": "SCHED", "label": "里程碑与甘特图", "desc": "阶段里程碑、关键路径与缓冲"},
            {"id": "EVM-BASE", "label": "EVM 基线与偏差", "desc": "PV/EV/AC/SV/CV/SPI/CPI/EAC 与解读"},
            {"id": "RISK-REG", "label": "风险登记册", "desc": "概率/影响/等级、应对与触发条件"},
            {"id": "RACI", "label": "RACI 与资源计划", "desc": "角色职责、投入与协作边界"},
            {"id": "COMM-PLAN", "label": "沟通与干系人计划", "desc": "会议节奏、文档同步、升级路径"},
            {"id": "PROC-PLAN", "label": "采购/外部资源计划", "desc": "工具、云资源、外部服务与成本边界"},
            {"id": "CHG-CTRL", "label": "变更控制与基线", "desc": "变更流程、基线项与回滚口径"},
        ],
    },
    {
        "key": "diagrams",
        "id": "A04",
        "stage": "design",
        "name": "图纸生成 Agent",
        "glyph": "图",
        "en": "Diagram Studio",
        "role": "系统分析师与可视化架构师",
        "tagline": "五张图纸先行，让 AI 和你看到同一张蓝图",
        "mission": "把需求与 WBS 转成用例图、功能模块图、架构图、顺序图、概念 ER 图，并给出可导入 Mermaid / Draw.io 的可执行源码与图例。",
        "prompt_focus": "让 AI 在平台预生成的五张图纸草稿上校正：角色/用例对应、模块划分、分层架构、关键流程时序、实体关系，并输出 Mermaid 与 Draw.io 可导入源码及校验说明。",
        "standards": ["UML 2.5 用例/顺序图", "C4 架构视图", "Chen / Crow's Foot ER", "Mermaid / Draw.io 语法"],
        "rubric": ["SE-REQ", "SE-HLD", "SE-DLD"],
        "gates": ["DIAGRAM", "TRACE", "STACK"],
        "produces": [
            {"id": "UC-D", "label": "用例图", "desc": "角色、用例、系统边界与包含/扩展关系"},
            {"id": "MOD-D", "label": "功能模块图", "desc": "系统 → 模块 → 功能的层级划分"},
            {"id": "ARC-D", "label": "架构图", "desc": "表现层/接入层/应用层/数据与基础设施分层"},
            {"id": "SEQ-D", "label": "顺序图", "desc": "核心业务主线的组件交互、事务与异常分支"},
            {"id": "ER-D", "label": "概念 ER 图", "desc": "实体、属性、主外键与基数关系"},
            {"id": "DRAW-SRC", "label": "可导入源码", "desc": "Mermaid 与 Draw.io 源码、文件命名与导入说明"},
            {"id": "LEGEND", "label": "图例与一致性说明", "desc": "图例、ID 对照、与需求/数据的追溯"},
        ],
    },
    {
        "key": "database",
        "id": "A05",
        "stage": "design",
        "name": "数据库设计 Agent",
        "glyph": "库",
        "en": "Database Design",
        "role": "数据库架构师 / DBA",
        "tagline": "把 ER 图，落成能迁移、能回滚的表结构",
        "mission": "承接概念 ER 与架构，产出物理 ER、表结构 DDL、索引、范式检查、事务边界、迁移与回滚脚本及慢查询优化提示词。",
        "prompt_focus": "让 AI 输出适配所选数据库的完整表结构、约束、索引与范式说明、事务/隔离级别、迁移与回滚脚本、慢查询与数据一致性测试建议。",
        "standards": ["数据库三范式 / 反范式权衡", "ACID 与事务隔离", "SQL 索引与执行计划", "数据迁移与回滚"],
        "rubric": ["SE-DLD", "SE-CODING", "SE-TEST", "SE-MAINT"],
        "gates": ["TRACE", "STACK"],
        "produces": [
            {"id": "ER-P", "label": "物理 ER 与数据字典", "desc": "实体、表、字段、类型、约束、枚举与状态"},
            {"id": "DDL", "label": "建表 DDL 与约束", "desc": "适配目标数据库的建表、外键/唯一/检查约束"},
            {"id": "IDX", "label": "索引与查询优化", "desc": "索引清单、最左前缀、慢查询与执行计划"},
            {"id": "NORM", "label": "范式检查与权衡", "desc": "1NF–3NF/BCNF 检查、反范式理由"},
            {"id": "TX", "label": "事务边界与锁", "desc": "事务划分、隔离级别、死锁与幂等"},
            {"id": "MIG", "label": "迁移与回滚脚本", "desc": "版本化迁移、回滚顺序、备份校验"},
            {"id": "TEST-DB", "label": "数据一致性测试", "desc": "边界/并发/迁移/回滚/慢查询用例"},
        ],
    },
    {
        "key": "frontend",
        "id": "A06",
        "stage": "build",
        "name": "前端开发 Agent",
        "glyph": "前",
        "en": "Frontend Engineering",
        "role": "前端技术负责人",
        "tagline": "从页面地图到接口需求，先把前端契约讲清",
        "mission": "对齐需求、图纸与 ER 约束，产出页面/路由/组件/状态设计、前端 API 需求清单、TDD 前端测试、埋点与可运行代码骨架。",
        "prompt_focus": "让 AI 按声明的前端栈输出页面地图、路由与权限、组件树、状态管理、前端 API 需求清单（交给后端定稿）、表单/校验、TDD 用例、日志埋点与可运行代码骨架。",
        "standards": ["组件化与分层", "Web 可访问性 WCAG 2.1 AA", "TDD", "前端可观测性"],
        "rubric": ["SE-HLD", "SE-CODING", "SE-TEST"],
        "gates": ["STACK", "TRACE", "SEC"],
        "produces": [
            {"id": "PAGE", "label": "页面地图与信息架构", "desc": "页面清单、入口、角色可见性、主流程"},
            {"id": "ROUTE", "label": "路由与权限守卫", "desc": "路由表、登录态、角色权限与兜底页"},
            {"id": "COMP", "label": "组件树与状态设计", "desc": "组件拆分、props/events、状态与缓存"},
            {"id": "API-REQ", "label": "前端 API 需求清单", "desc": "接口、字段、错误码、分页与幂等要求"},
            {"id": "TDD-FE", "label": "前端 TDD 与测试", "desc": "先测后写的用例、Mock、边界与可访问性"},
            {"id": "LOG-FE", "label": "前端埋点与错误边界", "desc": "事件、性能、错误上报与脱敏"},
        ],
    },
    {
        "key": "backend",
        "id": "A07",
        "stage": "build",
        "name": "后端开发 Agent",
        "glyph": "后",
        "en": "Backend Engineering",
        "role": "后端架构师 / 服务端技术负责人",
        "tagline": "定稿接口契约，把事务、异常与权限写进代码骨架",
        "mission": "承接前端 API 需求与数据库设计，产出接口契约、分层与模块、事务边界、鉴权、统一异常、TDD 测试、日志埋点与可运行代码骨架，并回写前后端差异。",
        "prompt_focus": "让 AI 按声明的后端栈输出接口契约（对齐/定稿前端需求）、分层与目录、数据访问、事务与幂等、鉴权与输入校验、统一错误、TDD、日志与可运行骨架，并列出与前端需求的差异清单。",
        "standards": ["RESTful / OpenAPI", "分层架构与依赖倒置", "TDD", "OWASP ASVS"],
        "rubric": ["SE-HLD", "SE-DLD", "SE-CODING", "SE-TEST"],
        "gates": ["STACK", "TRACE", "SEC"],
        "produces": [
            {"id": "API", "label": "接口契约", "desc": "方法/路径/入参/出参/错误码/鉴权/幂等"},
            {"id": "LAYER", "label": "分层与模块目录", "desc": "路由/服务/仓储/领域模型/配置划分"},
            {"id": "TX", "label": "事务与一致性", "desc": "事务边界、隔离级别、幂等与并发控制"},
            {"id": "AUTH", "label": "鉴权与异常", "desc": "认证、RBAC、输入校验、统一错误结构"},
            {"id": "TDD-BE", "label": "后端 TDD 与测试", "desc": "单测/集成/契约测试与测试数据"},
            {"id": "LOG-BE", "label": "日志与 traceId", "desc": "结构化日志、埋点、脱敏与告警字段"},
            {"id": "DIFF-API", "label": "前后端差异清单", "desc": "对前端 API 需求的采纳/修改/新增与理由"},
        ],
    },
    {
        "key": "version",
        "id": "A08",
        "stage": "build",
        "name": "版本管理 Agent",
        "glyph": "版",
        "en": "Version & Release",
        "role": "配置管理员（CM）与发布经理",
        "tagline": "分支、提交、发布、回滚，一套规则管到底",
        "mission": "对齐软件工程配置管理与项目管理变更要求，产出分支策略、Commit/评审规范、版本号与 CHANGELOG、回滚预案、数据库迁移与日志埋点同步清单。",
        "prompt_focus": "让 AI 输出适合小团队的分支模型、分支命名/合并/保护规则、Conventional Commits、Code Review 清单、SemVer 与发布流程、CHANGELOG、回滚与热修复预案、数据迁移/日志同步清单。",
        "standards": ["Git Flow / Trunk-Based 取舍", "Semantic Versioning 2.0", "Conventional Commits", "配置管理与变更控制"],
        "rubric": ["SE-MAINT", "PM-CHANGE", "PM-INTEGRATION"],
        "gates": ["CHANGE", "TRACE"],
        "produces": [
            {"id": "BRANCH", "label": "分支策略与保护规则", "desc": "主/开发/功能/发布/热修分支、命名、合并与保护"},
            {"id": "COMMIT", "label": "Commit 与评审规范", "desc": "提交类型、原子提交、PR 模板与 Review 清单"},
            {"id": "REL", "label": "版本号与发布流程", "desc": "SemVer 标定、发布检查单、环境与制品"},
            {"id": "CHANGELOG", "label": "变更日志模板", "desc": "Added/Changed/Fixed/Security 与追溯 ID"},
            {"id": "ROLLBACK", "label": "回滚与热修复预案", "desc": "触发条件、步骤、数据/日志回退与验证"},
            {"id": "SYNC", "label": "数据库/日志同步清单", "desc": "版本变更对应迁移、回滚与埋点同步"},
        ],
    },
    {
        "key": "logging",
        "id": "A09",
        "stage": "build",
        "name": "日志规范 Agent",
        "glyph": "日",
        "en": "Logging & Observability",
        "role": "可观测性工程师 / SRE",
        "tagline": "从埋点到排障，让日志能回答“发生了什么”",
        "mission": "对齐前后端、数据库与版本，产出日志分级、字段标准、traceId 链路、埋点位置、脱敏规则、慢查询/审计日志、告警与排障路径。",
        "prompt_focus": "让 AI 按项目技术栈给出日志分级与字段规范、traceId 透传、前后端埋点清单、敏感字段脱敏、数据库慢查询/审计日志、告警阈值与排障 Runbook、日志质量测试。",
        "standards": ["OpenTelemetry 语义约定", "结构化日志", "USE / RED 指标方法", "等保审计日志要求"],
        "rubric": ["SE-MAINT", "SE-TEST", "PM-RISK"],
        "gates": ["SEC", "TRACE"],
        "produces": [
            {"id": "LOG-SPEC", "label": "日志分级与字段标准", "desc": "级别、JSON 字段、命名、traceId/requestId"},
            {"id": "EVENT", "label": "埋点清单", "desc": "前端行为、后端业务事件、错误与性能埋点"},
            {"id": "MASK-LOG", "label": "日志脱敏规则", "desc": "禁止入日志字段、掩码与采样"},
            {"id": "DB-LOG", "label": "慢查询与审计日志", "desc": "慢 SQL 阈值、审计字段、数据变更留痕"},
            {"id": "ALERT", "label": "告警规则与阈值", "desc": "错误率、延迟、慢查询、异常突增与通知"},
            {"id": "RUNBOOK", "label": "排障 Runbook", "desc": "从告警到定位的排查路径与回滚联动"},
        ],
    },
    {
        "key": "security",
        "id": "A10",
        "stage": "assure",
        "name": "安全质量 Agent",
        "glyph": "安",
        "en": "Security · Quality · Resilience",
        "role": "安全工程师 + 测试负责人 + SRE",
        "tagline": "把上线风险，关进可验证的笼子",
        "mission": "整合威胁建模、OWASP/等保控制、质量门禁与测试矩阵、容灾备份、回滚演练与风险联动，确保安全、可靠、可回滚。",
        "prompt_focus": "让 AI 产出威胁模型与信任边界、OWASP Top 10 / 等保控制清单、TDD 质量门禁与测试矩阵（含数据库一致性/边界/并发）、容灾备份与 RPO/RTO、回滚/演练脚本、风险联动与上线检查单。",
        "standards": ["OWASP Top 10 / ASVS", "等保 2.0", "ISO/IEC 25010", "灾难恢复与演练"],
        "rubric": ["SE-TEST", "SE-MAINT", "PM-QUALITY", "PM-RISK"],
        "gates": ["SEC", "TRACE"],
        "produces": [
            {"id": "THREAT", "label": "威胁模型与信任边界", "desc": "资产、威胁、入口、STRIDE 与缓解"},
            {"id": "SEC-CTRL", "label": "安全与合规控制清单", "desc": "OWASP/等保/权限/加密/审计/依赖扫描"},
            {"id": "TEST-PLAN", "label": "质量门禁与测试矩阵", "desc": "单测/集成/契约/E2E/安全/性能/数据一致性"},
            {"id": "DR", "label": "容灾备份与 RPO/RTO", "desc": "备份策略、恢复步骤、降级与演练"},
            {"id": "ROLLBACK", "label": "回滚预案与演练", "desc": "触发条件、代码/数据/配置回滚与验证"},
            {"id": "GATE", "label": "上线检查单与风险联动", "desc": "Go/No-Go 门禁、日志告警与风险闭环"},
        ],
    },
    {
        "key": "docs",
        "id": "A11",
        "stage": "assure",
        "name": "文档对齐 Agent",
        "glyph": "档",
        "en": "Documentation Alignment",
        "role": "技术文档工程师 / 课程交付负责人",
        "tagline": "把散落的产物，对齐成一套可交作业的文档",
        "mission": "把需求、设计、测试、运维、验收材料对齐成课程/项目文档包，输出文档清单、章节映射、追溯矩阵、证据清单与老师评分点对照。",
        "prompt_focus": "让 AI 基于全链路产物规划需求说明书、设计文档、测试报告、运维手册、用户/验收文档的目录与内容映射，生成追溯矩阵、评分证据清单、文档一致性检查与答辩讲稿要点。",
        "standards": ["GB/T 8567 计算机软件文档", "软件工程课程文档规范", "PMBOK 沟通管理", "追溯矩阵"],
        "rubric": ["SE-DOC", "PM-COMMS", "PM-QUALITY", "PM-STAKEHOLDER"],
        "gates": ["TRACE"],
        "produces": [
            {"id": "DOC-MAP", "label": "文档清单与章节映射", "desc": "每份文档的目录、来源产物、负责人"},
            {"id": "TRACE-MX", "label": "全链路追溯矩阵", "desc": "需求 → 设计 → 代码 → 测试 → 部署 → 验收"},
            {"id": "EVIDENCE", "label": "评分证据清单", "desc": "每项评分点对应的图表/截图/记录/说明"},
            {"id": "CONSIST", "label": "文档一致性检查", "desc": "术语、ID、字段、数字、版本的一致性"},
            {"id": "DEFENSE", "label": "验收与答辩要点", "desc": "演示脚本、常见提问与材料索引"},
        ],
    },
    {
        "key": "change",
        "id": "A12",
        "stage": "retro",
        "name": "变更感知 Agent",
        "glyph": "变",
        "en": "Change Awareness",
        "role": "变更控制委员会（CCB）分析员 / 影响分析师",
        "tagline": "改一处，只重算该重算的那几处",
        "mission": "读取项目元数据变更 diff 与依赖图，输出变更单、影响矩阵、重生成顺序、同步清单（图纸/表结构/接口/日志/版本/文档）、回归与回滚方案，并审计本次重生成。",
        "prompt_focus": "让 AI 把项目元数据前后差异转成变更单：字段级 diff、影响 Agent 与理由、串行重生成顺序、数据/日志/版本/文档同步项、回归用例、回滚点与审计结论；无变更时输出监控与重生成预案。",
        "standards": ["PMBOK 整合/变更管理", "配置管理基线", "影响分析", "回归与回滚控制"],
        "rubric": ["PM-CHANGE", "PM-INTEGRATION", "SE-MAINT"],
        "gates": ["CHANGE", "TRACE"],
        "produces": [
            {"id": "CHG-NOTE", "label": "变更单摘要", "desc": "变更原因、字段 diff、影响等级与审批结论"},
            {"id": "IMPACT", "label": "影响矩阵", "desc": "直接/间接受影响 Agent、影响的产物与依据"},
            {"id": "ORDER", "label": "重生成顺序", "desc": "按依赖拓扑的重生成顺序与门禁"},
            {"id": "SYNC", "label": "同步清单", "desc": "图纸、表结构/迁移、接口、日志、版本、文档同步"},
            {"id": "REGRESS", "label": "回归与回滚", "desc": "回归用例、回滚点、验证与通知"},
            {"id": "AUDIT", "label": "变更审计与闭环", "desc": "版本记录、结果核验、未决事项"},
        ],
    },
    {
        "key": "feedback",
        "id": "A13",
        "stage": "retro",
        "name": "反馈迭代 Agent",
        "glyph": "馈",
        "en": "Feedback Synthesis",
        "role": "复盘教练 / 提示词工程师",
        "tagline": "让每一次使用结果，都变成下一次更顺手",
        "mission": "汇总提示词评分、使用结果与问题标签，诊断共性缺陷，输出模板修订建议、个人偏好更新与迭代计划；应用后触发全链路重生成。",
        "prompt_focus": "让 AI 基于反馈统计、评论与 Agent 维度表现生成复盘报告、根因诊断、模板修订项（具体到 Agent 与段落）、生成偏好调整、迭代优先级与效果验证指标。",
        "standards": ["PDCA / 敏捷复盘", "PMBOK 质量管理", "提示词工程", "A/B 与指标验证"],
        "rubric": ["PM-QUALITY", "PM-INTEGRATION", "PM-COMMS"],
        "gates": ["FEEDBACK", "TRACE"],
        "produces": [
            {"id": "REVIEW", "label": "复盘报告", "desc": "总体结论、亮点、问题与根因"},
            {"id": "TEMPLATE", "label": "模板修订建议", "desc": "针对具体 Agent 与段落的增删改与理由"},
            {"id": "PREF", "label": "个人偏好更新", "desc": "详细度、预算、示例、额外检查项"},
            {"id": "ITER-PLAN", "label": "迭代计划", "desc": "优先级、负责人、验证方式与回退"},
            {"id": "METRIC", "label": "效果指标", "desc": "评分、一次通过率、返工率、平均 token 的验证"},
        ],
    },
]

AGENTS = {agent["key"]: agent for agent in _AGENT_DEFS}

for _agent in AGENTS.values():
    _deps = [src for (src, dst) in HANDOFFS if dst == _agent["key"]]
    _agent["deps"] = [key for key in AGENT_ORDER if key in _deps]
    _feeds = [dst for (src, dst) in HANDOFFS if src == _agent["key"]]
    _agent["feeds"] = [key for key in AGENT_ORDER if key in _feeds]
    _agent["fields"] = AGENT_FIELDS[_agent["key"]]
    _agent["inputs"] = [
        {"from": dep, "agent_id": AGENTS[dep]["id"], "agent_name": AGENTS[dep]["name"], "what": HANDOFFS[(dep, _agent["key"])]}
        for dep in _agent["deps"]
    ]
    _agent["outputs"] = [
        {"to": dst, "agent_id": AGENTS[dst]["id"], "agent_name": AGENTS[dst]["name"], "what": HANDOFFS[(_agent["key"], dst)]}
        for dst in _agent["feeds"]
    ]

STAGES_BY_KEY = {stage["key"]: stage for stage in STAGES}
for _stage in STAGES:
    _stage["agents"] = [key for key in AGENT_ORDER if AGENTS[key]["stage"] == _stage["key"]]


def agent_stage(key: str) -> dict:
    return STAGES_BY_KEY[AGENTS[key]["stage"]]


def deps_of(key: str) -> list[str]:
    return list(AGENTS[key]["deps"])


def feeds_of(key: str) -> list[str]:
    return list(AGENTS[key]["feeds"])


def descendants(start_keys: list[str]) -> list[str]:
    """返回包含 start_keys 及其全部下游的列表，按执行顺序排列。"""
    wanted = set(start_keys)
    changed = True
    while changed:
        changed = False
        for key in AGENT_ORDER:
            if key in wanted:
                continue
            if any(dep in wanted for dep in AGENTS[key]["deps"]):
                wanted.add(key)
                changed = True
    return [key for key in AGENT_ORDER if key in wanted]


def ancestors(keys: list[str]) -> list[str]:
    wanted = set(keys)
    changed = True
    while changed:
        changed = False
        for key in AGENT_ORDER:
            if key in wanted:
                continue
            if any(dep in wanted for dep in AGENTS[key]["feeds"]):
                wanted.add(key)
                changed = True
    return [key for key in AGENT_ORDER if key in wanted]


# ---------------------------------------------------------------------------
# 项目模板
# ---------------------------------------------------------------------------

PROJECT_TEMPLATES = [
    {
        "id": "campus-market",
        "name": "校园二手交易平台",
        "tagline": "双标准 · 课程设计 · 前后端 + 数据库 + 版本 + 日志全链路",
        "data": {
            "name": "拾光集市 · 校园二手交易平台",
            "project_type": "course",
            "course_profile": "dual",
            "description": "面向在校学生的校园闲置物品交易平台，支持商品发布、搜索筛选、下单交易、站内消息与评价信用；课程设计需要完整软件工程文档，并用项目管理十大知识领域与挣值分析展示过程管理。",
            "target_users": "在校学生（买家/卖家）、学院管理员、课程评阅教师",
            "scope": "商品发布、搜索筛选、下单交易、站内消息、评价信用、后台管理",
            "entities": "用户、商品、订单、评价、消息",
            "frontend_stack": "vue3",
            "backend_stack": "fastapi",
            "database": "postgres",
            "diagram_tool": "both",
            "deployment": "docker",
            "team_size": 4,
            "planned_weeks": 12,
            "elapsed_weeks": 8,
            "percent_complete": 55,
            "budget": 6400,
            "actual_cost": 4100,
            "compliance": "等保 2.0 二级（课程模拟）；遵守《个人信息保护法》最小必要原则；演示数据必须脱敏。",
            "sensitivity_level": "internal",
            "raw_notes": "",
            "extra_requirements": "需支持课程答辩演示；提供 Mermaid 图纸与测试报告模板；前后端接口字段必须一致；所有关键操作可回滚。",
        },
    },
    {
        "id": "lab-booking",
        "name": "实验室设备预约系统",
        "tagline": "软件工程 · 课程设计 · 预约/审批/归还/报修",
        "data": {
            "name": "实验室设备预约系统",
            "project_type": "course",
            "course_profile": "se",
            "description": "面向学院实验室的设备预约与借还管理系统，覆盖设备浏览、预约申请、审批流转、归还登记与故障报修，强调软件工程全生命周期文档与可维护性。",
            "target_users": "在校学生、实验室管理员、学院教师",
            "scope": "设备浏览、预约申请、审批流转、归还登记、故障报修、后台管理",
            "entities": "用户、设备、预约、报修",
            "frontend_stack": "vue3",
            "backend_stack": "spring",
            "database": "mysql",
            "diagram_tool": "both",
            "deployment": "server",
            "team_size": 3,
            "planned_weeks": 8,
            "elapsed_weeks": 4,
            "percent_complete": 45,
            "budget": 3200,
            "actual_cost": 1500,
            "compliance": "校内系统；仅使用模拟设备与模拟用户数据；操作留痕，敏感字段脱敏。",
            "sensitivity_level": "internal",
            "raw_notes": "",
            "extra_requirements": "需要设备借还状态机与审批时限；提供可执行的数据库迁移脚本与回滚顺序；测试报告需覆盖边界与并发预约。",
        },
    },
]


# ---------------------------------------------------------------------------
# 查询与序列化辅助
# ---------------------------------------------------------------------------

OPTION_KINDS = {
    "project_type": PROJECT_TYPES,
    "course_profile": COURSE_PROFILES,
    "frontend_stack": FRONTEND_STACKS,
    "backend_stack": BACKEND_STACKS,
    "database": DATABASES,
    "diagram_tool": DIAGRAM_TOOLS,
    "deployment": DEPLOYMENTS,
    "sensitivity_level": SENSITIVITY_LEVELS,
}


def option_label(kind: str, value: str, default: str = "") -> str:
    for item in OPTION_KINDS.get(kind, []):
        if item.get("value") == value:
            return item["label"]
    return default or value or "—"


def option_detail(kind: str, value: str) -> str:
    for item in OPTION_KINDS.get(kind, []):
        if item.get("value") == value:
            return item.get("detail", "")
    return ""


def option_hint(kind: str, value: str) -> str:
    for item in OPTION_KINDS.get(kind, []):
        if item.get("value") == value:
            return item.get("hint", "")
    return ""


def detail_label(value: str) -> str:
    for item in DETAIL_LEVELS:
        if item["value"] == value:
            return item["label"]
    return value


def outcome_label(value: str) -> str:
    for item in FEEDBACK_OUTCOMES:
        if item["value"] == value:
            return item["label"]
    return value


def tag_label(value: str) -> str:
    for item in FEEDBACK_TAGS:
        if item["value"] == value:
            return item["label"]
    return value


def rubric_for_profile(course_profile: str, codes: list[str]) -> list[dict]:
    """返回某档位下，某个 Agent 实际计入课程评分的评分点。"""
    allowed = set()
    if course_profile in ("dual", "se"):
        allowed.update(item["code"] for item in SE_RUBRIC)
    if course_profile in ("dual", "pm"):
        allowed.update(item["code"] for item in PM_RUBRIC)
    result = []
    for code in codes:
        if code in allowed:
            result.append(RUBRIC_INDEX[code])
    return result


def gates_for(codes: list[str]) -> list[dict]:
    return [RUBRIC_INDEX[code] for code in codes if code in RUBRIC_INDEX]


def all_rubric_for_profile(course_profile: str) -> list[dict]:
    items = []
    if course_profile in ("dual", "se"):
        items.extend(SE_RUBRIC)
    if course_profile in ("dual", "pm"):
        items.extend(PM_RUBRIC)
    return items


def meta_payload() -> dict:
    """前端 /api/meta 所需的全部元数据。"""
    agents = []
    for key in AGENT_ORDER:
        agent = AGENTS[key]
        stage = STAGES_BY_KEY[agent["stage"]]
        agents.append({
            **{k: v for k, v in agent.items() if k != "fields"},
            "stage_no": stage["no"],
            "stage_label": stage["label"],
            "stage_verb": stage["verb"],
            "detail_budget": DETAIL_BUDGETS,
            "fields_count": len(agent["fields"]),
        })
    return {
        "app": APP,
        "stages": STAGES,
        "agents": agents,
        "execution_order": AGENT_ORDER,
        "rubric": RUBRIC,
        "options": {
            "project_types": PROJECT_TYPES,
            "course_profiles": COURSE_PROFILES,
            "frontend_stacks": FRONTEND_STACKS,
            "backend_stacks": BACKEND_STACKS,
            "databases": DATABASES,
            "diagram_tools": DIAGRAM_TOOLS,
            "deployments": DEPLOYMENTS,
            "sensitivity_levels": SENSITIVITY_LEVELS,
            "detail_levels": DETAIL_LEVELS,
            "outcomes": FEEDBACK_OUTCOMES,
            "issue_tags": FEEDBACK_TAGS,
        },
        "detail_budgets": DETAIL_BUDGETS,
        "token_budget_range": [TOKEN_BUDGET_MIN, TOKEN_BUDGET_MAX],
        "field_labels": FIELD_LABELS,
        "project_templates": PROJECT_TEMPLATES,
        "feedback_tag_map": {item["value"]: item["label"] for item in FEEDBACK_TAGS},
        "feedback_outcome_map": {item["value"]: item["label"] for item in FEEDBACK_OUTCOMES},
        "handoffs": [
            {"from": src, "to": dst, "what": what}
            for (src, dst), what in HANDOFFS.items()
        ],
    }


def validate_registry() -> list[str]:
    """启动自检：依赖顺序、评分点覆盖、交接闭环。"""
    errors: list[str] = []
    seen: set[str] = set()
    for key in AGENT_ORDER:
        if key not in AGENTS:
            errors.append(f"未知 Agent：{key}")
            continue
        for dep in AGENTS[key]["deps"]:
            if dep not in seen:
                errors.append(f"依赖顺序错误：{key} 的依赖 {dep} 尚未执行")
        seen.add(key)
    for profile in ("dual", "se", "pm"):
        covered = set()
        for key in AGENT_ORDER:
            for item in rubric_for_profile(profile, AGENTS[key]["rubric"]):
                covered.add(item["code"])
        expected = {item["code"] for item in all_rubric_for_profile(profile)}
        missing = expected - covered
        if missing:
            errors.append(f"课程档位 {profile} 评分点未覆盖：{sorted(missing)}")
    gate_covered = set()
    for key in AGENT_ORDER:
        gate_covered.update(AGENTS[key]["gates"])
    for gate in GATES:
        if gate["code"] not in gate_covered:
            errors.append(f"门禁未覆盖：{gate['code']}")
    for key in AGENT_ORDER:
        for dep in AGENTS[key]["deps"]:
            if (dep, key) not in HANDOFFS:
                errors.append(f"缺少交接说明：{dep} → {key}")
    return errors


REGISTRY_ERRORS = validate_registry()
