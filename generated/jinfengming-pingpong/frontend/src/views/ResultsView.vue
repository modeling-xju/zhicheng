<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errMsg, fmtScore, fmtTime, EVENT_STATUS, uid } from '../api'
import { auth, isStaff, toast, toastError } from '../store'
import Modal from '../components/Modal.vue'
import ConfirmDialog from '../components/ConfirmDialog.vue'

const route = useRoute()
const router = useRouter()
const events = ref<any[]>([])
const eventId = ref<any>('')
const results = ref<any[]>([])
const regs = ref<any[]>([])
const loading = ref(false)
const error = ref('')
const busy = ref(false)
const showForm = ref(false)
const delTarget = ref<any>(null)
const delOpen = computed({ get: () => !!delTarget.value, set: (v: boolean) => { if (!v) delTarget.value = null } })

const form = reactive({ registrationId: '' as any, opponentRegistrationId: '' as any, round: 'F', result: 'win', scoreA: 3, scoreB: 1 })
const selectedEvent = computed(() => events.value.find((e) => String(e.id) === String(eventId.value)) || null)
const canRecord = computed(() => isStaff.value && selectedEvent.value && ['ongoing', 'finished'].includes(selectedEvent.value.status))
const canDelete = computed(() => isStaff.value)

const ROUNDS = [
  { value: 'R16', label: '16 强' },
  { value: 'QF', label: '八强' },
  { value: 'SF', label: '半决赛' },
  { value: 'F', label: '决赛' },
]
const RESULT_LABEL: Record<string, string> = { win: '胜', lose: '负', walkover: '弃权' }
const roundLabel = (r: string) => ROUNDS.find((x) => x.value === r)?.label || r

function statusPill(s: string) { return s === 'open' ? 'ok' : s === 'ongoing' ? 'accent' : s === 'finished' ? 'info' : 'warn' }
function resultPill(r: string) { return r === 'win' ? 'ok' : r === 'lose' ? 'err' : 'warn' }

