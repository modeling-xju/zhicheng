<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errMsg, fmtTime, EVENT_STATUS, uid } from '../api'
import { auth, isStaff, toast, toastError } from '../store'

const route = useRoute()
const router = useRouter()
const events = ref<any[]>([])
const eventId = ref<any>('')
const rows = ref<any[]>([])
const activeRule = ref<any>(null)
const loading = ref(false)
const calculating = ref(false)
const error = ref('')
const calculatedAt = ref('')
const ruleVersion = ref('')

const selectedEvent = computed(() => events.value.find((e) => String(e.id) === String(eventId.value)) || null)
const canCalc = computed(() => isStaff.value && selectedEvent.value && ['ongoing', 'finished'].includes(selectedEvent.value.status))
const myId = computed(() => auth.user?.id)
const champion = computed(() => rows.value[0] || null)

function medalClass(rank: number) { return rank === 1 ? 'g1' : rank === 2 ? 'g2' : rank === 3 ? 'g3' : '' }
function rowsOf(res: any): any[] { return Array.isArray(res) ? res : (res?.list || []) }
function statusPill(s: string) { return s === 'open' ? 'ok' : s === 'ongoing' ? 'accent' : s === 'finished' ? 'info' : 'warn' }

async function loadEvents() {
  try {
    const res = await api<any>('/events', { query: { page: 1, pageSize: 100, sort: 'startTime', order: 'desc' } })
    events.value = res?.list || []
    const q = route.query.eventId
    if (q && events.value.some((e) => String(e.id) === String(q))) eventId.value = String(q)
    else if (!eventId.value && events.value.length) {
      // 默认优先展示已有榜单的赛事（先看进行中/已结束，再回退到首个有榜单的赛事）
      let chosen: any = events.value.find((e) => ['ongoing', 'finished'].includes(e.status))?.id
      if (!chosen) {
        for (const e of events.value) {
          const rows = await api<any>('/rankings', { query: { eventId: e.id } }).catch(() => [])
          if (rowsOf(rows).length) { chosen = e.id; break }
        }
      }
      eventId.value = String(chosen ?? events.value[0].id)
    }
  } catch (e) { error.value = errMsg(e) }
}
async function load() {
  if (!eventId.value) { rows.value = []; return }
  loading.value = true; error.value = ''
  try {
    const data = await api<any>('/rankings', { query: { eventId: eventId.value } })
    rows.value = rowsOf(data)
    if (rows.value.length) { calculatedAt.value = rows.value[0].updatedAt || ''; ruleVersion.value = String(rows.value[0].ruleVersion || '') }
    else { calculatedAt.value = ''; ruleVersion.value = '' }
    if (isStaff.value) activeRule.value = await api<any>('/point-rules/active').catch(() => null)
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function onEventChange() { load() }
async function calculate() {
  if (!selectedEvent.value) return
  calculating.value = true
  try {
    const res = await api<any>('/rankings/calculate', { method: 'POST', headers: { 'Idempotency-Key': uid() }, body: { eventId: Number(eventId.value) } })
    toast(`积分榜已重算：${res?.count ?? '—'} 人 · 规则 v${res?.ruleVersion ?? '—'}`)
    await load()
  } catch (e) { toastError(e) } finally { calculating.value = false }
}
function goLogin() { router.push({ path: '/login', query: { redirect: route.fullPath } }) }
watch(eventId, () => load())
onMounted(async () => { await loadEvents(); await load() })
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">RANKINGS · 积分排名</div>
        <h1 class="page-title">积分排名</h1>
        <p class="page-desc">按现行积分规则重算赛事榜单：胜、负、弃权分别计分，同分按胜场、净胜局与报名编号排序。榜单可公开查看；重算需工作人员或管理员登录。</p>
      </div>
      <div class="page-actions">
        <select v-model="eventId" class="input" style="min-width: 270px" @change="onEventChange">
          <option value="" disabled>选择赛事</option>
          <option v-for="e in events" :key="e.id" :value="String(e.id)">{{ e.name }}（{{ EVENT_STATUS[e.status] }}）</option>
        </select>
        <button v-if="isStaff" class="btn accent" :disabled="calculating || !canCalc" @click="calculate">{{ calculating ? '重算中…' : '↻ 重算积分榜' }}</button>
      </div>
    </div>

    <div class="card pad" style="margin-bottom: 16px">
      <div class="section-head" style="margin-bottom: 0">
        <div>
          <div class="eyebrow">CURRENT STANDINGS · 当前榜单</div>
          <div class="card-title" style="margin-top: 4px">{{ selectedEvent?.name || '请选择赛事' }}</div>
          <div class="card-sub" v-if="selectedEvent">{{ selectedEvent.collegeName || '—' }} · {{ EVENT_STATUS[selectedEvent.status] }} · {{ rows.length }} 名选手</div>
        </div>
        <div class="right" style="gap: 8px; flex-wrap: wrap">
          <span v-if="activeRule" class="pill info">现行规则 {{ activeRule.version }}：胜 +{{ activeRule.winPoints }} / 负 {{ activeRule.losePoints }} / 弃权 {{ activeRule.walkoverPoints }}</span>
          <span v-if="ruleVersion" class="pill info">榜单规则 {{ ruleVersion }}</span>
          <span v-if="calculatedAt" class="pill ok">更新于 {{ fmtTime(calculatedAt) }}</span>
        </div>
      </div>
    </div>

    <div v-if="isStaff && selectedEvent && !canCalc" class="notice warn" style="margin-bottom: 14px">
      <span>⚠</span><span>当前赛事为「{{ EVENT_STATUS[selectedEvent.status] }}」；积分榜仅在赛事「进行中 / 已结束」时可重算。榜单可只读查看。</span>
    </div>
    <div v-if="!auth.token" class="notice info" style="margin-bottom: 14px">
      <span>ⓘ</span><span>公开页面可查看榜单；重算积分榜需工作人员或管理员登录。 <button class="btn sm" style="margin-left: 8px" @click="goLogin">去登录</button></span>
    </div>

    <div v-if="error" class="card pad"><div class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div></div>

    <div v-else-if="loading" class="card pad"><div class="loading">正在加载积分榜…</div></div>

    <div v-else-if="!rows.length" class="card pad">
      <div class="empty">
        <b>还没有积分榜</b>
        赛事进入「进行中」并录入成绩后，由工作人员点击「重算积分榜」生成榜单；积分变化会同步写入审计日志。
      </div>
    </div>

    <template v-else>
      <div class="card pad" v-if="champion" style="margin-bottom: 16px; background: linear-gradient(120deg, #fffaf0, #fbf5e6); border-color: #ead9b4">
        <div style="display: flex; align-items: center; gap: 16px; flex-wrap: wrap">
          <div class="rank-medal g1" style="width: 52px; height: 52px; font-size: 24px">1</div>
          <div>
            <div class="eyebrow">LEADER · 当前榜首</div>
            <div style="font-family: var(--serif); font-size: 26px; margin-top: 2px">{{ champion.realNameMasked }} <span style="font-size: 15px; color: var(--muted)">· {{ champion.collegeName || '—' }}</span></div>
            <div class="small muted" style="margin-top: 3px">{{ champion.wins }} 胜 {{ champion.losses }} 负 {{ champion.walkovers }} 弃权 · 用户编号 {{ champion.userNo }}</div>
          </div>
          <div style="margin-left: auto; text-align: right">
            <div class="eyebrow">POINTS</div>
            <div style="font-family: var(--serif); font-size: 38px; color: var(--accent); line-height: 1.1">{{ champion.points }}</div>
            <div class="small muted">积分</div>
          </div>
        </div>
      </div>

      <div class="card pad">
        <div class="section-head">
          <div>
            <div class="eyebrow">LEADERBOARD · 完整榜单</div>
            <div class="card-title" style="margin-top: 4px">名次与积分</div>
          </div>
          <div class="right"><span class="small muted">排序：积分 ↓ → 胜场 ↓ → 净胜局 ↓ → 报名编号 ↑</span></div>
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th style="width: 72px">名次</th><th>选手</th><th>高校</th><th class="num">胜</th><th class="num">负</th><th class="num">弃权</th><th class="num">积分</th><th>规则版本</th></tr></thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id || (r.userId + '-' + r.rankNo)" :style="r.userId === myId ? 'background: #f2f7f2' : ''">
                <td><span class="rank-medal" :class="medalClass(r.rankNo)">{{ r.rankNo }}</span></td>
                <td><div class="cell-main">{{ r.realNameMasked || '—' }} <span v-if="r.userId === myId" class="pill accent" style="margin-left: 4px">我</span></div><div class="cell-sub">{{ r.userNo || ('用户 #' + r.userId) }}</div></td>
                <td>{{ r.collegeName || '—' }}</td>
                <td class="num">{{ r.wins ?? 0 }}</td>
                <td class="num">{{ r.losses ?? 0 }}</td>
                <td class="num">{{ r.walkovers ?? 0 }}</td>
                <td class="num"><b style="font-family: var(--serif); font-size: 17px; color: var(--accent)">{{ r.points }}</b></td>
                <td class="muted">{{ r.ruleVersion }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
