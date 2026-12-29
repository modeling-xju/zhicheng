# A06 前端开发基线 · 基于 Spring Boot + Vue 的高校乒乓球赛事管理系统

> 指纹 `ZC-2608 / A06 / cf4dbe1a` ｜ 标准档 ｜ 上游：A01 脱敏预检基线（`ZC-2608 / A01 / a0ea8254`）、A02 需求立项基线（`ZC-2608 / A02 / 4079ea40`）、A04 图纸生成基线（`ZC-2608 / A04 / 67ba2360`）、A05 数据库设计基线（`ZC-2608 / A05 / f72054fa`）
> 唯一事实来源：第 2 节项目上下文 + A01/A02/A04/A05 产物；缺失信息标 `[假设]` 并列入第 12 节待确认。
> 标注约定：`[SE-HLD]` 概要设计、`[SE-CODING]` 编码实现、`[SE-TEST]` 测试验证、`[TRACE]` 全链路追溯、`[STACK]` 技术栈适配、`[SEC]` 安全合规、`[LOG-FE]` 前端埋点。

---

## 0. 口径与裁决

| 项 | 裁决 | 依据 |
| --- | --- | --- |
| 技术栈 | Vue 3 + Vite + Pinia + Vue Router 4；不引入 Element Plus/Axios/其他 UI 库 | 第 2 节技术栈锁定；`[STACK]` |
| HTTP 客户端 | 原生 `fetch` 封装于 `src/api/http.ts`（不新增 axios 依赖） | 第 6 节「不新增未声明依赖」；`[STACK]` |
| 路由模式 | `createWebHistory` + 后端 SPA fallback（`/api/**` 除外全部回退 `index.html`）；若 A07 不提供 fallback 则切 `createWebHashHistory`（配置项 `VITE_ROUTER_MODE`） | 第 4 节 `[ROUTE]`；`[假设]` ASM-A06-01 |
| 表名/字段 | 以 A05 为准：`universities`/`users`/`events`/`registrations`/`match_results`/`rankings`/`announcements`/`audit_logs`/`point_rules` | A05 第 0 节表名裁决 |
| 角色 | `admin`（系统管理员）、`staff`（赛事工作人员）、`athlete`（普通用户/运动员）；评阅教师为只读验收角色，不建业务账号 | A02 STK-01~03、A04 ASM-A04-03 |
| 掩码展示 | 姓名 `王**`、账号 `u***01`、手机 `138****8000`、邮箱 `li***@example.edu.cn`、学号 `20****01`；页面只渲染 `*_masked` 字段 | A01 MASK-01~10、A05 第 1.2.2 节 |
| 令牌存储 | 会话令牌仅存内存（Pinia `session` store），刷新页面后重新登录；**禁止** localStorage/sessionStorage 存令牌或 L3 | A01 RULE-05/10、MASK-06；`[SEC]` |
| 接口契约 | 全部 `[待后端确认]`，以 A07 `DIFF-API` 定稿；统一响应 `{code,message,data,traceId}` | 第 4 节 `[API-REQ]`；`[TRACE]` |

---

## 1. `PAGE` 页面地图 `[SE-HLD][TRACE]`

### 1.1 页面清单（路由 / 任务 / 入口 / 权限 / 四态 / 演示路径）

> 权限列：`A`=系统管理员、`S`=赛事工作人员、`T`=普通用户（运动员）。四态：加载 / 空 / 错误重试 / 无权限。演示路径为答辩演示顺序。

| PAGE-ID | 页面 | 路由 | 任务 | 入口（菜单） | 权限 | 四态 | 演示路径 | 对应 REQ/UC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PAGE-01 | 登录页 | `/login` | 账号口令登录 | 未登录自动跳转 | 公开 | 加载/错误（统一文案）/无权限不适用 | ① 打开 `http://127.0.0.1:5173/login` | REQ-01/UC-01 |
| PAGE-02 | 工作台首页 | `/` | 按角色展示概览与快捷入口 | 登录后默认 | A/S/T | 加载/空/错误重试 | ② 登录后进入 | REQ-22/UC-01 |
| PAGE-03 | 高校信息管理 | `/colleges` | 高校增删改查、按名称/地区筛选 | 基础信息 | A 写；S/T 只读 | 加载/空/错误重试/无权限（写按钮隐藏） | ③ 管理员新增高校 `U004` | REQ-03/16/UC-03 |
| PAGE-04 | 参赛人员管理 | `/users` | 用户账号/角色/所属高校维护、停用 | 赛事与报名 | A 写；S 只读；T 不可见 | 加载/空/错误重试/无权限 | ④ 管理员新增运动员并分配角色 | REQ-04/UC-04 |
| PAGE-05 | 赛事管理 | `/events` | 赛事创建/编辑/状态流转 | 赛事与报名 | A/S 写；T 只读 | 加载/空/错误重试/无权限 | ⑤ 工作人员创建赛事并发布 | REQ-05/16/UC-05 |
| PAGE-06 | 报名管理 | `/registrations` | 报名登记/审核/取消；运动员看本人 | 赛事与报名 | S 写（本赛事）；A 全量；T 仅本人 | 加载/空/错误重试/无权限 | ⑥ 工作人员登记报名并审核通过 | REQ-06/02/UC-06 |
| PAGE-07 | 比赛成绩管理 | `/results` | 成绩录入/查询/修改留痕 | 成绩与排名 | S 写（本赛事）；A 全量；T 只读 | 加载/空/错误重试/无权限 | ⑦ 工作人员录入 R16 比分 | REQ-07/08/UC-07/08 |
| PAGE-08 | 积分规则配置 | `/point-rules` | 规则参数配置与版本化 | 成绩与排名 | A 写；S/T 不可见 | 加载/空/错误重试/无权限 | ⑧ 管理员保存规则 `v2` | REQ-09/UC-09 |
| PAGE-09 | 积分排名榜 | `/rankings` | 按赛事/高校查看排名 | 成绩与排名 | A/S/T 只读 | 加载/空/错误重试 | ⑨ 触发计算后查看排名榜 | REQ-10/11/18/UC-10/11 |
| PAGE-10 | 公告管理 | `/announcements/manage` | 公告发布/编辑/下架 | 公告与统计 | A 写；S/T 不可见 | 加载/空/错误重试/无权限 | ⑩ 管理员发布公告 | REQ-12/UC-12 |
| PAGE-11 | 公告列表（公开） | `/announcements` | 全部角色查看已发布公告 | 公告与统计 | A/S/T 只读 | 加载/空/错误重试 | ⑪ 运动员查看公告 | REQ-12/18/UC-12 |
| PAGE-12 | 数据统计 | `/statistics` | 参赛人数/场次/高校参赛数聚合 | 公告与统计 | A/S 只读；T 不可见 | 加载/空/错误重试/无权限 | ⑫ 按高校筛选统计 | REQ-13/19/UC-13 |
| PAGE-13 | 审计日志 | `/audit-logs` | 关键操作脱敏审计查询 | 系统管理 | A 只读；S/T 不可见 | 加载/空/错误重试/无权限 | ⑬ 管理员按动作筛选 | REQ-14/UC-14 |
| PAGE-14 | 个人中心 | `/profile` | 本人信息（掩码）、修改口令、退出 | 右上角用户菜单 | A/S/T | 加载/错误重试 | ⑭ 退出登录 | REQ-17/UC-17 |
| PAGE-15 | 403 无权限 | `/403` | 越权提示与返回 | 守卫跳转 | 公开 | 静态 | ⑮ 运动员访问 `/users` | REQ-02/UC-02 |
| PAGE-16 | 404 未找到 | `/:pathMatch(.*)*` | 路径不存在提示 | 守卫跳转 | 公开 | 静态 | — | — |

**覆盖核对**：5 模块（高校信息管理 PAGE-03；参赛人员与赛事管理 PAGE-04/05/06；比赛成绩管理 PAGE-07；积分与排名管理 PAGE-08/09；赛事公告与数据统计 PAGE-10/11/12）+ 登录/个人中心（PAGE-01/02/14）+ 403/404（PAGE-15/16）全部落页。`[SE-HLD][TRACE]`

### 1.2 角色 × 菜单矩阵（菜单由路由表 `meta.roles` 生成）

| 菜单项 | 路由 | admin | staff | athlete |
| --- | --- | --- | --- | --- |
| 工作台 | `/` | ✅ | ✅ | ✅ |
| 高校信息管理 | `/colleges` | ✅ | ✅（只读） | ✅（只读） |
| 参赛人员管理 | `/users` | ✅ | ✅（只读） | ❌ |
| 赛事管理 | `/events` | ✅ | ✅ | ✅（只读） |
| 报名管理 | `/registrations` | ✅ | ✅ | ✅（仅本人） |
| 比赛成绩管理 | `/results` | ✅ | ✅ | ✅（只读） |
| 积分规则配置 | `/point-rules` | ✅ | ❌ | ❌ |
| 积分排名榜 | `/rankings` | ✅ | ✅ | ✅ |
| 公告管理 | `/announcements/manage` | ✅ | ❌ | ❌ |
| 公告列表 | `/announcements` | ✅ | ✅ | ✅ |
| 数据统计 | `/statistics` | ✅ | ✅ | ❌ |
| 审计日志 | `/audit-logs` | ✅ | ❌ | ❌ |
| 个人中心 | `/profile` | ✅ | ✅ | ✅ |

