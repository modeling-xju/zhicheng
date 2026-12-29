const TOKEN_KEY = 'pp_token'
const USER_KEY = 'pp_user'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}
export function setToken(token: string) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}
export function getStoredUser(): any | null {
  try { return JSON.parse(localStorage.getItem(USER_KEY) || 'null') } catch { return null }
}
export function setStoredUser(user: any | null) {
  if (user) localStorage.setItem(USER_KEY, JSON.stringify(user))
  else localStorage.removeItem(USER_KEY)
}

export class ApiError extends Error {
  status: number
  code: number
  traceId: string
  constructor(message: string, status: number, code = -1, traceId = '') {
    super(message)
    this.status = status
    this.code = code
    this.traceId = traceId
  }
}

export interface RequestOptions {
  method?: string
  body?: any
  query?: Record<string, any>
  silent?: boolean
  headers?: Record<string, string>
}

function buildQuery(query?: Record<string, any>): string {
  if (!query) return ''
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === '') continue
    params.set(k, String(v))
  }
  const s = params.toString()
  return s ? `?${s}` : ''
}

export async function api<T = any>(path: string, options: RequestOptions = {}): Promise<T> {
  const token = getToken()
  const headers: Record<string, string> = { Accept: 'application/json', ...(options.headers || {}) }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers['Authorization'] = `Bearer ${token}`
  const res = await fetch(`/api${path}${buildQuery(options.query)}`, {
    method: options.method || 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  let payload: any = null
  try { payload = await res.json() } catch { /* empty body */ }
  if (!res.ok || (payload && typeof payload.code === 'number' && payload.code !== 0)) {
    if (res.status === 401 && !path.startsWith('/auth/login')) {
      setToken('')
      setStoredUser(null)
      if (!location.hash.startsWith('#/login')) location.hash = `#/login?redirect=${encodeURIComponent(location.hash.slice(1) || '/')}`
    }
    const msg = payload?.message || `请求失败（HTTP ${res.status}）`
    throw new ApiError(msg, res.status, payload?.code ?? res.status, payload?.traceId || '')
  }
  return (payload?.data ?? payload) as T
}

export function errMsg(e: unknown): string {
  if (e instanceof ApiError) return e.message
  if (e instanceof Error) return e.message
  return '操作失败，请稍后重试'
}

export const errorTrace = (e: unknown): string => (e instanceof ApiError ? e.traceId : '')

// ---- domain helpers -------------------------------------------------------
export const ROLE_LABEL: Record<string, string> = {
  admin: '系统管理员',
  staff: '赛事工作人员',
  athlete: '普通用户（运动员）',
}
export const ROLE_OPTIONS = [
  { value: 'admin', label: '系统管理员' },
  { value: 'staff', label: '赛事工作人员' },
  { value: 'athlete', label: '普通用户（运动员）' },
]
export const EVENT_STATUS: Record<string, string> = {
  draft: '草稿',
  open: '报名中',
  ongoing: '进行中',
  finished: '已结束',
}
export const REG_STATUS: Record<string, string> = {
  pending: '待确认',
  confirmed: '已确认',
  cancelled: '已取消',
}
export const ROUND_LABEL: Record<string, string> = {
  R16: '16 强',
  QF: '八强',
  SF: '半决赛',
  F: '决赛',
}
export const ANN_STATUS: Record<string, string> = {
  draft: '草稿',
  published: '已发布',
  archived: '已归档',
}
export const uid = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`

export function fmtTime(value: any): string {
  if (!value) return '—'
  const s = String(value)
  const d = new Date(s)
  if (Number.isNaN(d.getTime())) return s
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
export function fmtDate(value: any): string {
  if (!value) return '—'
  const d = new Date(String(value))
  if (Number.isNaN(d.getTime())) return String(value)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
export function fmtScore(r: any): string {
  if (r?.isWalkover) return '弃权'
  return `${r?.scoreA ?? '-'} : ${r?.scoreB ?? '-'}`
}
