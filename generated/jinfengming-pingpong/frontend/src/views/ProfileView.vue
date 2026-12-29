<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { ROLE_LABEL } from '../api'
import { auth, logout, role } from '../store'

const router = useRouter()
const u = computed(() => auth.user || {})
const roleText = computed(() => ROLE_LABEL[role.value] || '访客')
const abilities = computed(() => {
  if (role.value === 'admin') return ['管理用户、高校与积分规则', '发布/归档赛事公告', '查看审计日志', '创建赛事、确认报名、录入成绩、重算积分']
  if (role.value === 'staff') return ['创建赛事并按状态机推进', '确认 / 取消报名', '录入与删除比赛成绩', '重算积分榜']
  return ['浏览公开赛事、公告、排名与统计', '在「报名中」的赛事报名（等待确认）', '查看本人报名状态与积分排名']
})

async function doLogout() {
  await logout()
  router.push('/login')
}
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">ACCOUNT · 个人中心</div>
        <h1 class="page-title">个人中心</h1>
        <p class="page-desc">查看当前账号身份与权限；个人敏感信息仅以掩码展示。如需修改口令，请联系管理员在「用户管理」中重置。</p>
      </div>
      <div class="page-actions"><button class="btn danger" @click="doLogout">退出登录</button></div>
    </div>

    <div class="grid-2">
      <section class="card pad">
        <div style="display: flex; align-items: center; gap: 16px">
          <div class="avatar accent" style="width: 58px; height: 58px; font-size: 24px; font-family: var(--serif)">{{ (u.username || '访').slice(0, 1).toUpperCase() }}</div>
          <div>
            <div style="font-family: var(--serif); font-size: 28px; line-height: 1.2">{{ u.realNameMasked || u.username || '未登录' }}</div>
            <div class="small muted" style="margin-top: 4px">@{{ u.username || 'guest' }} · <span class="pill accent" style="margin-left: 2px">{{ roleText }}</span></div>
          </div>
        </div>
        <div class="divider"></div>
        <div class="kv">
          <dt>用户 ID</dt><dd class="mono">{{ u.id ?? '—' }}</dd>
          <dt>用户名</dt><dd class="mono">{{ u.username || '—' }}</dd>
          <dt>角色</dt><dd>{{ roleText }}</dd>
          <dt>所属高校</dt><dd>{{ u.collegeName || (u.collegeId ? '高校 #' + u.collegeId : '—') }}</dd>
          <dt>姓名（掩码）</dt><dd>{{ u.realNameMasked || '—' }}</dd>
          <dt>手机号（掩码）</dt><dd>{{ u.phoneMasked || '未登记' }}</dd>
          <dt>邮箱（掩码）</dt><dd>{{ u.emailMasked || '未登记' }}</dd>
          <dt>学号（掩码）</dt><dd>{{ u.studentNoMasked || '未登记' }}</dd>
          <dt>账号状态</dt><dd><span class="pill" :class="u.status === 'banned' ? 'err' : 'ok'">{{ u.status === 'banned' ? '已停用' : '正常' }}</span></dd>
        </div>
      </section>

      <div style="display: flex; flex-direction: column; gap: 16px">
        <section class="card pad">
          <div class="eyebrow">PERMISSIONS · 当前角色可做的事</div>
          <div class="card-title" style="margin-top: 4px; font-size: 20px">{{ roleText }}</div>
          <div class="list-plain" style="margin-top: 8px">
            <div v-for="(a, i) in abilities" :key="a" class="list-row" style="padding: 9px 0">
              <div class="idx">{{ String(i + 1).padStart(2, '0') }}</div>
              <div class="body"><div class="t" style="font-weight: 500">{{ a }}</div></div>
            </div>
          </div>
        </section>

        <section class="card pad">
          <div class="eyebrow">PRIVACY · 隐私与安全</div>
          <div class="card-title" style="margin-top: 4px; font-size: 20px">系统如何保护你的信息</div>
          <div class="notice" style="margin-top: 10px; display: block; line-height: 1.9">
            <div>· 姓名、手机号、邮箱、学号仅保存掩码与哈希，接口不回显明文；口令使用 BCrypt 摘要，不回显、不写日志。</div>
            <div>· 登录态使用服务端会话令牌，退出后立即失效；停用账号会使其全部会话失效。</div>
            <div>· 写操作按角色校验：管理员可管理用户/公告/规则；工作人员可管赛事/报名/成绩/排名；运动员仅能报名并查看本人信息。</div>
            <div>· 关键操作（登录、用户、赛事、报名、成绩、公告、规则、重算）均写入审计日志，仅管理员可查。</div>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>