### 1.3 移动断点 `[SE-HLD]`

| 断点 | 宽度 | 布局 | 说明 |
| --- | --- | --- | --- |
| `sm` | `<768px` | 侧边菜单折叠为顶部抽屉；表格转卡片列表；表单单列 | 答辩演示以桌面为主，移动仅保证可读可操作 |
| `md` | `768–1199px` | 侧边菜单可折叠；表格横向滚动 | — |
| `lg` | `≥1200px` | 固定侧边菜单 + 内容区；表格完整列 | 默认演示视口 1440×900 |

---

## 2. `ROUTE` 路由表 / RBAC / 403 / 按钮权限 `[SE-HLD][SEC]`

### 2.1 路由表（`src/router/index.ts` 权威定义）

| 路由名 | path | 组件 | `meta.roles` | `meta.title` | `meta.requiresAuth` | 守卫行为 |
| --- | --- | --- | --- | --- | --- | --- |
| `login` | `/login` | `views/LoginView.vue` | `[]`（公开） | 登录 | false | 已登录访问 → 重定向 `/` |
| `home` | `/` | `views/HomeView.vue` | `['admin','staff','athlete']` | 工作台 | true | 未登录 → `/login?redirect=` |
| `colleges` | `/colleges` | `views/CollegeListView.vue` | `['admin','staff','athlete']` | 高校信息管理 | true | 角色不在 → `/403` |
| `users` | `/users` | `views/UserListView.vue` | `['admin','staff']` | 参赛人员管理 | true | 同上 |
| `events` | `/events` | `views/EventListView.vue` | `['admin','staff','athlete']` | 赛事管理 | true | 同上 |
| `registrations` | `/registrations` | `views/RegistrationListView.vue` | `['admin','staff','athlete']` | 报名管理 | true | 同上；athlete 仅本人数据（后端过滤） |
| `results` | `/results` | `views/ResultListView.vue` | `['admin','staff','athlete']` | 比赛成绩管理 | true | 同上 |
| `point-rules` | `/point-rules` | `views/PointRuleView.vue` | `['admin']` | 积分规则配置 | true | 同上 |
| `rankings` | `/rankings` | `views/RankingListView.vue` | `['admin','staff','athlete']` | 积分排名榜 | true | 同上 |
| `announcements-manage` | `/announcements/manage` | `views/AnnouncementManageView.vue` | `['admin']` | 公告管理 | true | 同上 |
| `announcements` | `/announcements` | `views/AnnouncementListView.vue` | `['admin','staff','athlete']` | 公告列表 | true | 同上 |
| `statistics` | `/statistics` | `views/StatisticsView.vue` | `['admin','staff']` | 数据统计 | true | 同上 |
| `audit-logs` | `/audit-logs` | `views/AuditLogView.vue` | `['admin']` | 审计日志 | true | 同上 |
| `profile` | `/profile` | `views/ProfileView.vue` | `['admin','staff','athlete']` | 个人中心 | true | 同上 |
| `forbidden` | `/403` | `views/ForbiddenView.vue` | `[]` | 无权限 | false | — |
| `not-found` | `/:pathMatch(.*)*` | `views/NotFoundView.vue` | `[]` | 页面不存在 | false | — |

### 2.2 路由守卫逻辑（`src/router/guards.ts`）

```ts
// src/router/guards.ts
import type { Router } from 'vue-router'
import { useSessionStore } from '@/stores/session'
import { logEvent } from '@/utils/logger'

export function installGuards(router: Router): void {
  router.beforeEach((to) => {
    const session = useSessionStore()
    const requiresAuth = to.meta.requiresAuth !== false
    const roles = (to.meta.roles as string[] | undefined) ?? []

    // 1) 未登录 → 登录页（带 redirect）
    if (requiresAuth && !session.isAuthenticated) {
      return { name: 'login', query: { redirect: to.fullPath } }
    }
    // 2) 已登录访问登录页 → 首页
    if (to.name === 'login' && session.isAuthenticated) {
      return { name: 'home' }
    }
    // 3) 角色校验：越权 → 403
    if (roles.length > 0 && !roles.includes(session.role)) {
      logEvent('route_forbidden', { to: to.fullPath, role: session.role, traceId: session.traceId })
      return { name: 'forbidden', query: { from: to.fullPath } }
    }
    return true
  })

  router.afterEach((to) => {
    document.title = `${(to.meta.title as string) ?? '首页'} · 高校乒乓球赛事管理系统`
  })
}
```

### 2.3 按钮级权限（`src/directives/permission.ts` + `usePermission`）

```ts
// src/directives/permission.ts
import type { Directive } from 'vue'
import { useSessionStore } from '@/stores/session'

/** 权限点定义：与 A02 REQ-02 角色权限一致，服务端仍二次校验 */
export const PERMISSIONS = {
  'college:write': ['admin'],
  'user:write': ['admin'],
  'event:write': ['admin', 'staff'],
  'registration:write': ['admin', 'staff'],
  'result:write': ['admin', 'staff'],
  'point-rule:write': ['admin'],
  'ranking:calculate': ['admin', 'staff'],
  'announcement:write': ['admin'],
  'audit:read': ['admin'],
  'statistics:read': ['admin', 'staff'],
} as const

export type PermissionKey = keyof typeof PERMISSIONS

export function hasPermission(role: string, key: PermissionKey): boolean {
  return (PERMISSIONS[key] as readonly string[]).includes(role)
}

/** v-permission="'college:write'" —— 无权限时移除元素（仅 UI 裁剪，非安全边界） */
export const vPermission: Directive<HTMLElement, PermissionKey> = {
  mounted(el, binding) {
    const session = useSessionStore()
    if (!hasPermission(session.role, binding.value)) {
      el.parentNode?.removeChild(el)
    }
  },
}
```

> `[SEC]` 按钮级权限仅做 UI 裁剪，**不替代后端鉴权**（A01 RULE-02）；越权请求由后端返回 403，前端统一跳 `/403` 或提示。`[TRACE]`

---

## 3. `COMP` 组件树 / 状态 / 契约 `[SE-HLD][SE-CODING]`

### 3.1 目录结构（与第 8 节骨架一致）

```
frontend/
├─ index.html
├─ package.json
├─ vite.config.ts
├─ tsconfig.json
├─ .env.development
├─ .env.production
├─ src/
│  ├─ main.ts
│  ├─ App.vue
│  ├─ router/
│  │  ├─ index.ts
│  │  └─ guards.ts
│  ├─ stores/
│  │  ├─ session.ts
│  │  ├─ ui.ts
│  │  └─ form.ts
│  ├─ api/
│  │  ├─ http.ts
│  │  ├─ auth.ts
│  │  ├─ colleges.ts
│  │  ├─ users.ts
│  │  ├─ events.ts
│  │  ├─ registrations.ts
│  │  ├─ results.ts
│  │  ├─ rankings.ts
│  │  ├─ announcements.ts
│  │  ├─ statistics.ts
│  │  └─ audit.ts
│  ├─ components/
│  │  ├─ layout/AppLayout.vue
│  │  ├─ layout/AppSidebar.vue
│  │  ├─ layout/AppHeader.vue
│  │  ├─ common/DataTable.vue
│  │  ├─ common/PaginationBar.vue
│  │  ├─ common/StateWrapper.vue
│  │  ├─ common/ConfirmDialog.vue
│  │  ├─ common/FormField.vue
│  │  └─ common/ErrorBoundary.vue
│  ├─ views/
│  │  ├─ LoginView.vue
│  │  ├─ HomeView.vue
│  │  ├─ CollegeListView.vue
│  │  ├─ UserListView.vue
│  │  ├─ EventListView.vue
│  │  ├─ RegistrationListView.vue
│  │  ├─ ResultListView.vue
│  │  ├─ PointRuleView.vue
│  │  ├─ RankingListView.vue
│  │  ├─ AnnouncementManageView.vue
│  │  ├─ AnnouncementListView.vue
│  │  ├─ StatisticsView.vue
│  │  ├─ AuditLogView.vue
│  │  ├─ ProfileView.vue
│  │  ├─ ForbiddenView.vue
│  │  └─ NotFoundView.vue
│  ├─ composables/
│  │  ├─ useListQuery.ts
│  │  └─ usePermission.ts
│  ├─ utils/
│  │  ├─ logger.ts
│  │  ├─ validators.ts
│  │  └─ format.ts
│  ├─ directives/permission.ts
│  └─ styles/base.css
└─ tests/
   ├─ unit/            # Vitest
   └─ e2e/             # Playwright
```

### 3.2 组件树（页面 → 容器 → 展示三层）

