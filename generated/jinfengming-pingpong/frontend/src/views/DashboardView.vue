<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, fmtDate, fmtTime, EVENT_STATUS, errMsg } from '../api'
import { auth, isAdmin, isStaff, role } from '../store'

const router = useRouter()
const loading = ref(true)
const error = ref('')
const summary = ref<any>({})
const events = ref<any[]>([])
const announcements = ref<any[]>([])

const heroTitle = computed(() => {
  if (!auth.token) return '把赛程、成绩与排名，收进一张球台。'
  if (isAdmin.value) return '赛事的每一环，都在你的台面上。'
  if (isStaff.value) return '把每一场比赛，安排得明明白白。'
  return '上场之前，先看清赛程与积分。'
})
const heroDesc = computed(() => {
  if (isAdmin.value) return '管理高校、用户与积分规则，发布公告并从审计日志回溯每一步关键操作。'
  if (isStaff.value) return '创建并推进赛事，确认报名、录入成绩并重算积分榜，让赛程按部就班。'
  if (role.value === 'athlete') return '查看公开赛事、报名参赛，关注自己的积分与排名；报名后等待工作人员确认。'
  return '面向高校的乒乓球赛事管理系统：从高校与参赛人员档案、赛事发布与报名，到成绩录入、积分排名和赛事公告，一条链路走完。'
})

const stats = computed(() => [
  { label: '参赛人数', value: summary.value.participantCount ?? '—', hint: '已确认报名的运动员', accent: false },
  { label: '赛事总数', value: summary.value.eventCount ?? '—', hint: '全部状态的赛事', accent: false },
  { label: '合作高校', value: summary.value.collegeCount ?? '—', hint: '已建档高校', accent: false },
  { label: '比赛场次', value: summary.value.matchCount ?? '—', hint: '已录入成绩', accent: true },
  { label: '胜场', value: summary.value.winCount ?? '—', hint: '含弃权胜', accent: false },
  { label: '负场', value: summary.value.loseCount ?? '—', hint: '含弃权负', accent: false },
])

const openEvents = computed(() => events.value.filter((e) => e.status === 'open' || e.status === 'ongoing'))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [s, ev, ann] = await Promise.all([
      api<any>('/statistics/summary').catch(() => ({})),
      api<any>('/events', { query: { page: 1, pageSize: 5, sort: 'startTime', order: 'desc' } }),
      api<any>('/announcements', { query: { page: 1, pageSize: 4 } }).catch(() => ({ list: [] })),
    ])
    summary.value = s || {}
    events.value = ev?.list || []
    announcements.value = ann?.list || []
  } catch (e) {
    error.value = errMsg(e)
  } finally {
    loading.value = false
  }
}

function statusPill(s: string) {
  return s === 'open' ? 'ok' : s === 'ongoing' ? 'accent' : s === 'finished' ? 'info' : 'warn'
}
function goEvents() { router.push('/events') }
function goRegister() { router.push('/events') }
onMounted(load)
</script>

