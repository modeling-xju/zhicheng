<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errMsg, fmtDate, fmtTime, EVENT_STATUS } from '../api'
import { toast, toastError, isStaff } from '../store'
import Modal from '../components/Modal.vue'
import Pager from '../components/Pager.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const list = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 9
const filters = reactive({ keyword: '', status: '' })
const colleges = ref<any[]>([])
const error = ref('')

const showForm = ref(false)
const editing = ref<any>(null)
const saving = ref(false)
const form = reactive({ name: '', collegeId: '' as any, startTime: '', endTime: '', location: '', format: 'single_elimination' })
const detail = ref<any>(null)

const canManage = computed(() => isStaff.value)
const transitions = (s: string) => {
  if (s === 'draft') return { to: 'open', label: '发布报名' }
  if (s === 'open') return { to: 'ongoing', label: '开始比赛' }
  if (s === 'ongoing') return { to: 'finished', label: '结束赛事' }
  return null
}

function toInput(v: any): string {
  if (!v) return ''
  const s = String(v).slice(0, 16)
  return s
}
function fromInput(v: string): string {
  return v.length === 16 ? `${v}:00` : v
}

async function load() {
  loading.value = true; error.value = ''
  try {
    const res = await api<any>('/events', { query: { page: page.value, pageSize, keyword: filters.keyword, status: filters.status, sort: 'startTime', order: 'desc' } })
    list.value = res?.list || []; total.value = res?.total || 0
    if (route.query.focus) {
      const f = list.value.find((e) => String(e.id) === String(route.query.focus))
      if (f) detail.value = f
    }
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
async function loadOptions() {
  try { colleges.value = await api<any[]>('/colleges/options') } catch { colleges.value = [] }
}
function search() { page.value = 1; load() }
function reset() { filters.keyword = ''; filters.status = ''; page.value = 1; load() }

function openCreate() {
  editing.value = null
  const now = new Date(); const end = new Date(Date.now() + 86400000 * 7)
  const fmt = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}T09:00`
  Object.assign(form, { name: '', collegeId: colleges.value[0]?.id || '', startTime: fmt(now), endTime: fmt(end), location: '', format: 'single_elimination' })
  showForm.value = true
}
function openEdit(e: any) {
  editing.value = e
  Object.assign(form, { name: e.name, collegeId: e.collegeId, startTime: toInput(e.startTime), endTime: toInput(e.endTime), location: e.location || '', format: e.format || 'single_elimination' })
  showForm.value = true
}
async function save() {
  if (!form.name || !form.collegeId || !form.startTime || !form.endTime) { toast('请填写赛事名称、主办高校与起止时间', 'err'); return }
  saving.value = true
  try {
    const body = { ...form, collegeId: Number(form.collegeId), startTime: fromInput(form.startTime), endTime: fromInput(form.endTime) }
    if (editing.value) await api(`/events/${editing.value.id}`, { method: 'PUT', body })
    else await api('/events', { method: 'POST', body })
    toast(editing.value ? '赛事已更新' : '赛事草稿已创建')
    showForm.value = false; await load()
  } catch (e) { toastError(e) } finally { saving.value = false }
}
async function advance(e: any) {
  const t = transitions(e.status)
  if (!t) return
  try {
    await api(`/events/${e.id}/status`, { method: 'PATCH', body: { status: t.to } })
    toast(`赛事已切换为「${EVENT_STATUS[t.to]}」`); await load()
  } catch (err) { toastError(err) }
}
function go(path: string, e: any) { detail.value = null; router.push({ path, query: { eventId: e.id } }) }
function statusPill(s: string) { return s === 'open' ? 'ok' : s === 'ongoing' ? 'accent' : s === 'finished' ? 'info' : 'warn' }
const fmtLabel = (f: string) => (f === 'round_robin' ? '循环赛' : '单败淘汰')

onMounted(async () => { await loadOptions(); await load() })
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">EVENTS · 赛事管理</div>
        <h1 class="page-title">赛事管理</h1>
        <p class="page-desc">从草稿、报名、进行中到结束：工作人员按状态机推进赛事，公开页面可查看赛事列表；结束后的赛事不能再修改关键字段。</p>
      </div>
      <div class="page-actions">
        <button v-if="canManage" class="btn accent" @click="openCreate">＋ 新建赛事</button>
      </div>
    </div>

    <div class="card pad" style="padding-bottom: 18px">
      <div class="toolbar" style="margin-bottom: 16px">
        <input v-model="filters.keyword" class="input search" placeholder="搜索赛事名称 / 地点" @keyup.enter="search" />
        <select v-model="filters.status" class="input" style="width: 130px" @change="search">
          <option value="">全部状态</option>
          <option v-for="(label, key) in EVENT_STATUS" :key="key" :value="key">{{ label }}</option>
        </select>
        <button class="btn primary" @click="search">查询</button>
        <button class="btn" @click="reset">重置</button>
        <span class="small muted" style="margin-left: auto">共 {{ total }} 场赛事</span>
      </div>

      <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
      <div v-else-if="loading" class="loading">正在加载赛事…</div>
      <div v-else-if="!list.length" class="empty"><b>没有匹配的赛事</b>调整筛选条件，或由工作人员创建新赛事。</div>
      <div v-else class="event-grid">
        <article v-for="e in list" :key="e.id" class="card event-card">
          <div class="event-art"><b>{{ (e.name || '赛').slice(0, 2) }}</b></div>
          <div class="top">
            <span class="pill" :class="statusPill(e.status)">{{ EVENT_STATUS[e.status] || e.status }}</span>
            <span class="pill info">{{ fmtLabel(e.format) }}</span>
            <span class="small muted" style="margin-left: auto">#{{ e.id }}</span>
          </div>
          <h3>{{ e.name }}</h3>
          <div class="meta">
            <span>⌂ {{ e.collegeName || '高校待定' }}</span>
            <span>◷ {{ fmtDate(e.startTime) }} — {{ fmtDate(e.endTime) }}</span>
            <span>⌖ {{ e.location || '地点待定' }}</span>
          </div>
          <div class="foot">
            <button class="btn sm" @click="detail = e">详情</button>
            <button class="btn sm" @click="router.push({ path: '/registrations', query: { eventId: e.id } })">报名</button>
            <button class="btn sm" @click="router.push({ path: '/results', query: { eventId: e.id } })">成绩</button>
            <button class="btn sm" @click="router.push({ path: '/rankings', query: { eventId: e.id } })">排名</button>
            <template v-if="canManage">
              <button class="btn sm" @click="openEdit(e)">编辑</button>
              <button v-if="transitions(e.status)" class="btn sm accent" @click="advance(e)">{{ transitions(e.status)?.label }}</button>
            </template>
          </div>
        </article>
      </div>
      <Pager v-if="total > pageSize" :page="page" :page-size="pageSize" :total="total" @change="(p) => { page = p; load() }" />
    </div>

    <Modal v-model="showForm" :title="editing ? '编辑赛事' : '新建赛事'" :sub="editing ? `正在编辑「${editing.name}」` : '先存为草稿，再发布报名；已结束赛事不可修改关键字段'">
      <div class="form-grid">
        <div class="field full"><label>赛事名称 *</label><input v-model.trim="form.name" class="input" placeholder="如 2026 秋季高校乒乓球联赛" maxlength="120" /></div>
        <div class="field"><label>主办高校 *</label><select v-model="form.collegeId" class="input"><option value="" disabled>请选择高校</option><option v-for="c in colleges" :key="c.id" :value="c.id">{{ c.name }}</option></select></div>
        <div class="field"><label>赛制</label><select v-model="form.format" class="input"><option value="single_elimination">单败淘汰</option><option value="round_robin">循环赛</option></select></div>
        <div class="field"><label>开始时间 *</label><input v-model="form.startTime" type="datetime-local" class="input" /></div>
        <div class="field"><label>结束时间 *</label><input v-model="form.endTime" type="datetime-local" class="input" /></div>
        <div class="field full"><label>比赛地点 *</label><input v-model.trim="form.location" class="input" placeholder="如 示例大学体育馆" maxlength="160" /></div>
      </div>
      <div class="modal-foot">
        <button class="btn" :disabled="saving" @click="showForm = false">取消</button>
        <button class="btn accent" :disabled="saving" @click="save">{{ saving ? '保存中…' : (editing ? '保存修改' : '创建草稿') }}</button>
      </div>
    </Modal>

    <Modal :model-value="!!detail" title="赛事详情" :sub="detail ? `赛事 #${detail.id}` : ''" @update:model-value="detail = null">
      <template v-if="detail">
        <div class="event-art" style="margin-bottom: 16px"><b>{{ (detail.name || '赛').slice(0, 2) }}</b></div>
        <div class="kv">
          <dt>赛事名称</dt><dd><b>{{ detail.name }}</b></dd>
          <dt>状态 / 赛制</dt><dd><span class="pill" :class="statusPill(detail.status)">{{ EVENT_STATUS[detail.status] }}</span> · {{ fmtLabel(detail.format) }}</dd>
          <dt>主办高校</dt><dd>{{ detail.collegeName || '—' }}</dd>
          <dt>起止时间</dt><dd>{{ fmtTime(detail.startTime) }} 至 {{ fmtTime(detail.endTime) }}</dd>
          <dt>比赛地点</dt><dd>{{ detail.location || '—' }}</dd>
          <dt>创建信息</dt><dd>{{ detail.createdByNameMasked || '—' }} · {{ fmtTime(detail.createdAt) }}</dd>
        </div>
        <div class="notice info" style="margin-top: 14px">状态链路：草稿 → 报名中 → 进行中 → 已结束。工作人员可在卡片上逐步推进；报名确认在「报名管理」，成绩录入在「比赛成绩」，积分榜在「积分排名」。</div>
        <div class="modal-foot">
          <button class="btn" @click="router.push({ path: '/registrations', query: { eventId: detail.id } }); detail = null">报名管理</button>
          <button class="btn" @click="router.push({ path: '/results', query: { eventId: detail.id } }); detail = null">比赛成绩</button>
          <button class="btn accent" @click="router.push({ path: '/rankings', query: { eventId: detail.id } }); detail = null">积分排名 →</button>
        </div>
      </template>
    </Modal>
  </div>
</template>
