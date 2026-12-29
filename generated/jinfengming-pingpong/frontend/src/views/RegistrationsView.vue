<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errMsg, fmtTime, REG_STATUS, EVENT_STATUS, uid } from '../api'
import { auth, isStaff, role, toast, toastError } from '../store'
import Pager from '../components/Pager.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'

const route = useRoute()
const router = useRouter()
const events = ref<any[]>([])
const eventId = ref<any>('')
const loading = ref(false)
const list = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const statusFilter = ref('')
const error = ref('')
const busy = ref(false)
const cancelTarget = ref<any>(null)

const selectedEvent = computed(() => events.value.find((e) => String(e.id) === String(eventId.value)) || null)
const myReg = computed(() => list.value.find((r) => r.userId === auth.user?.id))
const canRegister = computed(() => !!auth.token && selectedEvent.value?.status === 'open' && role.value === 'athlete' && !myReg.value)
const canConfirm = computed(() => isStaff.value && ['open', 'ongoing'].includes(selectedEvent.value?.status))
const statusOptions = computed(() => ['', 'pending', 'confirmed', 'cancelled'])

function statusPill(s: string) {
  return s === 'confirmed' ? 'ok' : s === 'pending' ? 'warn' : 'info'
}
async function loadEvents() {
  try {
    const res = await api<any>('/events', { query: { page: 1, pageSize: 100, sort: 'startTime', order: 'desc' } })
    events.value = res?.list || []
    const q = route.query.eventId
    if (q && events.value.some((e) => String(e.id) === String(q))) eventId.value = String(q)
    else if (!eventId.value && events.value.length) eventId.value = String(events.value[0].id)
  } catch (e) { error.value = errMsg(e) }
}
async function load() {
  if (!auth.token || !eventId.value) { list.value = []; total.value = 0; return }
  loading.value = true; error.value = ''
  try {
    const res = await api<any>('/registrations', { query: { page: page.value, pageSize, eventId: eventId.value, status: statusFilter.value, sort: 'createdAt', order: 'desc' } })
    list.value = res?.list || []; total.value = res?.total || 0
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function onEventChange() { page.value = 1; load() }
function search() { page.value = 1; load() }
function goLogin() { router.push({ path: '/login', query: { redirect: route.fullPath } }) }

async function register() {
  if (!selectedEvent.value) return
  busy.value = true
  try {
    await api('/registrations', { method: 'POST', body: { eventId: Number(eventId.value) }, headers: { 'Idempotency-Key': uid() } })
    toast('报名已提交，等待工作人员确认')
    await load()
  } catch (e) { toastError(e) } finally { busy.value = false }
}
async function confirmReg(r: any) {
  busy.value = true
  try {
    await api(`/registrations/${r.id}/status`, { method: 'PATCH', body: { status: 'confirmed' } })
    toast(`已确认 ${r.realNameMasked || r.registrationNo} 的报名`); await load()
  } catch (e) { toastError(e) } finally { busy.value = false }
}
async function cancelReg() {
  const r = cancelTarget.value; if (!r) return
  busy.value = true
  try {
    await api(`/registrations/${r.id}/status`, { method: 'PATCH', body: { status: 'cancelled' } })
    toast('报名已取消'); cancelTarget.value = null; await load()
  } catch (e) { toastError(e) } finally { busy.value = false }
}

watch(eventId, () => { page.value = 1; load() })
onMounted(async () => { await loadEvents(); await load() })
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">REGISTRATIONS · 报名管理</div>
        <h1 class="page-title">报名管理</h1>
        <p class="page-desc">运动员在「报名中」的赛事提交报名，工作人员确认或取消。同一运动员在同一赛事仅保留一条有效报名；已取消的报名不可恢复。</p>
      </div>
      <div class="page-actions">
        <select v-model="eventId" class="input" style="min-width: 260px" @change="onEventChange">
          <option value="" disabled>选择赛事</option>
          <option v-for="e in events" :key="e.id" :value="String(e.id)">{{ e.name }}（{{ EVENT_STATUS[e.status] }}）</option>
        </select>
      </div>
    </div>

    <div v-if="!auth.token" class="card pad">
      <div class="empty">
        <b>登录后查看报名</b>
        报名名单属于登录可见数据；公开页面可先浏览赛事、公告与排名。
      </div>
      <div style="display: flex; justify-content: center; gap: 9px">
        <button class="btn accent" @click="goLogin">登录 / 使用体验账号</button>
        <button class="btn" @click="router.push('/events')">浏览赛事</button>
      </div>
    </div>

    <template v-else>
      <div class="card pad" style="margin-bottom: 16px">
        <div class="section-head" style="margin-bottom: 0">
          <div>
            <div class="eyebrow">CURRENT EVENT · 当前赛事</div>
            <div class="card-title" style="margin-top: 4px; font-size: 19px">{{ selectedEvent?.name || '请选择赛事' }}</div>
            <div class="card-sub" v-if="selectedEvent">{{ selectedEvent.collegeName || '高校待定' }} · {{ selectedEvent.location || '地点待定' }} · {{ EVENT_STATUS[selectedEvent.status] }}</div>
          </div>
          <div class="right">
            <span v-if="selectedEvent" class="pill" :class="selectedEvent.status === 'open' ? 'ok' : selectedEvent.status === 'ongoing' ? 'accent' : 'info'">{{ EVENT_STATUS[selectedEvent.status] }}</span>
            <button v-if="canRegister" class="btn accent" :disabled="busy" @click="register">＋ 我要报名</button>
            <span v-else-if="role === 'athlete' && myReg" class="pill" :class="statusPill(myReg.status)">我的报名：{{ REG_STATUS[myReg.status] || myReg.status }}</span>
            <span v-else-if="role === 'athlete' && selectedEvent && selectedEvent.status !== 'open'" class="small muted">仅「报名中」的赛事可报名</span>
            <span v-else-if="role === 'athlete' && selectedEvent && selectedEvent.status === 'open' && !myReg" class="small muted">已提交？点击右侧报名</span>
          </div>
        </div>
      </div>

      <div class="card pad">
        <div class="toolbar">
          <select v-model="statusFilter" class="input" style="width: 150px" @change="search">
            <option value="">全部状态</option>
            <option v-for="s in ['pending', 'confirmed', 'cancelled']" :key="s" :value="s">{{ REG_STATUS[s] }}</option>
          </select>
          <button class="btn primary" @click="search">刷新</button>
          <span class="small muted" style="margin-left: auto">{{ isStaff ? '工作人员视图：可为待审核报名确认或取消' : '运动员视图：仅显示我的报名' }}</span>
        </div>
        <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
        <div v-else class="table-wrap">
          <table class="table">
            <thead>
              <tr>
                <th>报名编号</th><th>运动员</th><th>高校</th><th>状态</th><th>提交时间</th><th v-if="isStaff" class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td colspan="6" class="empty">加载报名中…</td></tr>
              <tr v-else-if="!list.length"><td colspan="6" class="empty"><b>还没有报名记录</b>{{ role === 'athlete' ? '点击上方「我要报名」提交第一条报名。' : '运动员提交报名后会出现在这里。' }}</td></tr>
              <tr v-for="r in list" :key="r.id">
                <td><span class="mono">{{ r.registrationNo }}</span></td>
                <td><div class="cell-main">{{ r.realNameMasked || '—' }}</div><div class="cell-sub">{{ r.userNo || ('用户 #' + r.userId) }}</div></td>
                <td>{{ r.collegeName || '—' }}</td>
                <td><span class="pill" :class="statusPill(r.status)">{{ REG_STATUS[r.status] || r.status }}</span></td>
                <td class="muted">{{ fmtTime(r.createdAt) }}</td>
                <td v-if="isStaff" class="right nowrap">
                  <button class="btn sm accent" :disabled="busy || r.status !== 'pending' || !canConfirm" @click="confirmReg(r)">确认</button>
                  <button class="btn sm danger" style="margin-left: 6px" :disabled="busy || r.status === 'cancelled'" @click="cancelTarget = r">取消</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <Pager v-if="total > pageSize" :page="page" :page-size="pageSize" :total="total" @change="(p) => { page = p; load() }" />
      </div>
    </template>

    <ConfirmDialog v-model="cancelTarget" title="取消报名" :message="`确认取消「${cancelTarget?.realNameMasked || ''}」在「${cancelTarget?.eventName || ''}」的报名？取消后不可恢复；如需再次参赛需重新报名。`" confirm-text="确认取消" danger :busy="busy" @confirm="cancelReg" />
  </div>
</template>