<template>
  <div>
    <section class="hero">
      <div class="kicker">PINGPONG LEAGUE · 高校乒乓球赛事管理系统</div>
      <h1>{{ heroTitle }}</h1>
      <p>{{ heroDesc }}</p>
      <div class="actions">
        <button class="btn accent" @click="goEvents">查看赛事 →</button>
        <button v-if="isStaff" class="btn" @click="router.push('/events')">＋ 发布赛事</button>
        <button v-if="role === 'athlete'" class="btn" @click="goRegister">去报名</button>
        <button v-if="!auth.token" class="btn" @click="router.push('/login')">登录 / 体验账号</button>
        <button v-if="isAdmin" class="btn" @click="router.push('/statistics')">数据统计</button>
      </div>
      <div class="hero-note">
        <span>●</span>
        <span>当前共 {{ events.length ? (summary.eventCount ?? events.length) : (summary.eventCount ?? 0) }} 场赛事 · 报名中 / 进行中 {{ openEvents.length }} 场 · 数据来自本地 MySQL</span>
      </div>
    </section>

    <div v-if="error" class="notice" style="margin-top: 16px; background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>

    <div class="stat-grid">
      <div class="stat" v-for="s in stats" :key="s.label" :class="{ accent: s.accent }">
        <div class="label">{{ s.label }}</div>
        <div class="value">{{ loading ? '…' : s.value }}</div>
        <div class="hint">{{ s.hint }}</div>
      </div>
    </div>

    <div class="grid-2">
      <section class="card pad">
        <div class="section-head">
          <div>
            <div class="eyebrow">EVENTS · 近期赛事</div>
            <div class="card-title" style="margin-top: 4px">球台已经摆好</div>
          </div>
          <div class="right"><button class="btn sm" @click="goEvents">全部赛事 →</button></div>
        </div>
        <div v-if="loading" class="loading">正在加载赛事…</div>
        <div v-else-if="!events.length" class="empty"><b>还没有赛事</b>工作人员登录后可以创建第一场赛事。</div>
        <div v-else class="list-plain">
          <div v-for="(e, i) in events" :key="e.id" class="list-row">
            <div class="idx">{{ String(i + 1).padStart(2, '0') }}</div>
            <div class="body">
              <div class="t">{{ e.name }}</div>
              <div class="d">{{ e.collegeName || '未指定高校' }} · {{ fmtDate(e.startTime) }} 至 {{ fmtDate(e.endTime) }} · {{ e.location || '地点待定' }}</div>
            </div>
            <div class="meta" style="display: flex; flex-direction: column; align-items: flex-end; gap: 6px">
              <span class="pill" :class="statusPill(e.status)">{{ EVENT_STATUS[e.status] || e.status }}</span>
              <button class="btn sm ghost" @click="router.push(`/events?focus=${e.id}`)">查看</button>
            </div>
          </div>
        </div>
      </section>

      <div style="display: flex; flex-direction: column; gap: 16px">
        <section class="card pad">
          <div class="section-head">
            <div>
              <div class="eyebrow">QUICK ACCESS · 快捷入口</div>
              <div class="card-title" style="margin-top: 4px">接下来做什么</div>
            </div>
          </div>
          <div class="quick-grid">
            <router-link to="/events" class="quick"><span class="q-ico">赛</span><span><b>赛事管理</b><small>发布、推进、查看赛事</small></span></router-link>
            <router-link to="/registrations" class="quick"><span class="q-ico">报</span><span><b>报名管理</b><small>报名与确认状态</small></span></router-link>
            <router-link to="/results" class="quick"><span class="q-ico">绩</span><span><b>比赛成绩</b><small>录入比分与胜负</small></span></router-link>
            <router-link to="/rankings" class="quick"><span class="q-ico">榜</span><span><b>积分排名</b><small>按赛事重算榜单</small></span></router-link>
            <router-link to="/colleges" class="quick"><span class="q-ico">校</span><span><b>高校信息</b><small>参赛高校档案</small></span></router-link>
            <router-link to="/statistics" class="quick"><span class="q-ico">数</span><span><b>数据统计</b><small>参赛与胜负概览</small></span></router-link>
          </div>
        </section>

        <section class="card pad">
          <div class="section-head">
            <div>
              <div class="eyebrow">NOTICE BOARD · 赛事公告</div>
              <div class="card-title" style="margin-top: 4px">最新公告</div>
            </div>
            <div class="right"><button class="btn sm" @click="router.push('/announcements')">全部 →</button></div>
          </div>
          <div v-if="!announcements.length" class="empty" style="padding: 18px 8px">暂无已发布公告。</div>
          <div v-else class="list-plain">
            <div v-for="a in announcements" :key="a.id" class="list-row" style="padding: 10px 0">
              <div class="body">
                <div class="t" style="font-size: 13px">{{ a.title }}</div>
                <div class="d">{{ a.eventName || '综合公告' }} · {{ fmtTime(a.publishedAt || a.createdAt) }}</div>
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>

    <div class="notice info" style="margin-top: 16px">
      <span>ⓘ</span>
      <span>当前为本地演示环境：种子账号口令均为 <b class="mono">Demo@2026</b>；公开页面（赛事、排名、公告、高校、统计）未登录也可浏览，成绩录入、报名确认、积分重算、公告发布、用户管理需登录且按角色授权。</span>
    </div>
  </div>
</template>
