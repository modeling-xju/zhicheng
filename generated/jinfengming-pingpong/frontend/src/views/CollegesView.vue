<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, errMsg, fmtTime } from '../api'
import { toast, toastError, isAdmin } from '../store'
import Modal from '../components/Modal.vue'
import Pager from '../components/Pager.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'

const loading = ref(false)
const list = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 10
const filters = reactive({ name: '', status: '' })
const error = ref('')

const showForm = ref(false)
const editing = ref<any>(null)
const form = reactive({ code: '', name: '', region: '', status: 'active' })
const saving = ref(false)
const deleteTarget = ref<any>(null)
const deleting = ref(false)

async function load() {
  loading.value = true; error.value = ''
  try {
    const res = await api<any>('/colleges', { query: { page: page.value, pageSize, name: filters.name, status: filters.status, sort: 'code', order: 'asc' } })
    list.value = res?.list || []; total.value = res?.total || 0
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function reset() { filters.name = ''; filters.status = ''; page.value = 1; load() }
function openCreate() { editing.value = null; Object.assign(form, { code: '', name: '', region: '', status: 'active' }); showForm.value = true }
function openEdit(row: any) { editing.value = row; Object.assign(form, { code: row.code, name: row.name, region: row.region || '', status: row.status || 'active' }); showForm.value = true }
async function save() {
  saving.value = true
  try {
    if (editing.value) await api(`/colleges/${editing.value.id}`, { method: 'PUT', body: { ...form } })
    else await api('/colleges', { method: 'POST', body: { ...form } })
    toast(editing.value ? '高校信息已更新' : '高校已建档')
    showForm.value = false; await load()
  } catch (e) { toastError(e) } finally { saving.value = false }
}
async function doDelete() {
  if (!deleteTarget.value) return
  deleting.value = true
  try {
    await api(`/colleges/${deleteTarget.value.id}`, { method: 'DELETE' })
    toast('高校已删除'); deleteTarget.value = null; await load()
  } catch (e) { toastError(e) } finally { deleting.value = false }
}
onMounted(load)
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">COLLEGES · 基础数据</div>
        <h1 class="page-title">高校信息</h1>
        <p class="page-desc">维护参赛高校档案：编码、名称与所在地区。高校是赛事主办方与运动员归属的基础，删除前会校验是否仍被赛事或用户引用。</p>
      </div>
      <div class="page-actions">
        <button v-if="isAdmin" class="btn accent" @click="openCreate">＋ 新增高校</button>
      </div>
    </div>

    <div class="card pad">
      <div class="toolbar">
        <input v-model="filters.name" class="input search" placeholder="搜索高校名称 / 编码" @keyup.enter="search" />
        <select v-model="filters.status" class="input" style="width: 130px" @change="search">
          <option value="">全部状态</option>
          <option value="active">启用中</option>
          <option value="inactive">已停用</option>
        </select>
        <button class="btn primary" @click="search">查询</button>
        <button class="btn" @click="reset">重置</button>
        <span class="small muted" style="margin-left: auto">共 {{ total }} 所高校</span>
      </div>

      <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
      <div v-else class="table-wrap">
        <table class="table">
          <thead><tr><th>编码</th><th>高校名称</th><th>所在地区</th><th>状态</th><th>建档时间</th><th v-if="isAdmin" class="right">操作</th></tr></thead>
          <tbody>
            <tr v-if="loading"><td colspan="6" class="empty">加载中…</td></tr>
            <tr v-else-if="!list.length"><td colspan="6" class="empty"><b>暂无高校档案</b>调整筛选条件，或由管理员新增高校。</td></tr>
            <tr v-for="row in list" :key="row.id">
              <td><span class="pill info mono">{{ row.code }}</span></td>
              <td><div class="cell-main">{{ row.name }}</div><div class="cell-sub">ID {{ row.id }}</div></td>
              <td>{{ row.region || '—' }}</td>
              <td><span class="pill" :class="row.status === 'active' ? 'ok' : 'info'">{{ row.status === 'active' ? '启用中' : '已停用' }}</span></td>
              <td class="muted">{{ fmtTime(row.createdAt) }}</td>
              <td v-if="isAdmin" class="right nowrap">
                <button class="btn sm" @click="openEdit(row)">编辑</button>
                <button class="btn sm danger" style="margin-left: 6px" @click="deleteTarget = row">删除</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <Pager v-if="total > pageSize" :page="page" :page-size="pageSize" :total="total" @change="(p) => { page = p; load() }" />
    </div>

    <Modal v-model="showForm" :title="editing ? '编辑高校' : '新增高校'" :sub="editing ? `正在修改 ${editing.name}` : '新增后可被赛事与用户引用'">
      <div class="form-grid">
        <div class="field"><label>高校编码 *</label><input v-model.trim="form.code" class="input" placeholder="如 XJU" maxlength="32" /></div>
        <div class="field"><label>状态</label><select v-model="form.status" class="input"><option value="active">启用中</option><option value="inactive">已停用</option></select></div>
        <div class="field full"><label>高校名称 *</label><input v-model.trim="form.name" class="input" placeholder="如 示例大学" maxlength="100" /></div>
        <div class="field full"><label>所在地区</label><input v-model.trim="form.region" class="input" placeholder="如 新疆乌鲁木齐" maxlength="64" /></div>
      </div>
      <div class="modal-foot">
        <button class="btn" :disabled="saving" @click="showForm = false">取消</button>
        <button class="btn accent" :disabled="saving || !form.code || !form.name" @click="save">{{ saving ? '保存中…' : '保存' }}</button>
      </div>
    </Modal>

    <ConfirmDialog v-model="deleteTarget" title="删除高校" :message="`确认删除「${deleteTarget?.name || ''}」？若仍有赛事或用户引用，服务端会拒绝并提示原因。`" confirm-text="确认删除" danger :busy="deleting" @confirm="doDelete" />
  </div>
</template>