```
App.vue
└─ RouterView
   ├─ LoginView.vue（页面）
   │  └─ FormField.vue（展示）×2 + 提交按钮
   └─ AppLayout.vue（容器）
      ├─ AppSidebar.vue（展示，菜单由路由表生成）
      ├─ AppHeader.vue（展示，用户菜单/退出）
      └─ RouterView
         ├─ CollegeListView.vue（页面/容器）
         │  ├─ 筛选表单（名称/地区）
         │  ├─ DataTable.vue（展示）
         │  ├─ PaginationBar.vue（展示）
         │  ├─ ConfirmDialog.vue（展示）
         │  └─ StateWrapper.vue（展示：加载/空/错误重试/无权限）
         ├─ UserListView.vue → 同上结构
         ├─ EventListView.vue → 同上结构
         ├─ RegistrationListView.vue → 同上结构
         ├─ ResultListView.vue → 同上结构
         ├─ PointRuleView.vue → 表单 + 版本列表
         ├─ RankingListView.vue → 筛选 + DataTable + PaginationBar
         ├─ AnnouncementManageView.vue → 表单 + DataTable
         ├─ AnnouncementListView.vue → DataTable
         ├─ StatisticsView.vue → 筛选 + 指标卡片 + 聚合表
         ├─ AuditLogView.vue → 筛选 + DataTable
         ├─ ProfileView.vue → 掩码信息 + 修改口令表单
         ├─ ForbiddenView.vue
         └─ NotFoundView.vue
```

### 3.3 状态分层（Pinia）

| 状态类型 | Store | 内容 | 持久化 | 说明 |
| --- | --- | --- | --- | --- |
| 会话 | `stores/session.ts` | `token`（内存）、`user`（id/username/role/realNameMasked）、`traceId` | 否（刷新即失效，重新登录） | `[SEC]` 禁止 localStorage 存令牌 |
| 服务端 | 各页面 `useListQuery` 组合式 + 页面局部 `ref` | 列表数据、分页、筛选、加载/错误状态 | 否 | 分页筛选进 URL query |
| 表单 | `stores/form.ts`（通用表单草稿/错误映射） | 字段值、字段错误、提交中 | 否 | 页面卸载即清 |
| UI | `stores/ui.ts` | 侧边栏折叠、全局 toast、确认弹窗 | 否 | — |

### 3.4 组件契约（props / events）

| 组件 | props | emits | 说明 |
| --- | --- | --- | --- |
| `DataTable.vue` | `columns: Column[]`、`rows: Record<string, unknown>[]`、`loading: boolean`、`rowKey: string`、`emptyText?: string` | `row-action(payload: { action: string; row: Record<string, unknown> })` | 纯展示，不请求数据；列定义含 `key/label/width/formatter` |
| `PaginationBar.vue` | `page: number`、`pageSize: number`、`total: number` | `update:page`、`update:pageSize` | 受控组件 |
| `StateWrapper.vue` | `loading: boolean`、`error: string \| null`、`empty: boolean`、`forbidden?: boolean` | `retry` | 四态统一渲染；`forbidden` 时展示无权限文案 |
| `ConfirmDialog.vue` | `open: boolean`、`title: string`、`message: string`、`confirmText?: string` | `confirm`、`cancel` | 键盘 Esc 关闭，focus 陷阱 |
| `FormField.vue` | `label: string`、`for: string`、`error?: string`、`required?: boolean`、`hint?: string` | — | 渲染 `<label for>` + 错误 `aria-describedby` |
| `ErrorBoundary.vue` | — | `error` | `onErrorCaptured` 捕获渲染错误，展示兜底 UI 并上报 `[LOG-FE]` |

### 3.5 分页筛选进 URL（`useListQuery.ts`）

```ts
// src/composables/useListQuery.ts
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

export interface ListQuery {
  page: number
  pageSize: number
  [key: string]: string | number | undefined
}

/** 分页/筛选与 URL query 双向同步，刷新可恢复 */
export function useListQuery(defaults: ListQuery) {
  const route = useRoute()
  const router = useRouter()

  const query = computed<ListQuery>(() => {
    const q = route.query
    const page = Number(q.page ?? defaults.page)
    const pageSize = Number(q.pageSize ?? defaults.pageSize)
    const rest: Record<string, string | undefined> = {}
    for (const key of Object.keys(defaults)) {
      if (key === 'page' || key === 'pageSize') continue
      const v = q[key]
      rest[key] = typeof v === 'string' && v.length > 0 ? v : undefined
    }
    return { ...rest, page: Number.isFinite(page) && page > 0 ? page : defaults.page, pageSize: Number.isFinite(pageSize) && pageSize > 0 ? pageSize : defaults.pageSize }
  })

  function update(patch: Partial<ListQuery>): void {
    const next: Record<string, string> = {}
    const merged = { ...query.value, ...patch }
    for (const [k, v] of Object.entries(merged)) {
      if (v !== undefined && v !== '' && !(k === 'page' && v === defaults.page) && !(k === 'pageSize' && v === defaults.pageSize)) {
        next[k] = String(v)
      }
    }
    router.replace({ query: next })
  }

  watch(() => route.query, () => { /* 触发页面重新请求由页面 watch(query) 完成 */ })

  return { query, update }
}
```

---

## 4. `API-REQ` 接口需求清单 `[TRACE][SEC]`

> **全部条目 `[待后端确认]`**，以 A07 `DIFF-API` 定稿。统一响应体：`{ code: number, message: string, data: T, traceId: string }`；成功 `code=0`；错误码约定：`40001` 参数校验失败、`40101` 未登录/令牌失效、`40301` 无权限、`40401` 资源不存在、`40901` 唯一冲突、`40902` 幂等重复、`42201` 业务规则不满足、`50001` 系统异常。分页响应 `data: { list: T[], total: number, page: number, pageSize: number }`。`[TRACE]`

### 4.1 认证与用户（`users`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-01 | POST | `/api/auth/login` | 请求 `{username, password}`；响应 `{token, user:{id,username,role,realNameMasked}}` | 40001/40101/40301（停用） | — | — | 公开 | `[待后端确认]` |
| API-02 | POST | `/api/auth/logout` | Header `Authorization: Bearer <token>` | 40101 | — | — | A/S/T | `[待后端确认]` |
| API-03 | GET | `/api/auth/me` | 响应 `{id,username,role,realNameMasked,collegeId}` | 40101 | — | — | A/S/T | `[待后端确认]` |
| API-04 | GET | `/api/users` | query `page,pageSize,keyword,role,collegeId,status` | 40101/40301 | `page/pageSize`，默认 `created_at desc` | — | A/S（S 只读） | `[待后端确认]` |
| API-05 | GET | `/api/users/{id}` | 响应含 `realNameMasked,phoneMasked,emailMasked,studentNoMasked` | 40401 | — | — | A/S | `[待后端确认]` |
| API-06 | POST | `/api/users` | `{username,password,realName,role,collegeId,phone?,email?,studentNo?}` | 40001/40901 | — | `Idempotency-Key` | A | `[待后端确认]` |
| API-07 | PUT | `/api/users/{id}` | `{realName?,role?,collegeId?,status?}` | 40001/40401/40901 | — | — | A | `[待后端确认]` |
| API-08 | PATCH | `/api/users/{id}/status` | `{status:'active'\|'banned'}` | 40001/40401 | — | — | A | `[待后端确认]` |

### 4.2 高校（`universities`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-09 | GET | `/api/colleges` | query `page,pageSize,name,region,status` | 40101 | `page/pageSize`，默认 `name asc` | — | A/S/T | `[待后端确认]` |
| API-10 | GET | `/api/colleges/{id}` | — | 40401 | — | — | A/S/T | `[待后端确认]` |
| API-11 | POST | `/api/colleges` | `{code,name,region,status?}` | 40001/40901（code 重复） | — | `Idempotency-Key` | A | `[待后端确认]` |
| API-12 | PUT | `/api/colleges/{id}` | `{code?,name?,region?,status?}` | 40001/40401/40901 | — | — | A | `[待后端确认]` |
| API-13 | DELETE | `/api/colleges/{id}` | 被赛事/用户引用时拒绝 | 40401/42201（被引用） | — | — | A | `[待后端确认]` |

### 4.3 赛事（`events`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-14 | GET | `/api/events` | query `page,pageSize,keyword,status,collegeId` | 40101 | `page/pageSize`，默认 `start_time desc` | — | A/S/T | `[待后端确认]` |
| API-15 | GET | `/api/events/{id}` | — | 40401 | — | — | A/S/T | `[待后端确认]` |
| API-16 | POST | `/api/events` | `{name,startTime,endTime,location,format,collegeId}` | 40001/42201（时间非法） | — | `Idempotency-Key` | A/S | `[待后端确认]` |
| API-17 | PUT | `/api/events/{id}` | 同上（已结束赛事关键字段不可改） | 40001/40401/42201 | — | — | A/S | `[待后端确认]` |
| API-18 | PATCH | `/api/events/{id}/status` | `{status:'draft'\|'open'\|'ongoing'\|'finished'}` | 40001/42201（非法流转） | — | — | A/S | `[待后端确认]` |

