import { useState } from 'react'
import { addDays, dayKey, keyLabel, minutes, time, today, weekday } from './time'
import { Card, title, useApp } from './ui'

const TYPES = ['technical', 'behavioral', 'system_design', 'other']
const HOUR = 52

/** Side-by-side columns for overlapping events. */
function layout(events, tz) {
  const out = []
  let group = [], ends = [], groupEnd = 0
  const flush = () => { group.forEach((e) => out.push({ ...e, lanes: ends.length })); group = []; ends = [] }
  for (const i of [...events].sort((a, b) => a.start.localeCompare(b.start))) {
    const from = minutes(i.start, tz), to = from + (new Date(i.end) - new Date(i.start)) / 6e4
    if (from >= groupEnd) flush()
    let lane = ends.findIndex((end) => end <= from)
    if (lane < 0) lane = ends.length
    ends[lane] = to
    groupEnd = Math.max(groupEnd, to)
    group.push({ ...i, from, to, lane })
  }
  flush()
  return out
}

export default function Calendar({ interviews, holidays = [], onOpen, initial = 'month', heading = 'Interview calendar' }) {
  const { tz } = useApp()
  const [view, setView] = useState(initial)
  const [anchor, setAnchor] = useState(() => today(tz))
  const [showClosed, setShowClosed] = useState(false)
  const visible = interviews.filter((i) => showClosed || !['cancelled', 'rejected'].includes(i.status))
  const on = (key) => visible.filter((i) => dayKey(i.start, tz) === key)
  const holiday = (key) => holidays.find((h) => h.day === key)?.name
  const monthStart = `${anchor.slice(0, 7)}-01`
  const first = view === 'month' ? addDays(monthStart, -weekday(monthStart)) : view === 'week' ? addDays(anchor, -weekday(anchor)) : anchor
  const days = Array.from({ length: view === 'month' ? 42 : view === 'week' ? 7 : 1 }, (_, n) => addDays(first, n))

  const step = (n) => setAnchor(view === 'month'
    ? addDays(monthStart, n > 0 ? 32 : -1).slice(0, 7) + '-01'
    : addDays(anchor, n * (view === 'week' ? 7 : 1)))
  const label = view === 'month' ? keyLabel(anchor, { month: 'long', year: 'numeric' })
    : view === 'week' ? `${keyLabel(first)} to ${keyLabel(days[6])}` : keyLabel(anchor, { weekday: 'long', day: 'numeric', month: 'long' })

  const timed = days.length <= 7 ? days.map((d) => layout(on(d), tz)) : []
  const startHour = Math.floor(Math.min(8 * 60, ...timed.flat().map((e) => e.from)) / 60)
  const endHour = Math.min(24, Math.ceil(Math.max(18 * 60, ...timed.flat().map((e) => e.to)) / 60))

  return (
    <Card title={heading} action={
      <div className="tabs" role="group" aria-label="Calendar view">
        {['day', 'week', 'month'].map((v) => <button key={v} className={v === view ? 'on' : ''} aria-pressed={v === view} onClick={() => setView(v)}>{title(v)}</button>)}
      </div>}>
      <div className="cal-bar">
        <button onClick={() => step(-1)} aria-label="Previous">‹</button>
        <button onClick={() => step(1)} aria-label="Next">›</button>
        <strong>{label}</strong>
        <button onClick={() => setAnchor(today(tz))}>Today</button>
        <label className="check"><input type="checkbox" checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)} />Show cancelled</label>
      </div>
      <div className="scroll">
        {view === 'month' ? (
          <div className="month">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <b key={d}>{d}</b>)}
            {days.map((d) => (
              <div key={d} className={`${d.slice(0, 7) !== anchor.slice(0, 7) ? 'out' : ''} ${d === today(tz) ? 'now' : ''}`}>
                <button className="daynum" onClick={() => { setAnchor(d); setView('day') }} aria-label={keyLabel(d)}>{Number(d.slice(8))}</button>
                {holiday(d) && <em>{holiday(d)}</em>}
                {on(d).slice(0, 2).map((i) => (
                  <button key={i.id} className={`chip ${i.category} ${i.status}`} onClick={() => onOpen(i)}>{time(i.start, tz)} {i.candidate.name}</button>
                ))}
                {on(d).length > 2 && <button className="link" onClick={() => { setAnchor(d); setView('day') }}>{on(d).length - 2} more</button>}
              </div>
            ))}
          </div>
        ) : (
          <div className={`timegrid ${view}`} style={{ gridTemplateColumns: `48px repeat(${days.length}, 1fr)` }}>
            <span />
            {days.map((d) => <b key={d}>{keyLabel(d)}{holiday(d) && <em>{holiday(d)}</em>}</b>)}
            <div>{Array.from({ length: endHour - startHour }, (_, n) => <span className="hour" key={n}>{String(startHour + n).padStart(2, '0')}:00</span>)}</div>
            {timed.map((events, n) => (
              <div key={days[n]} className="column" style={{ height: (endHour - startHour) * HOUR }}>
                {events.map((e) => (
                  <button key={e.id} className={`event ${e.category} ${e.status}`} onClick={() => onOpen(e)} title={`${e.candidate.name}, ${e.round_name}, ${e.panelist.name}`}
                    style={{ top: ((e.from - startHour * 60) / 60) * HOUR, height: ((e.to - e.from) / 60) * HOUR - 3, left: `${(e.lane / e.lanes) * 100}%`, width: `calc(${100 / e.lanes}% - 3px)` }}>
                    <b>{e.candidate.name}</b><span>{time(e.start, tz)} {e.round_name}</span><span>{e.panelist.name}</span>
                  </button>
                ))}
              </div>
            ))}
          </div>
        )}
      </div>
      <div className="types">
        {TYPES.map((t) => <span key={t}><i className={t} />{title(t)}</span>)}
        <span>Dashed border: awaiting confirmation</span><span>Times in {tz}</span>
      </div>
    </Card>
  )
}
