from app import intake
from pathlib import Path
import json

CASES = {
"unit-labels": """# 项目名称
智能实验室预约系统

- 项目类型：课程设计
- 课程/标准档位：软件工程 + 项目管理（双标准）
- 主导航/目标：面向学院实验室的设备预约与借还管理。
- 目标用户/干系人：学生、实验室管理员
- 核心范围/模块：设备浏览、预约申请、审批流转、归还登记
- 核心业务实体：用户、设备、预约、报修
- 前端技术栈：Vue 3
- 后端技术栈：Python 标准库
- 数据库：SQLite
- 绘图工具：Mermaid + Draw.io
- 部署方式：本地单机进程
- 团队人数：3 人
- 计划周数：12 周
- 当前周：第 6 周
- 当前完成度：40%
- 预算：3,000 元
- 实际成本：1,200 元
- 合规要求：等保 2.0 二级；仅模拟数据
- 敏感级别：内部
- 联系电话：138****8000
- 联系邮箱：zhang***@example.edu.cn
""",
"unit-labels-bac": """# 项目名称
预算单位测试项目
- 项目类型：课程设计
- 课程/标准档位：软件工程
- 背景与目标：课程项目。
- 目标用户：学生
- 核心范围：预约、审批
- 核心实体：用户、预约
- 前端技术栈：React 18
- 后端技术栈：FastAPI
- 数据库：PostgreSQL 16
- 绘图工具：Mermaid
- 部署方式：Docker Compose 单机编排
- 团队人数：4 人
- 计划周数：8 周
- 当前周：3
- 完成度：25%
- 预算 BAC（元）：6,400
- 实际成本 AC（元）：4,100
- 合规要求：等保 2.0 二级
- 敏感级别：内部
""",
"negative-stack": """# 项目名称
负向技术栈测试
- 项目类型：课程设计
- 课程/标准档位：软件工程
- 背景与目标：本项目不使用 FastAPI/Flask，后端采用 Python 标准库；前端从 React 迁移到 Vue 3；数据库不采用 PostgreSQL，使用 SQLite。
- 目标用户：学生
- 核心范围：课程管理
- 核心实体：用户、课程
- 前端技术栈：不使用 React，采用 Vue 3
- 后端技术栈：不使用 FastAPI、Flask，采用 Python 标准库
- 数据库：不使用 PostgreSQL，使用 SQLite
- 绘图工具：Mermaid
- 部署方式：本地单机进程
- 团队人数：2 人
- 计划周数：10 周
- 当前周：4 周
- 完成度：30%
- 预算：2000 元
- 实际成本：800 元
- 合规要求：无
- 敏感级别：公开（无敏感信息）
""",
"masked-phone": """# 项目名称
脱敏手机号测试
- 项目类型：课程设计
- 课程/标准档位：软件工程
- 背景与目标：联系人手机号 138****8000；备用 139****1234；学号 2023***063；邮箱 lin***@example.edu.cn。
- 目标用户：学生
- 核心范围：信息管理
- 核心实体：用户、记录
- 前端技术栈：原生 HTML / CSS / JS
- 后端技术栈：Python 标准库
- 数据库：SQLite
- 绘图工具：Mermaid
- 部署方式：本地单机进程
- 团队人数：1 人
- 计划周数：6 周
- 当前周：2 周
- 完成度：20%
- 预算：1000 元
- 实际成本：300 元
- 合规要求：等保 2.0 二级
- 敏感级别：敏感（严格脱敏）
""",
}

out = {}
for name, text in CASES.items():
    res = intake.analyze(f"{name}.md", text.encode("utf-8"))
    out[name] = {
        "fields": res.get("fields"),
        "missing": [m.get("field") for m in res.get("missing", [])],
        "warnings": res.get("warnings"),
    }
    print("\n==", name)
    for k in ("frontend_stack", "backend_stack", "database", "deployment", "diagram_tool",
              "team_size", "planned_weeks", "elapsed_weeks", "percent_complete", "budget",
              "actual_cost", "compliance", "sensitivity_level", "raw_notes"):
        if k in (res.get("fields") or {}):
            print(" ", k, "=", repr(res["fields"][k])[:180])
    for f in ("name", "project_type", "course_profile", "description", "target_users", "scope", "entities"):
        if f in (res.get("fields") or {}):
            print(" ", f, "=", repr(res["fields"][f])[:160])
    print("  missing:", [m.get("field") for m in res.get("missing", [])])
    print("  warnings:", res.get("warnings"))

Path("docs/acceptance/jinfengming/evidence/edge-probe.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