### 4.4 报名（`registrations`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-19 | GET | `/api/registrations` | query `page,pageSize,eventId,status,userId`（athlete 强制本人） | 40101/40301 | `page/pageSize`，默认 `created_at desc` | — | A/S/T | `[待后端确认]` |
| API-20 | POST | `/api/registrations` | `{eventId,userId}` | 40001/40901（重复有效报名）/42201（赛事非 open） | — | `Idempotency-Key` | A/S | `[待后端确认]` |
| API-21 | PATCH | `/api/registrations/{id}/status` | `{status:'confirmed'\|'cancelled'}` | 40001/40401/42201 | — | — | A/S | `[待后端确认]` |

### 4.5 比赛成绩（`match_results`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-22 | GET | `/api/results` | query `page,pageSize,eventId,round,registrationId` | 40101 | `page/pageSize`，默认 `created_at desc` | — | A/S/T | `[待后端确认]` |
| API-23 | POST | `/api/results` | `{eventId,registrationId,round,opponentRegistrationId?,scoreA,scoreB,result}` | 40001/40901（同报名同轮次重复）/42201（胜负与比分不一致） | — | `Idempotency-Key` | A/S | `[待后端确认]` |
| API-24 | PUT | `/api/results/{id}` | `{scoreA,scoreB,result}`（修改留痕） | 40001/40401/42201 | — | — | A/S | `[待后端确认]` |
| API-25 | DELETE | `/api/results/{id}` | 逻辑作废 `active_flag=0` | 40401 | — | — | A/S | `[待后端确认]` |

### 4.6 积分规则与排名（`point_rules` / `rankings`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-26 | GET | `/api/point-rules` | query `page,pageSize,isActive` | 40101/40301 | `page/pageSize`，默认 `created_at desc` | — | A | `[待后端确认]` |
| API-27 | POST | `/api/point-rules` | `{version,winPoints,losePoints,walkoverPoints}` | 40001/40901（version 重复） | — | `Idempotency-Key` | A | `[待后端确认]` |
| API-28 | PATCH | `/api/point-rules/{id}/activate` | 激活指定版本（其余置 `is_active=0`） | 40401/42201 | — | — | A | `[待后端确认]` |
| API-29 | POST | `/api/rankings/calculate` | `{eventId}`；无成绩/无规则拒绝 | 40001/42201 | — | `Idempotency-Key`（批次号） | A/S | `[待后端确认]` |
| API-30 | GET | `/api/rankings` | query `page,pageSize,eventId,collegeId` | 40101 | `page/pageSize`，默认 `points desc, rank_no asc` | — | A/S/T | `[待后端确认]` |

### 4.7 公告（`announcements`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-31 | GET | `/api/announcements` | query `page,pageSize,eventId,status`（非 admin 强制 `published`） | 40101 | `page/pageSize`，默认 `published_at desc` | — | A/S/T | `[待后端确认]` |
| API-32 | GET | `/api/announcements/{id}` | — | 40401 | — | — | A/S/T | `[待后端确认]` |
| API-33 | POST | `/api/announcements` | `{eventId?,title,content,status}` | 40001/42201（正文空/含敏感词） | — | `Idempotency-Key` | A | `[待后端确认]` |
| API-34 | PUT | `/api/announcements/{id}` | `{title?,content?,status?}` | 40001/40401 | — | — | A | `[待后端确认]` |
| API-35 | PATCH | `/api/announcements/{id}/status` | `{status:'published'\|'archived'}` | 40001/40401/42201 | — | — | A | `[待后端确认]` |

### 4.8 统计与审计（聚合 / `audit_logs`）

| API-ID | 方法 | 路径 | 字段/参数 | 错误码 | 分页/排序 | 幂等键 | 角色 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| API-36 | GET | `/api/statistics` | query `collegeId?,eventId?`；响应 `{participantCount,eventCount,collegeCount,matchCount,winLose:{win,lose,walkover}}` | 40101/40301 | — | — | A/S | `[待后端确认]` |
| API-37 | GET | `/api/audit-logs` | query `page,pageSize,action,targetType,from,to` | 40101/40301 | `page/pageSize`，默认 `created_at desc` | — | A | `[待后端确认]` |

**覆盖核对**：7 实体（高校 API-09~13、用户 API-04~08、赛事 API-14~18、报名 API-19~21、比赛成绩 API-22~25、积分排名 API-26~30、公告 API-31~35）+ 登录/审计/统计（API-01~03、API-36~37）全部闭环；每项标 `[待后端确认]`，A07 可直接据此出 `DIFF-API`。`[TRACE]`

### 4.9 前端请求层（`src/api/http.ts`）

```ts
// src/api/http.ts
import { useSessionStore } from '@/stores/session'
import { logEvent } from '@/utils/logger'

export interface ApiResponse<T> {
  code: number
  message: string
  data: T
  traceId: string
}

export class ApiError extends Error {
  constructor(public code: number, message: string, public traceId: string, public status: number) {
    super(message)
    this.name = 'ApiError'
  }
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  query?: Record<string, string | number | undefined>
  body?: unknown
  idempotencyKey?: string
  signal?: AbortSignal
}

function buildUrl(path: string, query?: Record<string, string | number | undefined>): string {
  const url = new URL(`${BASE_URL}${path}`, window.location.origin)
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== '') url.searchParams.set(k, String(v))
    }
  }
  return url.toString()
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const session = useSessionStore()
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (session.token) headers.Authorization = `Bearer ${session.token}`
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey

  let res: Response
  try {
    res = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    })
  } catch (e) {
    logEvent('api_network_error', { path, traceId: session.traceId })
    throw new ApiError(50001, '网络异常，请稍后重试', session.traceId, 0)
  }

  let payload: ApiResponse<T>
  try {
    payload = (await res.json()) as ApiResponse<T>
  } catch {
    throw new ApiError(50001, '响应格式异常', session.traceId, res.status)
  }

  if (!res.ok || payload.code !== 0) {
    // 401 → 清会话并跳登录；403 → 跳 403
    if (res.status === 401 || payload.code === 40101) {
      session.clear()
      window.location.assign('/login')
    }
    logEvent('api_error', { path, code: payload.code, status: res.status, traceId: payload.traceId })
    throw new ApiError(payload.code, payload.message || '请求失败', payload.traceId, res.status)
  }
  return payload.data
}

export const http = {
  get: <T>(path: string, query?: RequestOptions['query'], signal?: AbortSignal) =>
    request<T>(path, { method: 'GET', query, signal }),
  post: <T>(path: string, body?: unknown, idempotencyKey?: string) =>
    request<T>(path, { method: 'POST', body, idempotencyKey }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PATCH', body }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
}
```

---

## 5. 表单校验对齐 A05 ER `[SE-CODING][SEC]`

> 前端校验仅做即时反馈，**不复制后端规则**；最终以 A05 CHECK/UNIQUE/FK 与后端校验为准。错误落点：字段级 `FormField.error` + 提交时顶部汇总。`[TRACE]`

### 5.1 校验规则表（`src/utils/validators.ts`）

