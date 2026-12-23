const KEY = 'ta-session'
export const session = {
  get: () => JSON.parse(sessionStorage.getItem(KEY) || 'null'),
  set: (v) => (v ? sessionStorage.setItem(KEY, JSON.stringify(v)) : sessionStorage.removeItem(KEY)),
}

const REASONS = {
  in_past: 'that time has passed', double_booking: 'the panelist is already booked', buffer: 'too close to another interview',
  daily_capacity: 'the daily limit is reached', weekly_capacity: 'the weekly limit is reached', holiday: 'it is a business holiday',
  outside_availability: 'outside the panelist’s availability', calendar_block: 'the panelist has blocked that time',
  skill_mismatch: 'the panelist lacks the skill', level_mismatch: 'the panelist’s level is too low',
  candidate_conflict: 'the candidate is busy then', not_reschedulable: 'this interview can no longer be moved',
}

function message(body, status) {
  if (body.reasons) return `Can’t schedule: ${body.reasons.map((r) => REASONS[r] || r).join(', ')}.`
  if (Array.isArray(body.detail)) return body.detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join('; ')
  return body.detail || `Request failed (${status}). Check that the backend is running.`
}

export async function api(path, { method = 'GET', body, params, blob } = {}) {
  const query = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null))}` : ''
  const token = session.get()?.token
  const res = await fetch(`/api${path}${query}`, {
    method,
    headers: { ...(body && { 'Content-Type': 'application/json' }), ...(token && { Authorization: `Bearer ${token}` }) },
    body: body && JSON.stringify(body),
  })
  if (res.status === 401 && path !== '/auth/login') window.dispatchEvent(new Event('ta-logout'))
  if (!res.ok) throw new Error(message(await res.json().catch(() => ({})), res.status))
  if (res.status === 204) return null
  return blob ? res.blob() : res.json()
}
