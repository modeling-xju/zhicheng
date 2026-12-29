<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, errMsg, fmtTime } from '../api'
import Pager from '../components/Pager.vue'

const loading = ref(false)
const error = ref('')
const list = ref<any[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 15
const filters = reactive({ action: '', targetType: '', result: '' })

const ACTIONS = ['create', 'update', 'delete', 'activate', 'calculate', 'login', 'logout']
const TARGETS = ['users', 'universities', 'events', 'registrations', 'match_results', 'announcements', 'point_rules', 'rankings']
const TARGET_LABEL: Record<string, string> = { users: '用户', universities: '高校', events: '赛事', registrations: '报名', match_results: '成绩', announcements: '公告', point_rules: '积分规则', rankings: '积分榜' }
const ACTION_LABEL: Record<string, string> = { create: '新增', update: '修改', delete: '删除', activate: '启用', calculate: '重算', login: '登录', logout: '登出' }

async function load() {
  loading.value = true; error.value = ''
  try {
    const res = await api<any>('/audit-logs', { query: { page: page.value, pageSize, action: filters.action, targetType: filters.targetType, result: filters.result, sort: 'createdAt', order: 'desc' } })
    list.value = res?.list || []; total.value = res?.total || 0
  } catch (e) { error.value = errMsg(e) } finally { loading.value = false }
}
function search() { page.value = 1; load() }
function reset() { filters.action = ''; filters.targetType = ''; filters.result = ''; page.value = 1; load() }
function actionPill(a: string) { return ['delete', 'logout'].includes(a) ? 'err' : ['create', 'activate'].includes(a) ? 'ok' : ['calculate'].includes(a) ? 'accent' : 'info' }
onMounted(load)
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <div class="page-kicker">AUDIT TRAIL · 审计日志</div>
        <h1 class="page-title">审计日志</h1>
        <p class="page-desc">记录登录/登出、用户、高校、赛事、报名、成绩、公告、积分规则与积分榜重算等关键操作；日志仅管理员可查看，不保存口令、令牌或敏感明文。</p>
      </div>
      <div class="page-actions"><button class="btn" @click="load">↻ 刷新</button></div>
    </div>

    <div class="card pad">
      <div class="toolbar">
        <select v-model="filters.action" class="input" style="width: 130px" @change="search"><option value="">全部动作</option><option v-for="a in ACTIONS" :key="a" :value="a">{{ a }}</option></select>
        <select v-model="filters.targetType" class="input" style="width: 150px" @change="search"><option value="">全部对象</option><option v-for="t in TARGETS" :key="t" :value="t">{{ TARGET_LABEL[t] || t }}（{{ t }}）</option></select>
        <select v-model="filters.result" class="input" style="width: 110px" @change="search"><option value="">全部结果</option><option value="success">success</option><option value="ok">ok</option><option value="failure">failure</option></select>
        <button class="btn primary" @click="search">查询</button>
        <button class="btn" @click="reset">重置</button>
        <span class="small muted" style="margin-left: auto">共 {{ total }} 条日志 · 按时间倒序</span>
      </div>
      <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
      <div v-else class="table-wrap">
        <table class="table">
          <thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>对象</th><th>详情</th><th>结果</th></tr></thead>
          <tbody>
            <tr v-if="loading"><td colspan="6" class="empty">加载审计日志中…</td></tr>
            <tr v-else-if="!list.length"><td colspan="6" class="empty"><b>没有匹配的审计日志</b>调整筛选条件，或先执行一次关键操作。</td></tr>
            <tr v-for="log in list" :key="log.id">
              <td class="muted nowrap">{{ fmtTime(log.createdAt) }}</td>
              <td><div class="cell-main">{{ log.operatorMasked || ('用户 #' + (log.operatorId ?? '—')) }}</div><div class="cell-sub">ID {{ log.operatorId ?? '—' }}</div></td>
              <td><span class="pill" :class="actionPill(log.action)">{{ ACTION_LABEL[log.action] || log.action }}</span></td>
              <td><div class="cell-main">{{ TARGET_LABEL[log.targetType] || log.targetType || '—' }}</div><div class="cell-sub">{{ log.targetType }} #{{ log.targetId ?? '—' }}</div></td>
              <td style="max-width: 380px">{{ log.detail || '—' }}</td>
              <td><span class="pill" :class="log.result === 'success' || log.result === 'ok' ? 'ok' : 'err'">{{ log.result || 'success' }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
      <Pager v-if="total > pageSize" :page="page" :page-size="pageSize" :total="total" @change="(p) => { page = p; load() }" />
    </div>
  </div>
</template>