| 实体/表单 | 字段 | 类型/必填 | 长度/格式 | 枚举/外键 | 唯一/业务规则 | 即时校验 | 提交校验 | 错误落点 | A05 依据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 高校 | `code` | string 必填 | ≤32，`^[A-Za-z0-9_-]+$` | — | 唯一（后端 40901） | 失焦 | 提交 | `code` 字段 | `universities.code` UK |
| 高校 | `name` | string 必填 | ≤100 | — | — | 失焦 | 提交 | `name` 字段 | `universities.name` |
| 高校 | `region` | string 必填 | ≤64 | — | — | 失焦 | 提交 | `region` 字段 | `universities.region` |
| 高校 | `status` | 枚举 | — | `active/inactive` | — | 选择即校验 | 提交 | `status` 字段 | `chk_universities_status` |
| 用户 | `username` | string 必填 | ≤64，`^[A-Za-z0-9_]+$` | — | 唯一（40901） | 失焦 | 提交 | `username` 字段 | `users.username` UK |
| 用户 | `password` | string 必填（新增） | 8–64，含字母+数字 | — | — | 输入 | 提交 | `password` 字段 | A01 RULE-01（BCrypt 后端） |
| 用户 | `realName` | string 必填 | ≤64 | — | — | 失焦 | 提交 | `realName` 字段 | `users.real_name` |
| 用户 | `role` | 枚举必填 | — | `admin/staff/athlete` | — | 选择即校验 | 提交 | `role` 字段 | `chk_users_role` |
| 用户 | `collegeId` | 外键必填 | 正整数 | 高校存在 | — | 选择即校验 | 提交 | `collegeId` 字段 | `fk_users_college` |
| 用户 | `phone` | 可选 | `^1[3-9]\d{9}$`（虚构） | — | — | 失焦 | 提交 | `phone` 字段 | A01 MASK-02 |
| 用户 | `email` | 可选 | 邮箱格式 | — | — | 失焦 | 提交 | `email` 字段 | A01 MASK-03 |
| 用户 | `studentNo` | 可选 | ≤20 | — | — | 失焦 | 提交 | `studentNo` 字段 | A01 MASK-04 |
| 赛事 | `name` | string 必填 | ≤120 | — | — | 失焦 | 提交 | `name` 字段 | `events.name` |
| 赛事 | `startTime`/`endTime` | datetime 必填 | — | — | `endTime > startTime` | 选择即校验 | 提交 | `endTime` 字段 | `chk_events_time` |
| 赛事 | `location` | string 必填 | ≤120 | — | — | 失焦 | 提交 | `location` 字段 | `events.location` |
| 赛事 | `format` | 枚举必填 | — | `single_elimination/round_robin` | — | 选择即校验 | 提交 | `format` 字段 | `chk_events_format` |
| 赛事 | `collegeId` | 外键必填 | 正整数 | 高校存在 | — | 选择即校验 | 提交 | `collegeId` 字段 | `fk_events_college` |
| 报名 | `eventId` | 外键必填 | 正整数 | 赛事存在且 `status=open` | 同用户同赛事仅 1 次有效报名（40901） | 选择即校验 | 提交 | `eventId` 字段 | `uk_registrations_active` |
| 报名 | `userId` | 外键必填 | 正整数 | 用户存在且 `status=active` | 同上 | 选择即校验 | 提交 | `userId` 字段 | `fk_registrations_user` |
| 成绩 | `eventId` | 外键必填 | 正整数 | 赛事存在且 `status=ongoing` | — | 选择即校验 | 提交 | `eventId` 字段 | `events.status` |
| 成绩 | `registrationId` | 外键必填 | 正整数 | 报名存在且 `confirmed` | 同报名同轮次仅 1 条有效成绩（40901） | 选择即校验 | 提交 | `registrationId` 字段 | `uk_results_active` |
| 成绩 | `round` | string 必填 | ≤32 | — | — | 失焦 | 提交 | `round` 字段 | `match_results.round` |
| 成绩 | `scoreA`/`scoreB` | int 必填 | ≥0 整数 | — | 胜负与比分一致：`win→A>B`、`lose→A<B`、`walkover` 不限 | 输入 | 提交 | `scoreB` 字段 | `chk_results_result_score` |
| 成绩 | `result` | 枚举必填 | — | `win/lose/walkover` | 同上 | 选择即校验 | 提交 | `result` 字段 | `chk_results_result` |
| 积分规则 | `version` | string 必填 | ≤16，`^v\d+(\.\d+)?$` | — | 唯一（40901） | 失焦 | 提交 | `version` 字段 | `uk_point_rules_version` |
| 积分规则 | `winPoints`/`losePoints`/`walkoverPoints` | int 必填 | ≥0 整数 | — | — | 输入 | 提交 | 对应字段 | `chk_point_rules_points` |
| 公告 | `title` | string 必填 | ≤150 | — | — | 失焦 | 提交 | `title` 字段 | `announcements.title` |
| 公告 | `content` | string 必填 | 非空，≤5000 | — | 禁止夹带手机号/邮箱/身份证模式 | 输入 | 提交 | `content` 字段 | A01 RULE-08、`announcements.content` |
| 公告 | `status` | 枚举必填 | — | `draft/published/archived` | — | 选择即校验 | 提交 | `status` 字段 | `chk_announcements_status` |
| 公告 | `eventId` | 外键可选 | 正整数 | 赛事存在 | — | 选择即校验 | 提交 | `eventId` 字段 | `fk_announcements_event` |

### 5.2 校验工具（`src/utils/validators.ts`）

```ts
// src/utils/validators.ts
export const RE = {
  code: /^[A-Za-z0-9_-]{1,32}$/,
  username: /^[A-Za-z0-9_]{1,64}$/,
  phone: /^1[3-9]\d{9}$/,
  email: /^[^\s@]+@[^\s@]+\.[^\s@]+$/,
  version: /^v\d+(\.\d+)?$/,
  pii: /(1[3-9]\d{9})|([\w.+-]+@[\w-]+\.[\w.]+)|(\d{17}[\dXx])/,
} as const

export function required(v: unknown): string | null {
  return v === undefined || v === null || String(v).trim() === '' ? '该项为必填' : null
}

export function maxLen(v: string, n: number): string | null {
  return v.length > n ? `长度不能超过 ${n}` : null
}

export function nonNegativeInt(v: unknown): string | null {
  const n = Number(v)
  return Number.isInteger(n) && n >= 0 ? null : '必须为非负整数'
}

export function validateResultScore(result: string, a: number, b: number): string | null {
  if (result === 'win' && !(a > b)) return '胜负为“胜”时，参赛方比分须大于对手'
  if (result === 'lose' && !(a < b)) return '胜负为“负”时，参赛方比分须小于对手'
  return null
}

export function containsPii(text: string): boolean {
  return RE.pii.test(text)
}
```

---

## 6. `TDD-FE` 测试设计 `[SE-TEST]`

> 先写失败测试（红）→ 实现 → 通过（绿）→ 重构。工具：Vitest（单元）+ Playwright（冒烟）；脚本 `npm run test:unit`、`npm run test:e2e`。`[SE-TEST][TRACE]`

### 6.1 Given/When/Then 用例（≥6 条）

| TC-ID | 类型 | Given | When | Then | 覆盖 |
| --- | --- | --- | --- | --- | --- |
| TC-FE-01 | 单元（守卫） | 未登录，访问 `/colleges` | 触发 `router.beforeEach` | 重定向 `/login?redirect=/colleges` | REQ-01/02 |
| TC-FE-02 | 单元（守卫） | 已登录 `athlete`，访问 `/users` | 触发守卫 | 重定向 `/403`，并上报 `route_forbidden` | REQ-02 |
| TC-FE-03 | 单元（校验） | 成绩表单 `result='win'`，`scoreA=1,scoreB=3` | 提交 | 返回错误「胜负为“胜”时，参赛方比分须大于对手」，不调用 API | REQ-07 |
| TC-FE-04 | 单元（API 错误） | mock `POST /api/colleges` 返回 `{code:40901,message:'高校代码已存在',traceId:'t1'}` | 提交表单 | 字段 `code` 显示错误，页面不崩溃，`api_error` 埋点带 `traceId='t1'` | REQ-03/20 |
| TC-FE-05 | 单元（四态） | `StateWrapper` 传入 `loading=true` | 渲染 | 显示加载态；`error='网络异常'` 时显示重试按钮并触发 `retry` | REQ-20 |
| TC-FE-06 | 单元（掩码） | 用户列表返回 `realNameMasked='王**'`、`username='u***01'` | 渲染 | 页面显示掩码，不出现明文姓名/账号 | A01 MASK-01/07 |
| TC-FE-07 | E2E 冒烟 | 启动前后端，访问 `/login` | 输入 `admin01`/`Demo@2026` 登录 → 打开 `/colleges` → 新增高校 `U004` | 列表出现 `U004`，请求 `/api/colleges` 成功 | ACC-01/02 |
| TC-FE-08 | E2E 冒烟 | 以 `athlete01` 登录 | 访问 `/users` | 跳转 `/403`，页面显示无权限 | REQ-02 |

### 6.2 Vitest 示例（`tests/unit/guards.spec.ts`）

```ts
// tests/unit/guards.spec.ts
import { describe, it, expect, beforeEach } from 'vitest'
import { createRouter, createMemoryHistory } from 'vue-router'
import { createPinia, setActivePinia } from 'pinia'
import { installGuards } from '@/router/guards'
import { useSessionStore } from '@/stores/session'

const routes = [
  { name: 'login', path: '/login', component: { template: '<div/>' }, meta: { requiresAuth: false } },
  { name: 'home', path: '/', component: { template: '<div/>' }, meta: { requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
  { name: 'colleges', path: '/colleges', component: { template: '<div/>' }, meta: { requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
  { name: 'users', path: '/users', component: { template: '<div/>' }, meta: { requiresAuth: true, roles: ['admin', 'staff'] } },
  { name: 'forbidden', path: '/403', component: { template: '<div/>' }, meta: { requiresAuth: false } },
]

describe('router guards', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('TC-FE-01 未登录访问受保护路由跳登录', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    installGuards(router)
    await router.push('/colleges')
    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.redirect).toBe('/colleges')
  })

  it('TC-FE-02 运动员访问用户管理跳 403', async () => {
    const session = useSessionStore()
    session.setSession({ token: 'tok_****', user: { id: 4, username: 'u***01', role: 'athlete', realNameMasked: '运**' } })
    const router = createRouter({ history: createMemoryHistory(), routes })
    installGuards(router)
    await router.push('/users')
    expect(router.currentRoute.value.name).toBe('forbidden')
  })
})
```

### 6.3 Playwright 冒烟示例（`tests/e2e/smoke.spec.ts`）