async function loadEvents() {
  try {
    const res = await api<any>('/events', { query: { page: 1, pageSize: 100, sort: 'startTime', order: 'desc' } })
    events.value = res?.list || []
    const q = route.query.eventId
    if (q && events.value.some((e) => String(e.id) === String(q))) eventId.value = String(q)
    else if (!eventId.value && events.value.length) {
      // 默认展示可查看/可录入成绩的赛事（已结束/进行中优先，其次有成绩的赛事，最后回退首个）
      let chosen: any = events.value.find((e) => ['finished', 'ongoing'].includes(e.status))?.id
      if (!chosen) {
        for (const e of events.value) {
          const r = await api<any>('/results', { query: { eventId: e.id, page: 1, pageSize: 1 } }).catch(() => null)
          if ((r?.list || []).length) { chosen = e.id; break }
        }
      }
      eventId.value = String(chosen ?? events.value[0].id)
    }
  } catch (e) { error.value = errMsg(e) }
}
async function load() {
  if (!eventId.value) { results.value = []; return }
  loading.value = true; error.value = ''
  try {
    const res = await api<any>('/results', { query: { page: 1, pageSize: 100, eventId: eventId.value } })
    results.value = res?.list || []
    if (isStaff.value) {
      const rr = await api<any[]>(`/events/${eventId.value}/registrations/options`)
      regs.value = Array.isArray(rr) ? rr : []
    }
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function onEventChange() { load() }
function goLogin() { router.push({ path: '/login', query: { redirect: route.fullPath } }) }
function openCreate() {
  Object.assign(form, { registrationId: regs.value[0]?.id || '', opponentRegistrationId: '', round: 'F', result: 'win', scoreA: 3, scoreB: 1 })
  showForm.value = true
}
function onResultChange() {
  if (form.result === 'win' && form.scoreA <= form.scoreB) { form.scoreA = Math.max(form.scoreB + 1, 3); form.scoreB = 1 }
  if (form.result === 'lose' && form.scoreA >= form.scoreB) { form.scoreB = Math.max(form.scoreA + 1, 3); form.scoreA = 1 }
  if (form.result === 'walkover' && form.scoreA === form.scoreB) { form.scoreA = 3; form.scoreB = 0 }
}
async function save() {
  if (!form.registrationId) { toast('请选择参赛方（已确认报名）', 'err'); return }
  if (form.result === 'walkover' && !form.opponentRegistrationId) { toast('弃权成绩必须选择对手报名', 'err'); return }
  if (form.result === 'win' && Number(form.scoreA) <= Number(form.scoreB)) { toast('result=win 时，参赛方比分必须大于对手', 'err'); return }
  if (form.result === 'lose' && Number(form.scoreA) >= Number(form.scoreB)) { toast('result=lose 时，参赛方比分必须小于对手', 'err'); return }
  if (form.result === 'walkover' && Number(form.scoreA) === Number(form.scoreB)) { toast('弃权成绩的比分不能相等', 'err'); return }
  busy.value = true
  try {
    await api('/results', {
      method: 'POST',
      headers: { 'Idempotency-Key': uid() },
      body: {
        eventId: Number(eventId.value), registrationId: Number(form.registrationId),
        opponentRegistrationId: form.opponentRegistrationId ? Number(form.opponentRegistrationId) : null,
        round: form.round, result: form.result, scoreA: Number(form.scoreA), scoreB: Number(form.scoreB),
      },
    })
    toast('成绩已录入；对手互补记录与积分榜可随后重算')
    showForm.value = false; await load()
  } catch (e) { toastError(e) } finally { busy.value = false }
}
async function removeResult() {
  const r = delTarget.value; if (!r) return
  busy.value = true
  try {
    await api(`/results/${r.id}`, { method: 'DELETE' })
    toast('成绩记录已删除'); delTarget.value = null; await load()
  } catch (e) { toastError(e) } finally { busy.value = false }
}
function goRankings() { router.push({ path: '/rankings', query: { eventId: eventId.value } }) }

watch(eventId, () => load())
onMounted(async () => { await loadEvents(); await load() })
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">RESULTS · 比赛成绩</div>
        <h1 class="page-title">比赛成绩</h1>
        <p class="page-desc">仅「进行中 / 已结束」赛事可录入成绩，仅已确认报名的运动员可参赛。录入一条带对手的成绩时，系统自动生成互补记录；修改比分时同步对手；胜/负需与比分一致。</p>
      </div>
      <div class="page-actions">
        <select v-model="eventId" class="input" style="min-width: 270px" @change="onEventChange">
          <option value="" disabled>选择赛事</option>
          <option v-for="e in events" :key="e.id" :value="String(e.id)">{{ e.name }}（{{ EVENT_STATUS[e.status] }}）</option>
        </select>
        <button v-if="isStaff" class="btn accent" :disabled="!canRecord" @click="openCreate">＋ 录入成绩</button>
        <button class="btn" @click="goRankings">查看积分榜</button>
      </div>
    </div>

    <div v-if="!auth.token" class="notice info" style="margin-bottom: 14px">
      <span>ⓘ</span>
      <span>成绩列表可公开查看；录入 / 删除成绩需工作人员或管理员登录。 <button class="btn sm" style="margin-left: 8px" @click="goLogin">去登录</button></span>
    </div>
    <div v-if="isStaff && selectedEvent && !canRecord" class="notice warn" style="margin-bottom: 14px">
      <span>⚠</span>
      <span>当前赛事为「{{ EVENT_STATUS[selectedEvent.status] }}」，仅进行中或已结束的赛事可录入成绩。请先到「赛事管理」将赛事推进到「进行中」。</span>
    </div>

    <div class="card pad">
      <div class="section-head">
        <div>
          <div class="eyebrow">MATCH RESULTS · 成绩单</div>
          <div class="card-title" style="margin-top: 4px">{{ selectedEvent?.name || '请选择赛事' }}</div>
          <div class="card-sub" v-if="selectedEvent">{{ selectedEvent.collegeName || '—' }} · {{ EVENT_STATUS[selectedEvent.status] }} · 共 {{ results.length }} 条记录（含对手互补记录与弃权）</div>
        </div>
        <div class="right"><span class="pill info">状态机：仅报名中或进行中赛事可调整报名；成绩仅进行中/已结束可录</span></div>
      </div>
      <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
      <div v-else class="table-wrap">
        <table class="table">
          <thead><tr><th>轮次</th><th>参赛方</th><th>对手</th><th>比分</th><th>结果</th><th>录入时间</th><th v-if="canDelete" class="right">操作</th></tr></thead>
          <tbody>
            <tr v-if="loading"><td colspan="7" class="empty">加载成绩中…</td></tr>
            <tr v-else-if="!results.length"><td colspan="7" class="empty"><b>还没有成绩记录</b>赛事进入「进行中」后，工作人员可录入第一场比赛。</td></tr>
            <tr v-for="r in results" :key="r.id">
              <td><span class="pill info">{{ r.roundLabel || roundLabel(r.round) }}</span></td>
              <td><div class="cell-main">{{ r.player?.realNameMasked || '—' }}</div><div class="cell-sub">{{ r.player?.userNo || r.player?.registrationNo || '—' }} · {{ r.player?.collegeName || '—' }}</div></td>
              <td><div class="cell-main">{{ r.opponent?.realNameMasked || '—' }}</div><div class="cell-sub">{{ r.opponent?.userNo || r.opponent?.registrationNo || '—' }} · {{ r.opponent?.collegeName || '—' }}</div></td>
              <td><b class="mono" style="font-size: 14px">{{ fmtScore(r) }}</b></td>
              <td><span class="pill" :class="resultPill(r.result)">{{ RESULT_LABEL[r.result] || r.result }}</span></td>
              <td class="muted">{{ fmtTime(r.createdAt) }}</td>
              <td v-if="canDelete" class="right"><button class="btn sm danger" :disabled="busy" @click="delTarget = r">删除</button></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <Modal v-model="showForm" title="录入比赛成绩" :sub="`${selectedEvent?.name || ''} · 仅已确认报名的运动员可选`">
      <div class="form-grid">
        <div class="field"><label>参赛方（已确认报名）*</label>
          <select v-model="form.registrationId" class="input">
            <option value="" disabled>请选择参赛方</option>
            <option v-for="r in regs" :key="r.id" :value="r.id">{{ r.realNameMasked }}（{{ r.collegeName || '高校' }}）{{ r.registrationNo }}</option>
          </select>
        </div>
        <div class="field"><label>对手报名（弃权必填；其余建议填）</label>
          <select v-model="form.opponentRegistrationId" class="input">
            <option value="">不指定 / 单方记录</option>
            <option v-for="r in regs.filter((x) => x.id !== form.registrationId)" :key="r.id" :value="r.id">{{ r.realNameMasked }}（{{ r.collegeName || '高校' }}）</option>
          </select>
        </div>
        <div class="field"><label>轮次 *</label><select v-model="form.round" class="input"><option v-for="r in ROUNDS" :key="r.value" :value="r.value">{{ r.label }}</option></select></div>
        <div class="field"><label>结果 *</label><select v-model="form.result" class="input" @change="onResultChange"><option value="win">胜（win）</option><option value="lose">负（lose）</option><option value="walkover">弃权（walkover）</option></select></div>
        <div class="field"><label>参赛方比分（0–99）*</label><input v-model.number="form.scoreA" type="number" min="0" max="99" class="input" /></div>
        <div class="field"><label>对手比分（0–99）*</label><input v-model.number="form.scoreB" type="number" min="0" max="99" class="input" /></div>
      </div>
      <div class="notice" style="margin-top: 13px">
        <span>规则</span>
        <span>win：参赛方比分 &gt; 对手；lose：参赛方比分 &lt; 对手；walkover：必须指定对手且比分不相等。未指定对手或弃权时不生成对手互补记录。录入后请在「积分排名」重算该赛事榜单。</span>
      </div>
      <div class="modal-foot">
        <button class="btn" :disabled="busy" @click="showForm = false">取消</button>
        <button class="btn accent" :disabled="busy" @click="save">{{ busy ? '提交中…' : '保存成绩' }}</button>
      </div>
    </Modal>

    <ConfirmDialog v-model="delOpen" title="删除成绩记录" :message="`确认删除 ${delTarget?.player?.realNameMasked || '该'} 在「${delTarget?.roundLabel || ''}」的成绩记录（${delTarget ? fmtScore(delTarget) : ''}）？若存在对手互补记录，也会一并处理；删除后需重新计算积分榜。`" confirm-text="删除成绩" danger :busy="busy" @confirm="removeResult" />
  </div>
</template>
