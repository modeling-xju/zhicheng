<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { api, errMsg, fmtTime, ANN_STATUS, EVENT_STATUS } from '../api'
import { auth, isAdmin, toast, toastError } from '../store'
import Modal from '../components/Modal.vue'
import Pager from '../components/Pager.vue'

const loading = ref(false)
const error = ref('')
const list = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 8
const statusFilter = ref('')
const events = ref<any[]>([])

const showForm = ref(false)
const editing = ref<any>(null)
const saving = ref(false)
const form = reactive({ title: '', content: '', eventId: '' as any })
const detail = ref<any>(null)
const detailLoading = ref(false)

const canManage = computed(() => isAdmin.value)

async function load() {
  loading.value = true; error.value = ''
  try {
    const res = await api<any>('/announcements', { query: { page: page.value, pageSize, status: statusFilter.value } })
    list.value = res?.list || []; total.value = res?.total || 0
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
async function loadEvents() {
  try { const res = await api<any>('/events', { query: { page: 1, pageSize: 100 } }); events.value = res?.list || [] } catch { events.value = [] }
}
function search() { page.value = 1; load() }
function openCreate() { editing.value = null; Object.assign(form, { title: '', content: '', eventId: '' }); showForm.value = true }
function openEdit(a: any) { editing.value = a; Object.assign(form, { title: a.title, content: a.content || '', eventId: a.eventId || '' }); showForm.value = true }
async function save() {
  if (!form.title.trim() || !form.content.trim()) { toast('请填写公告标题与正文', 'err'); return }
  saving.value = true
  try {
    const body: any = { title: form.title.trim(), content: form.content.trim() }
    if (form.eventId) body.eventId = Number(form.eventId)
    if (editing.value) await api(`/announcements/${editing.value.id}`, { method: 'PUT', body })
    else await api('/announcements', { method: 'POST', body })
    toast(editing.value ? '公告已保存' : '公告草稿已创建'); showForm.value = false; await load()
  } catch (e) { toastError(e) } finally { saving.value = false }
}
async function setStatus(a: any, status: string) {
  try {
    await api(`/announcements/${a.id}/status`, { method: 'PATCH', body: { status } })
    toast(status === 'published' ? '公告已发布' : status === 'archived' ? '公告已归档' : '公告已转为草稿')
    await load()
    if (detail.value?.id === a.id) detail.value = { ...detail.value, status }
  } catch (e) { toastError(e) }
}
async function openDetail(a: any) {
  detail.value = a; detailLoading.value = true
  try { detail.value = await api<any>(`/announcements/${a.id}`) } catch { /* 列表中的数据兜底 */ } finally { detailLoading.value = false }
}
function statusPill(s: string) { return s === 'published' ? 'ok' : s === 'draft' ? 'warn' : 'info' }
onMounted(async () => { await loadEvents(); await load() })
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">ANNOUNCEMENTS · 赛事公告</div>
        <h1 class="page-title">赛事公告</h1>
        <p class="page-desc">已发布的公告对所有人可见；草稿与归档仅管理员可见。公告正文不允许包含手机号、邮箱等敏感信息（保存时服务端会拦截）。</p>
      </div>
      <div class="page-actions">
        <button v-if="canManage" class="btn accent" @click="openCreate">＋ 新建公告</button>
      </div>
    </div>

    <div class="card pad">
      <div class="toolbar">
        <select v-if="canManage" v-model="statusFilter" class="input" style="width: 150px" @change="search">
          <option value="">全部状态</option>
          <option v-for="(label, key) in ANN_STATUS" :key="key" :value="key">{{ label }}</option>
        </select>
        <button class="btn primary" @click="search">刷新</button>
        <span class="small muted" style="margin-left: auto">共 {{ total }} 条{{ canManage ? '公告（含草稿/归档）' : '已发布公告' }}</span>
      </div>
      <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
      <div v-else-if="loading" class="loading">正在加载公告…</div>
      <div v-else-if="!list.length" class="empty"><b>暂无公告</b>{{ canManage ? '点击「新建公告」发布第一条赛事通知。' : '管理员发布公告后会显示在这里。' }}</div>
      <div v-else class="list-plain">
        <div v-for="a in list" :key="a.id" class="list-row" style="padding: 16px 0; align-items: center">
          <div class="idx">{{ String(a.id).padStart(2, '0') }}</div>
          <div class="body">
            <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap">
              <span class="t" style="font-family: var(--serif); font-size: 18px">{{ a.title }}</span>
              <span class="pill" :class="statusPill(a.status)">{{ ANN_STATUS[a.status] || a.status }}</span>
              <span v-if="a.eventName" class="pill info">{{ a.eventName }}</span>
            </div>
            <div class="d" style="margin-top: 4px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden">{{ a.content }}</div>
            <div class="cell-sub" style="margin-top: 5px">{{ a.publishedAt ? '发布于 ' + fmtTime(a.publishedAt) : '创建于 ' + fmtTime(a.createdAt) }}</div>
          </div>
          <div style="display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; max-width: 280px">
            <button class="btn sm" @click="openDetail(a)">阅读</button>
            <template v-if="canManage">
              <button class="btn sm" @click="openEdit(a)">编辑</button>
              <button v-if="a.status !== 'published'" class="btn sm accent" @click="setStatus(a, 'published')">发布</button>
              <button v-if="a.status === 'published'" class="btn sm" @click="setStatus(a, 'archived')">归档</button>
            </template>
          </div>
        </div>
      </div>
      <Pager v-if="total > pageSize" :page="page" :page-size="pageSize" :total="total" @change="(p) => { page = p; load() }" />
    </div>

    <Modal v-model="showForm" :title="editing ? '编辑公告' : '新建公告'" :sub="editing ? `正在编辑「${editing.title}」` : '先保存草稿，确认无误后再发布；发布后出现在公开页面'">
      <div class="form-stack">
        <div class="field"><label>公告标题 *</label><input v-model.trim="form.title" class="input" maxlength="120" placeholder="如 2026 秋季联赛报名通知" /></div>
        <div class="field"><label>正文 *</label><textarea v-model="form.content" class="input" rows="8" placeholder="公告正文；不要包含手机号、邮箱等个人敏感信息。"></textarea></div>
        <div class="field"><label>关联赛事（可选）</label><select v-model="form.eventId" class="input"><option value="">不关联赛事（综合公告）</option><option v-for="e in events" :key="e.id" :value="e.id">{{ e.name }}（{{ EVENT_STATUS[e.status] }}）</option></select></div>
      </div>
      <div class="notice" style="margin-top: 12px"><span>ⓘ</span><span>正文必须为纯文本；服务端会拒绝包含手机号（如 13800138000）或邮箱的公告，以保护选手隐私。</span></div>
      <div class="modal-foot">
        <button class="btn" :disabled="saving" @click="showForm = false">取消</button>
        <button class="btn accent" :disabled="saving" @click="save">{{ saving ? '保存中…' : (editing ? '保存修改' : '保存草稿') }}</button>
      </div>
    </Modal>

    <Modal :model-value="!!detail" :title="detail?.title || '公告详情'" :sub="detail ? `${detail.eventName || '综合公告'} · ${ANN_STATUS[detail.status] || detail.status} · ${fmtTime(detail.publishedAt || detail.createdAt)}` : ''" wide @update:model-value="detail = null">
      <template v-if="detail">
        <div v-if="detailLoading" class="loading">正在读取公告…</div>
        <div v-else class="notice" style="background: #fffdf8; display: block; white-space: pre-wrap; font-size: 14px; line-height: 1.9; padding: 18px 20px; min-height: 120px">{{ detail.content }}</div>
        <div class="modal-foot">
          <button class="btn" @click="detail = null">关闭</button>
        </div>
      </template>
    </Modal>
  </div>
</template>