```ts
// tests/e2e/smoke.spec.ts
import { test, expect } from '@playwright/test'

test('TC-FE-07 管理员登录并新增高校', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('账号').fill('admin01')
  await page.getByLabel('口令').fill('Demo@2026')
  await page.getByRole('button', { name: '登录' }).click()
  await expect(page).toHaveURL(/\/$/)
  await page.getByRole('link', { name: '高校信息管理' }).click()
  await page.getByRole('button', { name: '新增高校' }).click()
  await page.getByLabel('高校代码').fill('U004')
  await page.getByLabel('高校名称').fill('示例大学D')
  await page.getByLabel('所在地区').fill('西南')
  await page.getByRole('button', { name: '保存' }).click()
  await expect(page.getByText('U004')).toBeVisible()
})

test('TC-FE-08 运动员访问用户管理被拒', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('账号').fill('athlete01')
  await page.getByLabel('口令').fill('Demo@2026')
  await page.getByRole('button', { name: '登录' }).click()
  await page.goto('/users')
  await expect(page).toHaveURL(/\/403/)
  await expect(page.getByText('无权限访问')).toBeVisible()
})
```

---

## 7. 四态 / 可访问性 / `[LOG-FE]` 埋点 `[SE-CODING][SEC]`

### 7.1 四态实现（`StateWrapper.vue`）

```vue
<!-- src/components/common/StateWrapper.vue -->
<script setup lang="ts">
defineProps<{ loading: boolean; error: string | null; empty: boolean; forbidden?: boolean }>()
const emit = defineEmits<{ (e: 'retry'): void }>()
</script>

<template>
  <div class="state-wrapper" role="status" aria-live="polite">
    <div v-if="loading" class="state-loading" aria-busy="true">加载中…</div>
    <div v-else-if="forbidden" class="state-forbidden" role="alert">无权限访问该页面</div>
    <div v-else-if="error" class="state-error" role="alert">
      <p>{{ error }}</p>
      <button type="button" @click="emit('retry')">重试</button>
    </div>
    <div v-else-if="empty" class="state-empty">暂无数据</div>
    <slot v-else />
  </div>
</template>
```

### 7.2 可访问性清单 `[SEC]`

| 项 | 落点 | 说明 |
| --- | --- | --- |
| 语义标签 | `AppLayout` 用 `<nav>`/`<main>`/`<header>`；表格用 `<table>`/`<th scope>` | 屏幕阅读器可导航 |
| 键盘 | 菜单/弹窗/分页可 Tab 聚焦；`ConfirmDialog` Esc 关闭、focus 陷阱 | — |
| focus 可见 | `styles/base.css` 定义 `:focus-visible` 轮廓 | 对比度 ≥3:1 |
| 对比度 | 主文本 `#1f2937` on `#ffffff`；按钮 `#1d4ed8` on `#ffffff` | ≥4.5:1 |
| label | `FormField` 渲染 `<label :for>`，输入 `id` 对应 | 必填标 `aria-required` |
| 错误提示 | `aria-describedby` 关联错误文本，`role="alert"` | — |
| 表格 | `aria-label` 描述表格用途；空态 `role="status"` | — |

### 7.3 `[LOG-FE]` 埋点事件表（交 A09）

> 不采 PII；`traceId` 取自响应体或会话；日志仅 `console.info`（开发）/ 可扩展上报接口（`[待后端确认]`）。`[LOG-FE][TRACE]`

| 事件名 | 时机 | 字段 | traceId | 禁止 |
| --- | --- | --- | --- | --- |
| `page_view` | 路由 `afterEach` | `route`, `role` | ✅ | 不记 query 中的敏感值 |
| `login_success` / `login_fail` | 登录响应 | `role`, `code` | ✅ | 不记口令/账号明文 |
| `api_error` | 请求失败 | `path`, `code`, `status` | ✅ | 不记请求体/响应体 L3 |
| `route_forbidden` | 守卫越权 | `to`, `role` | ✅ | — |
| `form_validate_fail` | 提交校验失败 | `form`, `fields[]` | ✅ | 不记字段值 |
| `action_submit` | 关键写操作提交 | `action`, `targetType` | ✅ | 不记业务内容 |
| `render_error` | 错误边界捕获 | `component`, `message`（截断） | ✅ | 不记堆栈中的敏感数据 |

```ts
// src/utils/logger.ts
import { useSessionStore } from '@/stores/session'

export function logEvent(event: string, payload: Record<string, unknown> = {}): void {
  const session = useSessionStore()
  const record = { event, ts: new Date().toISOString(), traceId: session.traceId, ...payload }
  // 仅开发环境输出；生产可替换为上报接口（[待后端确认]）
  if (import.meta.env.DEV) console.info('[LOG-FE]', record)
}
```

### 7.4 错误边界（`ErrorBoundary.vue`）

```vue
<!-- src/components/common/ErrorBoundary.vue -->
<script setup lang="ts">
import { onErrorCaptured, ref } from 'vue'
import { logEvent } from '@/utils/logger'

const hasError = ref(false)
onErrorCaptured((err) => {
  hasError.value = true
  logEvent('render_error', { message: String(err).slice(0, 200) })
  return false
})
</script>

<template>
  <div v-if="hasError" role="alert" class="error-boundary">
    <p>页面渲染异常，请刷新重试。</p>
    <button type="button" @click="() => location.reload()">刷新</button>
  </div>
  <slot v-else />
</template>
```

---

## 8. 可运行骨架 `[SE-CODING][STACK]`

### 8.1 `package.json`

```json
{
  "name": "pingpong-league-frontend",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "vue-tsc --noEmit && vite build",
    "preview": "vite preview",
    "test:unit": "vitest run",
    "test:e2e": "playwright test"
  },
  "dependencies": {
    "pinia": "^2.2.0",
    "vue": "^3.5.0",
    "vue-router": "^4.4.0"
  },
  "devDependencies": {
    "@playwright/test": "^1.47.0",
    "@vitejs/plugin-vue": "^5.1.0",
    "@vue/test-utils": "^2.4.6",
    "jsdom": "^25.0.0",
    "typescript": "^5.5.0",
    "vite": "^5.4.0",
    "vitest": "^2.0.0",
    "vue-tsc": "^2.1.0"
  }
}
```

> 依赖说明：`@playwright/test`、`vitest`、`@vue/test-utils`、`jsdom` 为第 6 节明确要求的测试工具（Vitest + Playwright），非新增框架；无 UI 库、无 axios。`[STACK]`

### 8.2 `vite.config.ts`

```ts
// vite.config.ts
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8080', changeOrigin: true },
    },
  },
  build: { outDir: 'dist', sourcemap: false },
})
```

### 8.3 `src/main.ts`

```ts
// src/main.ts
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { vPermission } from './directives/permission'
import './styles/base.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.directive('permission', vPermission)
app.mount('#app')
```

### 8.4 `src/router/index.ts`

```ts
// src/router/index.ts
import { createRouter, createWebHistory, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { installGuards } from './guards'

const routes: RouteRecordRaw[] = [
  { name: 'login', path: '/login', component: () => import('@/views/LoginView.vue'), meta: { title: '登录', requiresAuth: false } },
  {
    path: '/',
    component: () => import('@/components/layout/AppLayout.vue'),
    meta: { requiresAuth: true },
    children: [
      { name: 'home', path: '', component: () => import('@/views/HomeView.vue'), meta: { title: '工作台', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
      { name: 'colleges', path: 'colleges', component: () => import('@/views/CollegeListView.vue'), meta: { title: '高校信息管理', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
      { name: 'users', path: 'users', component: () => import('@/views/UserListView.vue'), meta: { title: '参赛人员管理', requiresAuth: true, roles: ['admin', 'staff'] } },
      { name: 'events', path: 'events', component: () => import('@/views/EventListView.vue'), meta: { title: '赛事管理', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
      { name: 'registrations', path: 'registrations', component: () => import('@/views/RegistrationListView.vue'), meta: { title: '报名管理', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
      { name: 'results', path: 'results', component: () => import('@/views/ResultListView.vue'), meta: { title: '比赛成绩管理', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
      { name: 'point-rules', path: 'point-rules', component: () => import('@/views/PointRuleView.vue'), meta: { title: '积分规则配置', requiresAuth: true, roles: ['admin'] } },
      { name: 'rankings', path`rankings`, component: () => import('@/views/RankingListView.vue'), meta: { title: '积分排名榜', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
      { name: 'announcements-manage', path: 'announcements/manage', component: () => import('@/views/AnnouncementManageView.vue'), meta: { title: '公告管理', requiresAuth: true, roles: ['admin'] } },
      { name: 'announcements', path: 'announcements', component: () => import('@/views/AnnouncementListView.vue'), meta: { title: '公告列表', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
      { name: 'statistics', path: 'statistics', component: () => import('@/views/StatisticsView.vue'), meta: { title: '数据统计', requiresAuth: true, roles: ['admin', 'staff'] } },
      { name: 'audit-logs', path: 'audit-logs', component: () => import('@/views/AuditLogView.vue'), meta: { title: '审计日志', requiresAuth: true, roles: ['admin'] } },
      { name: 'profile', path: 'profile', component: () => import('@/views/ProfileView.vue'), meta: { title: '个人中心', requiresAuth: true, roles: ['admin', 'staff', 'athlete'] } },
    ],
  },
  { name: 'forbidden', path: '/403', component: () => import('@/views/ForbiddenView.vue'), meta: { title: '无权限', requiresAuth: false } },
  { name: 'not-found', path: '/:pathMatch(.*)*', component: () => import('@/views/NotFoundView.vue'), meta: { title: '页面不存在', requiresAuth: false } },
]

const history = import.meta.env.VITE_ROUTER_MODE === 'hash' ? createWebHashHistory() : createWebHistory()

const router = createRouter({ history, routes })
installGuards(router)

export default router
```

