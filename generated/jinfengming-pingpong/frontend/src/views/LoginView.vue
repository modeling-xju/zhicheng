<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { login, fetchMe, toastError } from '../store'
import { errMsg } from '../api'

const route = useRoute()
const router = useRouter()
const username = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')

const demos = [
  { u: 'admin01', p: 'Demo@2026', label: '系统管理员', ico: '管' },
  { u: 'staff01', p: 'Demo@2026', label: '赛事工作人员', ico: '工' },
  { u: 'athlete01', p: 'Demo@2026', label: '普通用户（运动员）', ico: '运' },
]

onMounted(async () => {
  if (localStorage.getItem('pp_token')) {
    const ok = await fetchMe()
    if (ok) router.replace((route.query.redirect as string) || '/dashboard')
  }
})

async function submit() {
  error.value = ''
  if (!username.value.trim() || !password.value) { error.value = '请输入账号与口令'; return }
  busy.value = true
  try {
    await login(username.value.trim(), password.value)
    const redirect = (route.query.redirect as string) || '/dashboard'
    router.replace(redirect)
  } catch (e) {
    error.value = errMsg(e)
  } finally {
    busy.value = false
  }
}

function fill(d: { u: string; p: string }) {
  username.value = d.u
  password.value = d.p
  error.value = ''
  document.getElementById('login-password')?.focus()
}

function pub(path: string) { router.push(path) }
</script>

<template>
  <div class="login-page">
    <section class="login-art">
      <div class="brand">
        <div class="brand-seal">乒</div>
        <div>
          <div class="brand-name">球弈</div>
          <div class="brand-sub">Pingpong League · 2026</div>
        </div>
      </div>
      <h1>让每一场比赛，<br />都<em>有据可循</em>。</h1>
      <p class="lead">
        面向高校的乒乓球赛事管理系统：从高校与参赛人员档案、赛事发布与报名，到成绩录入、积分排名和赛事公告，一条链路走完。
      </p>
      <div class="login-steps">
        <div class="login-step"><b>05</b><span>业务模块</span></div>
        <div class="login-step"><b>07</b><span>核心实体</span></div>
        <div class="login-step"><b>03</b><span>用户角色</span></div>
        <div class="login-step"><b>0.1.0</b><span>当前版本</span></div>
      </div>
      <div class="foot">
        「球」落定，分才有意义。 · 本地演示环境 · 种子账号口令均为 Demo@2026
      </div>
    </section>

    <section class="login-panel">
      <div class="login-card">
        <div class="page-kicker">ENTER THE COURT</div>
        <h2>登录球弈</h2>
        <p class="sub">使用账号口令进入；不同角色进入后看到的菜单与操作不同。</p>

        <form class="form-stack" @submit.prevent="submit">
          <div class="field">
            <label for="login-username">账号</label>
            <input id="login-username" v-model="username" class="input" autocomplete="username" placeholder="如 admin01 / staff01 / athlete01" />
          </div>
          <div class="field">
            <label for="login-password">口令</label>
            <input id="login-password" v-model="password" class="input" type="password" autocomplete="current-password" placeholder="请输入口令（种子账号为 Demo@2026）" />
          </div>
          <div v-if="error" class="notice" style="background: #fae9e5; border-color: #eecdc6; color: #8c3529">{{ error }}</div>
          <button class="btn primary" type="submit" :disabled="busy" style="height: 44px; width: 100%; font-size: 14px; margin-top: 4px">
            {{ busy ? '正在验证…' : '进入赛事工作台 →' }}
          </button>
        </form>

        <div class="demo-box">
          <span class="eyebrow">演示账号 · 一键填入</span>
          <div class="demo-row">
            <button v-for="d in demos" :key="d.u" type="button" class="demo-btn" @click="fill(d)">
              <span class="avatar" style="width: 22px; height: 22px; font-size: 10px">{{ d.ico }}</span>
              <span>{{ d.label }}</span>
              <span class="mono muted">{{ d.u }}</span>
            </button>
          </div>
        </div>

        <div class="login-links">
          <a href="#/events" @click.prevent="pub('/events')">先看看赛事（公开）</a>
          <a href="#/rankings" @click.prevent="pub('/rankings')">积分排名（公开）</a>
          <a href="#/announcements" @click.prevent="pub('/announcements')">赛事公告（公开）</a>
        </div>
      </div>
    </section>
  </div>
</template>
