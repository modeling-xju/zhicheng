<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, errMsg, EVENT_STATUS } from '../api'

const loading = ref(false)
const error = ref('')
const events = ref<any[]>([])
const eventId = ref('')
const summary = ref<any>({})
const byCollege = ref<any[]>([])

const selectedEvent = computed(() => events.value.find((e) => String(e.id) === String(eventId.value)) || null)
const stats = computed(() => [
  { label: '参与人数', value: summary.value.participantCount ?? 0, hint: '已确认报名去重人数', accent: false },
  { label: '赛事数', value: summary.value.eventCount ?? 0, hint: eventId.value ? '当前筛选赛事' : '全部赛事', accent: false },
  { label: '高校数', value: summary.value.collegeCount ?? 0, hint: '参与高校', accent: false },
  { label: '比赛场次', value: summary.value.matchCount ?? 0, hint: '有效成绩记录', accent: true },
  { label: '胜 / 负', value: `${summary.value.winCount ?? 0} / ${summary.value.loseCount ?? 0}`, hint: '按有效成绩记录计', accent: false },
  { label: '弃权记录', value: summary.value.walkoverCount ?? 0, hint: 'result=walkover', accent: false },
])
const maxCount = computed(() => Math.max(1, ...byCollege.value.map((c) => Number(c.participantCount || 0))))
const maxPoints = computed(() => Math.max(1, ...byCollege.value.map((c) => Number(c.points || 0))))

async function loadEvents() {
  try { const res = await api<any>('/events', { query: { page: 1, pageSize: 100 } }); events.value = res?.list || [] } catch { events.value = [] }
}
async function load() {
  loading.value = true; error.value = ''
  try {
    const [s, bc] = await Promise.all([
      api<any>('/statistics/summary', { query: { eventId: eventId.value || undefined } }),
      api<any[]>('/statistics/by-college'),
    ])
    summary.value = s || {}; byCollege.value = Array.isArray(bc) ? bc : []
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function barWidth(v: number, max: number) { return `${Math.max(4, Math.round((v / max) * 100))}%` }
onMounted(async () => { await loadEvents(); await load() })
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">STATISTICS · 数据统计</div>
        <h1 class="page-title">数据统计</h1>
        <p class="page-desc">按赛事与高校汇总参赛、比赛场次与胜负；全部指标均由已确认报名与有效成绩实时计算，不使用演示占位数据。</p>
      </div>
      <div class="page-actions">
        <select v-model="eventId" class="input" style="min-width: 260px" @change="load">
          <option value="">全部赛事</option>
          <option v-for="e in events" :key="e.id" :value="String(e.id)">{{ e.name }}（{{ EVENT_STATUS[e.status] }}）</option>
        </select>
      </div>
    </div>

    <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529; margin-bottom: 14px">{{ error }}</div>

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
            <div class="eyebrow">BY COLLEGE · 高校参赛</div>
            <div class="card-title" style="margin-top: 4px">各高校参与人数</div>
          </div>
          <div class="right"><span class="small muted">{{ selectedEvent ? `摘要口径：${selectedEvent.name}` : '口径：全部赛事' }}；分高校明细为全局统计</span></div>
        </div>
        <div v-if="loading" class="loading">正在统计…</div>
        <div v-else-if="!byCollege.length" class="empty"><b>暂无高校统计</b>创建高校、用户与报名后，这里会出现对比。</div>
        <div v-else>
          <div v-for="c in byCollege" :key="c.collegeId" class="bar-row">
            <div class="name" :title="c.collegeName">{{ c.collegeName }}</div>
            <div class="track"><div class="fill" :style="{ width: barWidth(Number(c.participantCount || 0), maxCount) }"></div></div>
            <div class="v">{{ c.participantCount ?? 0 }} 人</div>
          </div>
        </div>
      </section>

      <section class="card pad">
        <div class="section-head">
          <div>
            <div class="eyebrow">BY COLLEGE · 胜场与积分</div>
            <div class="card-title" style="margin-top: 4px">高校积分贡献</div>
          </div>
        </div>
        <div v-if="loading" class="loading">正在统计…</div>
        <div v-else-if="!byCollege.length" class="empty"><b>暂无积分统计</b>录入成绩并重算积分榜后展示。</div>
        <div v-else>
          <div v-for="c in byCollege" :key="c.collegeId" class="bar-row">
            <div class="name" :title="c.collegeName">{{ c.collegeName }}</div>
            <div class="track"><div class="fill" :style="{ width: barWidth(Number(c.points || 0), maxPoints), background: 'linear-gradient(90deg, #b4462f, #d9a45c)' }"></div></div>
            <div class="v">{{ c.points ?? 0 }} 分</div>
          </div>
          <div class="divider"></div>
          <div class="table-wrap">
            <table class="table">
              <thead><tr><th>高校</th><th class="num">人数</th><th class="num">胜场</th><th class="num">积分</th></tr></thead>
              <tbody>
                <tr v-for="c in byCollege" :key="c.collegeId">
                  <td>{{ c.collegeName }}</td><td class="num">{{ c.participantCount ?? 0 }}</td><td class="num">{{ c.winCount ?? 0 }}</td><td class="num"><b>{{ c.points ?? 0 }}</b></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>

    <div class="notice info" style="margin-top: 16px"><span>ⓘ</span><span>统计口径：比赛场次 = 有效成绩记录数（含对手互补记录，不含已删除）；胜/负/弃权按成绩的 result 字段计数；参与人数 = 已确认且有效的报名去重人数；高校积分 = 该高校选手当前榜单积分合计。</span></div>
  </div>
</template>