### 8.5 `src/stores/session.ts`

```ts
// src/stores/session.ts
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export interface SessionUser {
  id: number
  username: string
  role: 'admin' | 'staff' | 'athlete'
  realNameMasked: string
  collegeId?: number
}

export const useSessionStore = defineStore('session', () => {
  // 令牌仅存内存，刷新即失效（[SEC] 禁止 localStorage 存令牌）
  const token = ref<string | null>(null)
  const user = ref<SessionUser | null>(null)
  const traceId = ref<string>('')

  const isAuthenticated = computed(() => Boolean(token.value && user.value))
  const role = computed(() => user.value?.role ?? '')

  function setSession(payload: { token: string; user: SessionUser; traceId?: string }): void {
    token.value = payload.token
    user.value = payload.user
    traceId.value = payload.traceId ?? ''
  }

  function clear(): void {
    token.value = null
    user.value = null
    traceId.value = ''
  }

  return { token, user, traceId, isAuthenticated, role, setSession, clear }
})
```

### 8.6 `src/stores/ui.ts` 与 `src/stores/form.ts`

```ts
// src/stores/ui.ts
import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useUiStore = defineStore('ui', () => {
  const sidebarCollapsed = ref(false)
  const toast = ref<{ type: 'success' | 'error' | 'info'; message: string } | null>(null)

  function showToast(type: 'success' | 'error' | 'info', message: string): void {
    toast.value = { type, message }
    window.setTimeout(() => { toast.value = null }, 3000)
  }

  return { sidebarCollapsed, toast, showToast }
})
```

```ts
// src/stores/form.ts
import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useFormStore = defineStore('form', () => {
  const errors = ref<Record<string, string>>({})
  const submitting = ref(false)

  function setErrors(next: Record<string, string>): void { errors.value = next }
  function clearErrors(): void { errors.value = {} }
  function setSubmitting(v: boolean): void { submitting.value = v }

  return { errors, submitting, setErrors, clearErrors, setSubmitting }
})
```

### 8.7 `src/api/auth.ts`（其余 API 模块同构，按第 4 节路径）

```ts
// src/api/auth.ts
import { http } from './http'
import type { SessionUser } from '@/stores/session'

export interface LoginPayload { username: string; password: string }
export interface LoginResult { token: string; user: SessionUser; traceId?: string }

export const authApi = {
  login: (payload: LoginPayload) => http.post<LoginResult>('/api/auth/login', payload),
  logout: () => http.post<void>('/api/auth/logout'),
  me: () => http.get<SessionUser>('/api/auth/me'),
}
```

```ts
// src/api/colleges.ts
import { http } from './http'

export interface College { id: number; code: string; name: string; region: string; status: 'active' | 'inactive' }
export interface PageResult<T> { list: T[]; total: number; page: number; pageSize: number }

export const collegeApi = {
  list: (query: { page: number; pageSize: number; name?: string; region?: string; status?: string }) =>
    http.get<PageResult<College>>('/api/colleges', query),
  create: (body: Omit<College, 'id'>) => http.post<College>('/api/colleges', body, crypto.randomUUID()),
  update: (id: number, body: Partial<Omit<College, 'id'>>) => http.put<College>(`/api/colleges/${id}`, body),
  remove: (id: number) => http.delete<void>(`/api/colleges/${id}`),
}
```

### 8.8 `src/App.vue` 与 `AppLayout.vue`

```vue
<!-- src/App.vue -->
<script setup lang="ts">
import ErrorBoundary from '@/components/common/ErrorBoundary.vue'
</script>

<template>
  <ErrorBoundary>
    <RouterView />
  </ErrorBoundary>
</template>
```

```vue
<!-- src/components/layout/AppLayout.vue -->
<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import AppSidebar from './AppSidebar.vue'
import AppHeader from './AppHeader.vue'
import { useSessionStore } from '@/stores/session'

const session = useSessionStore()
const router = useRouter()
const isLogin = computed(() => !session.isAuthenticated)
if (isLogin.value) router.replace({ name: 'login' })
</script>

<template>
  <div class="app-layout">
    <AppSidebar />
    <div class="app-main">
      <AppHeader />
      <main class="app-content">
        <RouterView />
      </main>
    </div>
  </div>
</template>
```

```vue
<!-- src/components/layout/AppSidebar.vue -->
<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useSessionStore } from '@/stores/session'

const router = useRouter()
const session = useSessionStore()

/** 菜单由路由表 meta.roles 生成，与第 1.2 节矩阵一致 */
const menus = computed(() =>
  router.getRoutes()
    .filter((r) => r.meta?.requiresAuth && Array.isArray(r.meta?.roles) && (r.meta.roles as string[]).includes(session.role))
    .map((r) => ({ name: r.name as string, path: r.path, title: (r.meta?.title as string) ?? r.name }))
)
</script>

<template>
  <nav class="app-sidebar" aria-label="主导航">
    <ul>
      <li v-for="m in menus" :key="m.name">
        <RouterLink :to="m.path">{{ m.title }}</RouterLink>
      </li>
    </ul>
  </nav>
</template>
```

### 8.9 最小闭环页面示例（`CollegeListView.vue`）

```vue
<!-- src/views/CollegeListView.vue -->
<script setup lang="ts">
import { ref, watch } from 'vue'
import { collegeApi, type College } from '@/api/colleges'
import { useListQuery } from '@/composables/useListQuery'
import { useSessionStore } from '@/stores/session'
import { useUiStore } from '@/stores/ui'
import { hasPermission } from '@/directives/permission'
import { required, maxLen, RE } from '@/utils/validators'
import DataTable from '@/components/common/DataTable.vue'
import PaginationBar from '@/components/common/PaginationBar.vue'
import StateWrapper from '@/components/common/StateWrapper.vue'
import FormField from '@/components/common/FormField.vue'

const session = useSessionStore()
const ui = useUiStore()
const { query, update } = useListQuery({ page: 1, pageSize: 10, name: '', region: '' })

const rows = ref<College[]>([])
const total = ref(0)
const loading = ref(false)
const error = ref<string | null>(null)
const showForm = ref(false)
const form = ref({ code: '', name: '', region: '', status: 'active' as College['status'] })
const formErrors = ref<Record<string, string>>({})

const canWrite = hasPermission(session.role, 'college:write')

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    const res = await collegeApi.list({ page: query.value.page, pageSize: query.value.pageSize, name: query.value.name as string, region: query.value.region as string })
    rows.value = res.list
    total.value = res.total
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

watch(query, load, { immediate: true })

function validate(): boolean {
  const errs: Record<string, string> = {}
  const codeErr = required(form.value.code) ?? maxLen(form.value.code, 32) ?? (RE.code.test(form.value.code) ? null : '仅允许字母、数字、下划线、短横线')
  if (codeErr) errs.code = codeErr
  const nameErr = required(form.value.name) ?? maxLen(form.value.name, 100)
  if (nameErr) errs.name = nameErr
  const regionErr = required(form.value.region) ?? maxLen(form.value.region, 64)
  if (regionErr) errs.region = regionErr
  formErrors.value = errs
  return Object.keys(errs).length === 0
}

async function submit(): Promise<void> {
  if (!validate()) return
  try {
    await collegeApi.create(form.value)
    ui.showToast('success', '新增成功')
    showForm.value = false
    form.value = { code: '', name: '', region: '', status: 'active' }
    await load()
  } catch (e) {
    const err = e as { code?: number; message: string }
    if (err.code === 40901) formErrors.value = { code: err.message }
    else ui.showToast('error', err.message)
  }
}
</script>

<template>
  <section>
    <h1>高校信息管理</h1>
    <form class="filters" @submit.prevent="update({ page: 1, name: (($event.target as HTMLFormElement).elements.namedItem('name') as HTMLInputElement).value })">
      <FormField label="高校名称" for="filter-name"><input id="filter-name" name="name" /></FormField>
      <button type="submit">查询</button>
      <button v-if="canWrite" type="button" @click="showForm = true">新增高校</button>
    </form>

    <StateWrapper :loading="loading" :error="error" :empty="rows.length === 0" @retry="load">
      <DataTable
        :columns="[
          { key: 'code', label: '高校代码' },
          { key: 'name', label: '高校名称' },
          { key: 'region', label: '所在地区' },
          { key: 'status', label: '状态' },
        ]"
        :rows="rows"
        row-key="id"
      />
      <PaginationBar :page="query.page" :page-size="query.pageSize" :total="total" @update:page="(p) => update({ page: p })" @update:page-size="(s) => update({ pageSize: s, page: 1 })" />
    </StateWrapper>

    <div v-if="showForm" role="dialog" aria-modal="true" aria-label="新增高校">
      <FormField label="高校代码" for="code" :error="formErrors.code" required>
        <input id="code" v-model="form.code" aria-required="true" />
      </FormField>
      <FormField label="高校名称" for="name" :error="formErrors.name" required>
        <input id="name" v-model="form.name" aria-required="true" />
      </FormField>
      <FormField label="所在地区" for="region" :error="formErrors.region" required>
        <input id="region" v-model="form.region" aria-required="true" />
      </FormField>
      <button type="button" @click="submit">保存</button>
      <button type="button" @click="showForm = false">取消</button>
    </div>
  </section>
</template>
```

