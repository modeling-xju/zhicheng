<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { auth, isAdmin, isStaff, logout, toasts, clearAuth } from './store'

const route = useRoute()
const router = useRouter()
const drawerOpen = ref(false)
const userMenu = ref(false)

const isLogin = computed(() => route.path === '/login')
const roleLabel = computed(() => ({ admin: '系统管理员', staff: '赛事工作人员', athlete: '普通用户（运动员）' }[auth.user?.role as string] || '访客'))
const avatarText = computed(() => (auth.user?.username || '访').slice(0, 1).toUpperCase())

const nav = computed(() => {
  const base = [
    { group: '总览', items: [{ to: '/dashboard', label: '工作台', ico: '◈', num: '01' }] },
    {
      group: '赛事业务',
      items: [
        { to: '/events', label: '赛事管理', ico: '⚑', num: '02' },
        { to: '/registrations', label: '报名管理', ico: '✎', num: '03' },
        { to: '/results', label: '比赛成绩', ico: '◎', num: '04' },
        { to: '/rankings', label: '积分排名', ico: '▲', num: '05' },
        { to: '/announcements', label: '赛事公告', ico: '☰', num: '06' },
      ],
    },
    {
      group: '基础数据',
      items: [
        { to: '/colleges', label: '高校信息', ico: '⌂', num: '07' },
        { to: '/statistics', label: '数据统计', ico: '∿', num: '08' },
      ],
    },
  ]
  if (isAdmin.value || isStaff.value) {
    // 管理员/工作人员也常看积分规则；用户与审计仅管理员
    if (isAdmin.value) {
      base.push({
        group: '系统管理',
        items: [
          { to: '/users', label: '用户管理', ico: '☺', num: '09' },
          { to: '/point-rules', label: '积分规则', ico: '§', num: '10' },
          { to: '/audit-logs', label: '审计日志', ico: '▤', num: '11' },
        ],
      })
    } else {
      base.push({
        group: '系统管理',
        items: [{ to: '/point-rules', label: '积分规则', ico: '§', num: '10' }],
      })
    }
  }
  base.push({ group: '账户', items: [{ to: '/profile', label: '个人中心', ico: '◉', num: '12' }] })
  return base
})

watch(() => route.fullPath, () => { drawerOpen.value = false; userMenu.value = false })

async function onLogout() {
  await logout()
  userMenu.value = false
  router.push('/login')
}
function goLogin() {
  router.push({ path: '/login', query: { redirect: route.fullPath } })
}
</script>

<template>
  <router-view v-if="isLogin" />
  <div v-else class="shell">
    <aside class="sidebar" :class="{ open: drawerOpen }">
      <router-link to="/dashboard" class="brand">
        <div class="brand-seal">乒</div>
        <div>
          <div class="brand-name">球弈</div>
          <div class="brand-sub">Pingpong League</div>
        </div>
      </router-link>

      <div class="side-note" style="padding: 0 6px">
        高校乒乓球赛事管理系统<br />5 大模块 · 7 类实体 · 3 种角色
      </div>

      <nav class="nav-group" v-for="g in nav" :key="g.group">
        <div class="nav-label">{{ g.group }}</div>
        <router-link v-for="it in g.items" :key="it.to" :to="it.to" class="nav-item" :class="{ active: route.path === it.to || route.path.startsWith(it.to + '/') }">
          <span class="ico">{{ it.ico }}</span>
          <span>{{ it.label }}</span>
          <span class="num">{{ it.num }}</span>
        </router-link>
      </nav>

      <div class="sidebar-foot">
        <div v-if="auth.token" class="user-pill" style="background: rgba(255,255,255,0.07); border-color: rgba(255,255,255,0.12); color: #f0ead8">
          <div class="avatar accent">{{ avatarText }}</div>
          <div class="user-meta">
            <b>{{ auth.user?.username }}</b>
            <small style="color: #a9b6a6">{{ roleLabel }}</small>
          </div>
        </div>
        <button v-else class="btn sm" style="background: rgba(255,255,255,0.08); border-color: rgba(255,255,255,0.16); color: #f3eddc" @click="goLogin">登录 / 体验账号</button>
        <div class="side-note">本地演示环境 · 成绩录入即积分重算</div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <button class="menu-btn" aria-label="打开菜单" @click="drawerOpen = !drawerOpen">☰</button>
        <div class="crumb">
          <span>球弈</span>
          <span>/</span>
          <span class="hide-sm">高校乒乓球赛事</span>
          <span class="hide-sm">/</span>
          <b>{{ (route.meta as any).title || '工作台' }}</b>
        </div>
        <div class="topbar-spacer"></div>
        <router-link to="/events" class="btn sm ghost" style="text-decoration: none">赛事一览</router-link>
        <template v-if="auth.token">
          <div class="user-pill" @click="userMenu = !userMenu">
            <div class="avatar accent">{{ avatarText }}</div>
            <div class="user-meta">
              <b>{{ auth.user?.realNameMasked || auth.user?.username || '用户' }}</b>
              <small>{{ roleLabel }}</small>
            </div>
            <span style="color: var(--muted)">▾</span>
          </div>
          <div v-if="userMenu" class="card pad" style="position: absolute; right: 32px; top: 58px; width: 190px; z-index: 50; padding: 10px; box-shadow: 0 18px 40px rgba(0,0,0,0.14)">
            <router-link to="/profile" class="nav-item" style="color: var(--ink); padding: 8px 9px">个人中心</router-link>
            <button class="nav-item" style="width: 100%; color: var(--ink); background: transparent; border: none; padding: 8px 9px; text-align: left" @click="onLogout">退出登录</button>
          </div>
        </template>
        <button v-else class="btn sm primary" @click="goLogin">登录</button>
      </header>
      <main class="content">
        <router-view />
      </main>
    </div>
  </div>

  <div class="toast-stack" aria-live="polite">
    <div v-for="t in toasts" :key="t.id" class="toast" :class="t.type">{{ t.text }}</div>
  </div>
</template>
