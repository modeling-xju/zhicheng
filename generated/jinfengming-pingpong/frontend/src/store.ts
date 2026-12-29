import { reactive, computed } from 'vue'
import { api, getToken, setToken, getStoredUser, setStoredUser, errMsg } from './api'

export interface ToastItem { id: number; type: 'ok' | 'err' | 'info'; text: string }

export const auth = reactive<{ token: string; user: any | null; ready: boolean }>({
  token: getToken(),
  user: getStoredUser(),
  ready: false,
})

export const isAuthed = computed(() => !!auth.token)
export const role = computed(() => auth.user?.role || '')
export const isAdmin = computed(() => auth.user?.role === 'admin')
export const isStaff = computed(() => auth.user?.role === 'staff' || auth.user?.role === 'admin')

export const toasts = reactive<ToastItem[]>([])
let toastSeq = 0
export function toast(text: string, type: ToastItem['type'] = 'ok', timeout = 3200) {
  const item: ToastItem = { id: ++toastSeq, type, text }
  toasts.push(item)
  window.setTimeout(() => {
    const i = toasts.findIndex((t) => t.id === item.id)
    if (i >= 0) toasts.splice(i, 1)
  }, timeout)
}
export function toastError(e: unknown) {
  toast(errMsg(e), 'err', 4200)
}

export function applyAuth(token: string, user: any) {
  auth.token = token
  auth.user = user
  setToken(token)
  setStoredUser(user)
}

export function clearAuth() {
  auth.token = ''
  auth.user = null
  setToken('')
  setStoredUser(null)
}

export async function fetchMe(): Promise<boolean> {
  if (!getToken()) { auth.ready = true; return false }
  try {
    const me = await api<any>('/auth/me')
    // /auth/me 可能返回 user 对象或 { user, ... }，两者都兼容
    const u = me?.user ?? me
    auth.token = getToken()
    auth.user = u
    setStoredUser(u)
    auth.ready = true
    return true
  } catch {
    clearAuth()
    auth.ready = true
    return false
  }
}

export async function login(username: string, password: string) {
  const data = await api<any>('/auth/login', { method: 'POST', body: { username, password } })
  applyAuth(data.token, data.user)
  return data
}

export async function logout() {
  try { await api('/auth/logout', { method: 'POST' }) } catch { /* ignore */ }
  clearAuth()
}
