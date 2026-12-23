// Instants arrive as UTC; "date keys" are YYYY-MM-DD strings in the viewer's working timezone.
const fmt = (iso, tz, options) => new Intl.DateTimeFormat('en-GB', { timeZone: tz, ...options }).format(new Date(iso))
export const time = (iso, tz) => fmt(iso, tz, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
export const date = (iso, tz) => fmt(iso, tz, { weekday: 'short', day: 'numeric', month: 'short' })
export const dateTime = (iso, tz) => `${date(iso, tz)}, ${time(iso, tz)}`
export const dayKey = (iso, tz) =>
  new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(iso))
export const today = (tz) => dayKey(new Date(), tz)
export const addDays = (key, n) => new Date(Date.parse(`${key}T00:00:00Z`) + n * 864e5).toISOString().slice(0, 10)
export const weekday = (key) => (new Date(`${key}T00:00:00Z`).getUTCDay() + 6) % 7 // Monday = 0
export const keyLabel = (key, options = { weekday: 'short', day: 'numeric', month: 'short' }) => fmt(`${key}T12:00:00Z`, 'UTC', options)
export const minutes = (iso, tz) => time(iso, tz).split(':').reduce((h, m) => h * 60 + Number(m), 0)

/** "2027-01-05T10:00" as wall time in tz -> UTC ISO string. */
export function zonedToIso(local, tz) {
  const guess = Date.parse(`${local}:00Z`)
  const offset = (ts) => Date.parse(`${dayKey(ts, tz)}T${time(ts, tz)}:00Z`) - ts
  return new Date(guess - offset(guess - offset(guess))).toISOString()
}
