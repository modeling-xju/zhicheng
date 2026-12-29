<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { api, errMsg, fmtTime } from '../api'
import { toast, toastError } from '../store'
import Modal from '../components/Modal.vue'

const loading = ref(false)
const error = ref('')
const list = ref<any[]>([])
const showForm = ref(false)
const saving = ref(false)
const activating = ref<any>(null)
const form = reactive({ version: '', winPoints: 3, losePoints: 1, walkoverPoints: 0 })
const active = computed(() => list.value.find((r) => r.isActive === 1))

async function load() {
  loading.value = true; error.value = ''
  try { list.value = await api<any[]>('/point-rules') } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function openCreate() {
  const n = list.value.length + 1
  Object.assign(form, { version: `v${n}`, winPoints: 3, losePoints: 1, walkoverPoints: 0 })
  showForm.value = true
}
async function save() {
  if (!/^v\d+(\.\d+)?$/.test(form.version.trim())) { toast('版本号需形如 v1 或 v1.1', 'err'); return }
  saving.value = true
  try {
    await api('/point-rules', { method: 'POST', body: { version: form.version.trim(), winPoints: Number(form.winPoints), losePoints: Number(form.losePoints), walkoverPoints: Number(form.walkoverPoints) } })
    toast('规则版本已创建（未启用）；启用后新重算生效'); showForm.value = false; await load()
  } catch (e) { toastError(e) } finally { saving.value = false }
}
async function activate(r: any) {
  activating.value = r
  try {
    await api(`/point-rules/${r.id}/activate`, { method: 'PATCH' })
    toast(`规则 ${r.version} 已启用`); await load()
  } catch (e) { toastError(e) } finally { activating.value = null }
}
onMounted(load)
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">POINT RULES · 积分规则</div>
        <h1 class="page-title">积分规则</h1>
        <p class="page-desc">积分规则按版本管理：新增版本不会立即生效，需管理员启用；启用后仅影响后续「重算积分榜」，历史榜单保留各自规则版本号。</p>
      </div>
      <div class="page-actions"><button class="btn accent" @click="openCreate">＋ 新增规则版本</button></div>
    </div>

    <div v-if="active" class="card pad" style="margin-bottom: 16px; background: linear-gradient(120deg, #fffaf0, #f7f0e1); border-color: #ead9b4">
      <div style="display: flex; align-items: center; gap: 16px; flex-wrap: wrap">
        <div>
          <div class="eyebrow">ACTIVE RULE · 当前生效</div>
          <div style="font-family: var(--serif); font-size: 28px; margin-top: 3px">{{ active.version }}</div>
          <div class="small muted">创建于 {{ fmtTime(active.createdAt) }}</div>
        </div>
        <div style="display: flex; gap: 10px; margin-left: auto; flex-wrap: wrap">
          <div class="stat" style="min-width: 100px"><div class="label">胜</div><div class="value" style="font-size: 26px">+{{ active.winPoints }}</div></div>
          <div class="stat" style="min-width: 100px"><div class="label">负</div><div class="value" style="font-size: 26px">{{ active.losePoints }}</div></div>
          <div class="stat" style="min-width: 100px"><div class="label">弃权</div><div class="value" style="font-size: 26px">{{ active.walkoverPoints }}</div></div>
        </div>
      </div>
    </div>

    <div class="card pad">
      <div class="section-head"><div><div class="eyebrow">RULE VERSIONS · 规则版本</div><div class="card-title" style="margin-top: 4px">全部版本</div></div></div>
      <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
      <div v-else class="table-wrap">
        <table class="table">
          <thead><tr><th>版本</th><th class="num">胜</th><th class="num">负</th><th class="num">弃权</th><th>状态</th><th>创建时间</th><th class="right">操作</th></tr></thead>
          <tbody>
            <tr v-if="loading"><td colspan="7" class="empty">加载规则中…</td></tr>
            <tr v-else-if="!list.length"><td colspan="7" class="empty"><b>暂无积分规则</b>新增一个版本并启用后，才能重算积分榜。</td></tr>
            <tr v-for="r in list" :key="r.id">
              <td><b style="font-family: var(--serif); font-size: 18px">{{ r.version }}</b></td>
              <td class="num">+{{ r.winPoints }}</td>
              <td class="num">{{ r.losePoints }}</td>
              <td class="num">{{ r.walkoverPoints }}</td>
              <td><span class="pill" :class="r.isActive === 1 ? 'ok' : 'info'">{{ r.isActive === 1 ? '当前生效' : '未启用' }}</span></td>
              <td class="muted">{{ fmtTime(r.createdAt) }}</td>
              <td class="right"><button class="btn sm accent" :disabled="r.isActive === 1 || !!activating" @click="activate(r)">{{ activating?.id === r.id ? '启用中…' : '启用此版本' }}</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="notice info" style="margin-top: 14px"><span>ⓘ</span><span>默认种子规则：v1（胜 +3 / 负 +1 / 弃权 0）。重算时按「积分 ↓、胜场 ↓、净胜局 ↓、报名编号 ↑」排序；启用新规则后需在「积分排名」重新计算才会更新榜单。</span></div>
    </div>

    <Modal v-model="showForm" title="新增积分规则版本" sub="新版本默认不启用；创建后请在列表点击「启用此版本」">
      <div class="form-grid">
        <div class="field"><label>版本号 *</label><input v-model.trim="form.version" class="input" placeholder="如 v2 或 v1.1" maxlength="16" /></div>
        <div class="field"><label>胜场积分（0–99）*</label><input v-model.number="form.winPoints" type="number" min="0" max="99" class="input" /></div>
        <div class="field"><label>负场积分（0–99）*</label><input v-model.number="form.losePoints" type="number" min="0" max="99" class="input" /></div>
        <div class="field"><label>弃权积分（0–99）*</label><input v-model.number="form.walkoverPoints" type="number" min="0" max="99" class="input" /></div>
      </div>
      <div class="modal-foot">
        <button class="btn" :disabled="saving" @click="showForm = false">取消</button>
        <button class="btn accent" :disabled="saving" @click="save">{{ saving ? '创建中…' : '创建版本' }}</button>
      </div>
    </Modal>
  </div>
</template>
