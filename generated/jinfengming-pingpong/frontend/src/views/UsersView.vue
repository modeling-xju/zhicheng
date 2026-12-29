<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, errMsg, fmtTime, ROLE_LABEL, ROLE_OPTIONS } from '../api'
import { auth, toast, toastError } from '../store'
import Modal from '../components/Modal.vue'
import Pager from '../components/Pager.vue'

const loading = ref(false)
const error = ref('')
const list = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const filters = reactive({ keyword: '', role: '', status: '' })
const colleges = ref<any[]>([])

const showForm = ref(false)
const editing = ref<any>(null)
const saving = ref(false)
const form = reactive({ username: '', realName: '', password: '', role: 'athlete', collegeId: '' as any, phone: '', email: '', studentNo: '' })

const showReset = ref(false)
const resetTarget = ref<any>(null)
const resetPwd = ref('')
const resetting = ref(false)

const createForm = () => Object.assign(form, { username: '', realName: '', password: '', role: 'athlete', collegeId: colleges.value[0]?.id || '', phone: '', email: '', studentNo: '' })

async function load() {
  loading.value = true; error.value = ''
  try {
    const res = await api<any>('/users', { query: { page: page.value, pageSize, keyword: filters.keyword, role: filters.role, status: filters.status, sort: 'createdAt', order: 'desc' } })
    list.value = res?.list || []; total.value = res?.total || 0
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function resetFilter() { filters.keyword = ''; filters.role = ''; filters.status = ''; page.value = 1; load() }
function openCreate() { editing.value = null; createForm(); showForm.value = true }
function openEdit(u: any) { editing.value = u; Object.assign(form, { username: u.username, realName: '', password: '', role: u.role, collegeId: u.collegeId, phone: '', email: '', studentNo: '' }); showForm.value = true }
async function save() {
  saving.value = true
  try {
    if (editing.value) {
      const body: any = { role: form.role, collegeId: Number(form.collegeId) }
      if (form.realName.trim()) body.realName = form.realName.trim()
      await api(`/users/${editing.value.id}`, { method: 'PUT', body })
      toast('用户信息已更新')
    } else {
      const body: any = { username: form.username.trim(), password: form.password, realName: form.realName.trim(), role: form.role, collegeId: Number(form.collegeId) }
      if (form.phone.trim()) body.phone = form.phone.trim()
      if (form.email.trim()) body.email = form.email.trim()
      if (form.studentNo.trim()) body.studentNo = form.studentNo.trim()
      await api('/users', { method: 'POST', body })
      toast('用户已创建；姓名/手机号/邮箱以掩码形式保存')
    }
    showForm.value = false; await load()
  } catch (e) { toastError(e) } finally { saving.value = false }
}
async function toggleStatus(u: any) {
  const target = u.status === 'active' ? 'banned' : 'active'
  try {
    await api(`/users/${u.id}`, { method: 'PUT', body: { status: target } })
    toast(target === 'active' ? '账号已启用' : '账号已停用（会话立即失效）'); await load()
  } catch (e) { toastError(e) }
}
function openReset(u: any) { resetTarget.value = u; resetPwd.value = ''; showReset.value = true }
async function doReset() {
  if (resetPwd.value.length < 8) { toast('新口令至少 8 位，且需同时包含字母与数字', 'err'); return }
  resetting.value = true
  try {
    await api(`/users/${resetTarget.value.id}/password`, { method: 'PUT', body: { newPassword: resetPwd.value } })
    toast('口令已重置，请通知用户使用新口令登录'); showReset.value = false
  } catch (e) { toastError(e) } finally { resetting.value = false }
}
onMounted(async () => {
  try { colleges.value = await api<any[]>('/colleges/options') } catch { colleges.value = [] }
  await load()
})
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">USERS · 用户管理</div>
        <h1 class="page-title">用户管理</h1>
        <p class="page-desc">管理员维护系统管理员、赛事工作人员与运动员账号。姓名、手机号、邮箱、学号仅以掩码与哈希保存，列表与接口不回显明文；停用账号会立即失效其会话。</p>
      </div>
      <div class="page-actions"><button class="btn accent" @click="openCreate">＋ 新建用户</button></div>
    </div>

    <div class="card pad">
      <div class="toolbar">
        <input v-model="filters.keyword" class="input search" placeholder="搜索用户名 / 掩码姓名" @keyup.enter="search" />
        <select v-model="filters.role" class="input" style="width: 150px" @change="search"><option value="">全部角色</option><option v-for="r in ROLE_OPTIONS" :key="r.value" :value="r.value">{{ r.label }}</option></select>
        <select v-model="filters.status" class="input" style="width: 120px" @change="search"><option value="">全部状态</option><option value="active">正常</option><option value="banned">停用</option></select>
        <button class="btn primary" @click="search">查询</button>
        <button class="btn" @click="resetFilter">重置</button>
        <span class="small muted" style="margin-left: auto">共 {{ total }} 位用户</span>
      </div>
      <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
      <div v-else class="table-wrap">
        <table class="table">
          <thead><tr><th>用户名</th><th>姓名 / 身份</th><th>角色</th><th>高校</th><th>状态</th><th>创建时间</th><th class="right">操作</th></tr></thead>
          <tbody>
            <tr v-if="loading"><td colspan="7" class="empty">加载用户中…</td></tr>
            <tr v-else-if="!list.length"><td colspan="7" class="empty"><b>没有匹配的用户</b>调整筛选条件或新建用户。</td></tr>
            <tr v-for="u in list" :key="u.id">
              <td><div class="cell-main mono">{{ u.username }}</div><div class="cell-sub">#{{ u.id }}</div></td>
              <td><div class="cell-main">{{ u.realNameMasked || '—' }}</div><div class="cell-sub">{{ u.phoneMasked || u.emailMasked || '未登记联系方式' }}</div></td>
              <td><span class="pill" :class="u.role === 'admin' ? 'accent' : u.role === 'staff' ? 'ok' : 'info'">{{ ROLE_LABEL[u.role] || u.role }}</span></td>
              <td>{{ u.collegeName || '—' }}</td>
              <td><span class="pill" :class="u.status === 'active' ? 'ok' : 'err'">{{ u.status === 'active' ? '正常' : '停用' }}</span></td>
              <td class="muted">{{ fmtTime(u.createdAt) }}</td>
              <td class="right nowrap">
                <button class="btn sm" @click="openEdit(u)">编辑</button>
                <button class="btn sm" style="margin-left: 5px" @click="openReset(u)">重置口令</button>
                <button class="btn sm" :class="u.status === 'active' ? 'danger' : ''" style="margin-left: 5px" :disabled="u.id === auth.user?.id" @click="toggleStatus(u)">{{ u.status === 'active' ? '停用' : '启用' }}</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <Pager v-if="total > pageSize" :page="page" :page-size="pageSize" :total="total" @change="(p) => { page = p; load() }" />
    </div>

    <Modal v-model="showForm" :title="editing ? '编辑用户' : '新建用户'" :sub="editing ? `编辑 ${editing.username}（角色 / 高校 / 状态 / 姓名掩码）` : '创建后可立即登录；口令需 8–64 位且同时含字母与数字'">
      <div class="form-grid">
        <div v-if="!editing" class="field"><label>用户名 *</label><input v-model.trim="form.username" class="input" placeholder="字母、数字、下划线" maxlength="64" /></div>
        <div v-if="!editing" class="field"><label>初始口令 *</label><input v-model="form.password" type="password" class="input" placeholder="8–64 位，含字母与数字" /></div>
        <div class="field"><label>姓名{{ editing ? '（留空保持不变）' : ' *' }}</label><input v-model.trim="form.realName" class="input" placeholder="仅以掩码保存，如 林同学 → 林**" maxlength="64" /></div>
        <div class="field"><label>角色 *</label><select v-model="form.role" class="input"><option v-for="r in ROLE_OPTIONS" :key="r.value" :value="r.value">{{ r.label }}</option></select></div>
        <div class="field"><label>所属高校 *</label><select v-model="form.collegeId" class="input"><option value="" disabled>请选择高校</option><option v-for="c in colleges" :key="c.id" :value="c.id">{{ c.name }}</option></select></div>
        <template v-if="!editing">
          <div class="field"><label>手机号（可选）</label><input v-model.trim="form.phone" class="input" placeholder="仅掩码 + 哈希保存" maxlength="20" /></div>
          <div class="field"><label>邮箱（可选）</label><input v-model.trim="form.email" class="input" placeholder="仅掩码 + 哈希保存" maxlength="120" /></div>
          <div class="field"><label>学号（可选）</label><input v-model.trim="form.studentNo" class="input" placeholder="仅掩码 + 哈希保存" maxlength="20" /></div>
        </template>
      </div>
      <div class="notice info" style="margin-top: 13px"><span>ⓘ</span><span>为降低隐私风险，系统不保存姓名、手机号、邮箱、学号的明文；编辑页不回显历史掩码，留空表示不修改。</span></div>
      <div class="modal-foot">
        <button class="btn" :disabled="saving" @click="showForm = false">取消</button>
        <button class="btn accent" :disabled="saving" @click="save">{{ saving ? '保存中…' : (editing ? '保存修改' : '创建用户') }}</button>
      </div>
    </Modal>

    <Modal v-model="showReset" title="重置口令" :sub="resetTarget ? `为 ${resetTarget.username}（${ROLE_LABEL[resetTarget.role]}）设置新口令` : ''">
      <div class="field"><label>新口令 *</label><input v-model="resetPwd" type="password" class="input" placeholder="8–64 位，需同时包含字母与数字" /></div>
      <div class="modal-foot">
        <button class="btn" :disabled="resetting" @click="showReset = false">取消</button>
        <button class="btn accent" :disabled="resetting" @click="doReset">{{ resetting ? '重置中…' : '确认重置' }}</button>
      </div>
    </Modal>
  </div>
</template>