### 8.10 运行与构建说明

| 步骤 | 命令 | 说明 |
| --- | --- | --- |
| 安装依赖 | `cd frontend && npm install` | 仅声明依赖 |
| 开发 | `npm run dev` | 监听 `127.0.0.1:5173`，`/api` 代理到 `127.0.0.1:8080` |
| 构建 | `npm run build` | 产物 `frontend/dist/`，由后端静态托管或 `npm run preview` |
| 单元测试 | `npm run test:unit` | Vitest（jsdom） |
| E2E 冒烟 | `npm run test:e2e` | Playwright，需先启动前后端 |
| 最小闭环 | 登录 → 打开高校信息管理 → 调 `GET /api/colleges` | 验证 `/api` 连通与四态 |

> 后端 SPA fallback：`/api/**` 走接口，其余路径回退 `index.html`（`[待后端确认]`，A07 实现）；若未提供则设 `VITE_ROUTER_MODE=hash`。`[STACK]`

---

## 9. 评分点与门禁落点 `[TRACE]`

| 代码 | 落点 | 证据 |
| --- | --- | --- |
| `SE-HLD` | 第 1 节页面地图、第 2 节路由/RBAC、第 3 节组件树/状态 | 页面清单、路由表、组件契约 |
| `SE-CODING` | 第 4 节 API-REQ、第 5 节校验、第 7 节四态/可访问性、第 8 节骨架 | 代码块、校验表 |
| `SE-TEST` | 第 6 节 TC-FE-01~08（Vitest + Playwright） | Given/When/Then + 测试代码 |
| `STACK` | 第 0 节裁决、第 8.1 依赖、第 8.2 Vite 配置 | 仅 Vue 3 + Vite + Pinia + Vue Router + 声明测试工具 |
| `TRACE` | 第 4 节全部 `[待后端确认]`、第 7.3 `[LOG-FE]` 带 traceId、第 10 节映射 | API-ID、事件表 |
| `SEC` | 第 0 节令牌内存存储、第 2.3 按钮权限、第 5 节 PII 校验、第 7.2 可访问性 | 无密钥、掩码渲染、越权 403 |

---

## 10. 上游 ID → 本阶段 ID 映射 `[TRACE]`

| 上游 ID | 本阶段 ID | 说明 |
| --- | --- | --- |
| A02 REQ-01/17/22 | PAGE-01/02/14、API-01~03 | 登录/退出/首页 |
| A02 REQ-02/20 | ROUTE 守卫、`v-permission`、PAGE-15 | RBAC 与越权 |
| A02 REQ-03/16 | PAGE-03、API-09~13、TC-FE-04/07 | 高校管理 |
| A02 REQ-04 | PAGE-04、API-04~08 | 用户管理 |
| A02 REQ-05 | PAGE-05、API-14~18 | 赛事管理 |
| A02 REQ-06 | PAGE-06、API-19~21 | 报名管理 |
| A02 REQ-07/08 | PAGE-07、API-22~25、TC-FE-03 | 成绩管理 |
| A02 REQ-09/10/11 | PAGE-08/09、API-26~30 | 积分规则与排名 |
| A02 REQ-12/18 | PAGE-10/11、API-31~35 | 公告 |
| A02 REQ-13/19 | PAGE-12、API-36 | 统计 |
| A02 REQ-14 | PAGE-13、API-37 | 审计 |
| A04 D1 UC-01~17 | 第 1.1 节页面「对应 REQ/UC」列 | 用例→页面 |
| A04 D2 M1~M5 | 第 1.1 节模块覆盖 | 模块→页面 |
| A04 D4 顺序图 | 第 4.9 `http.ts`、第 8.9 提交流程 | 交互时序 |
| A05 表/字段/枚举 | 第 5 节校验表、第 4 节字段 | 类型/枚举/约束 |
| A01 MASK-01~10 | 第 0 节掩码口径、TC-FE-06 | 掩码展示 |
| A01 RULE-01~10 | 第 2.3、第 5、第 7 节 | 安全落点 |

---

## 11. 交接摘要

**关键结论**
1. **页面与路由闭环**：16 个页面覆盖 5 模块 + 登录/个人中心 + 403/404；路由表 `meta.roles` 驱动菜单与守卫，未登录→登录、越权→403、按钮级权限 `v-permission` 仅 UI 裁剪、后端二次校验。`[SE-HLD][SEC]`
2. **API 需求可定稿**：37 条 `API-01~37` 覆盖 7 实体 + 登录/审计/统计，全部标 `[待后端确认]`，统一 `{code,message,data,traceId}`，含分页/排序/幂等键/角色/错误码，A07 可直接出 `DIFF-API`。`[TRACE]`
3. **校验对齐 A05**：第 5 节逐字段对齐 A05 类型/必填/唯一/枚举/外键/CHECK（含胜负与比分一致、时间先后、PII 检测），前端不复制后端规则。`[SE-CODING]`
4. **TDD 与四态/可访问性/埋点落地**：TC-FE-01~08（Vitest + Playwright）先失败后通过；四态由 `StateWrapper` 统一；可访问性含语义标签/键盘/focus/label/aria；`[LOG-FE]` 事件带 traceId、不采 PII。`[SE-TEST][LOG-FE]`
5. **骨架可运行**：`npm install && npm run dev` 开发、`npm run build` 构建；仅 Vue 3 + Vite + Pinia + Vue Router + 声明测试工具；令牌仅存内存、无密钥/PII。`[STACK][SEC]`

**交给下游的 ID/产物清单**
- 给 **A07 后端开发**：`API-01~37`（第 4 节，全部 `[待后端确认]`）、统一响应与错误码、字段/枚举/幂等键、SPA fallback 需求（`VITE_ROUTER_MODE`）。
- 给 **A08 版本管理**：前端工程配置（`package.json`/`vite.config.ts`）、目录结构、功能清单（PAGE-01~16）。
- 给 **A09 日志规范**：`[LOG-FE]` 事件表（第 7.3 节）、`logger.ts`、错误边界上报字段、traceId 传递。
- 给 **A10 安全质量**：令牌内存存储、`v-permission`、越权 403、PII 校验、掩码渲染、可访问性清单（第 2.3/5/7 节）。
- 给 **A11 文档对齐**：页面地图（第 1 节）、路由表（第 2 节）、API 清单（第 4 节）、运行说明（第 8.10 节）、测试用例（第 6 节）。
- 给 **A12 变更感知**：页面/路由/API 契约基线（第 1/2/4 节）。

**待确认假设**
| 假设 ID | 内容 | 确认人 | 影响 |
| --- | --- | --- | --- |
| ASM-A06-01 | 路由 history 模式需后端 SPA fallback；否则切 hash（`VITE_ROUTER_MODE`） | A07 / STK-01 | 影响路由模式与部署 |
| ASM-A06-02 | 会话令牌仅存内存，刷新需重新登录（不持久化） | STK-01 / STK-04 | 影响登录体验与安全 |
| ASM-A06-03 | 前端开发端口 5173、后端 8080、`/api` 代理 | A07 | 影响本地联调 |
| ASM-A06-04 | 评阅教师不建业务账号，仅只读验收（承接 A02 ASM-13） | STK-04 | 影响角色与菜单 |
| ASM-A06-05 | 导出功能（REQ-15）本期前端仅保留入口占位，待 A07 定稿后接入 | A07 / STK-01 | 影响 PAGE-12 范围 |
| ASM-A06-06 | 埋点上报接口 `[待后端确认]`，当前仅开发环境 `console.info` | A09 / A07 | 影响日志采集 |

**待确认项**：Q-A06-01 路由模式（history/hash）；Q-A06-02 令牌持久化策略；Q-A06-03 导出入口是否本期实现；Q-A06-04 埋点上报接口；Q-A06-05 后端 SPA fallback 实现方式（确认人见上表）。