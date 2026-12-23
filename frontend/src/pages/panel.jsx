import { CalendarCheck, CheckCircle2, Gauge, Layers, MessageSquare } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { InterviewTable, upcoming, UpcomingList } from '../interviews'
import { addDays, dateTime, dayKey, keyLabel, time, today, weekday, zonedToIso } from '../time'
import { Badge, Card, Empty, Form, Kpi, Load, Table, useApp, useLoad } from '../ui'
import { NotificationList } from './notifications'

export function Dashboard() {
  const { tz, open, go } = useApp()
  const data = useLoad(() => Promise.all([api('/dashboard'), api('/interviews')]), [])
  const [day, setDay] = useState(today(tz))
  const monday = addDays(today(tz), -weekday(today(tz)))
  return (
    <Load of={data}>{([k, items]) => {
      const onDay = items.filter((i) => dayKey(i.start, tz) === day && !['cancelled', 'rejected'].includes(i.status))
      return (
        <>
          <div className="kpis">
            <Kpi icon={CalendarCheck} label="Upcoming interviews" value={k.upcoming} />
            <Kpi icon={CheckCircle2} label="Completed interviews" value={k.completed} tone="green" />
            <Kpi icon={Gauge} label="Utilization this week" value={`${k.utilization}%`} tone="purple" />
            <Kpi icon={Layers} label="Remaining this week" value={`${k.weekly_remaining} slots`} note={`${k.daily_remaining} today`} />
            <Kpi icon={MessageSquare} label="Pending feedback" value={k.pending_feedback} tone="amber" />
          </div>
          <div className="split">
            <Card title="My schedule" action={<button className="link" onClick={() => go('calendar')}>View calendar</button>}>
              <div className="week">
                {Array.from({ length: 7 }, (_, n) => addDays(monday, n)).map((d) => (
                  <button key={d} className={d === day ? 'on' : ''} onClick={() => setDay(d)}>
                    {keyLabel(d, { weekday: 'short' })}<b>{Number(d.slice(8))}</b>
                  </button>
                ))}
              </div>
              {onDay.length ? (
                <ul className="rows">{onDay.map((i) => (
                  <li key={i.id}><button onClick={() => open(i.id)}>
                    <span><b>{time(i.start, tz)} to {time(i.end, tz)}</b><small>{i.job_title}</small></span>
                    <span><b>{i.candidate.name}</b><small>{i.round_name}</small></span><Badge value={i.status} />
                  </button></li>
                ))}</ul>
              ) : <Empty>Nothing scheduled this day.</Empty>}
              <h3>Upcoming interviews</h3>
              <UpcomingList items={upcoming(items).slice(0, 4)} onOpen={(i) => open(i.id)} />
            </Card>
            <div className="stack">
              <Card title="Quick actions">
                <div className="stack">
                  <button onClick={() => go('availability')}>Update availability</button>
                  <button onClick={() => go('calendar')}>View my calendar</button>
                  <button onClick={() => go('feedback')}>Submit feedback</button>
                </div>
              </Card>
              <Card title="Recent notifications" action={<button className="link" onClick={() => go('notifications')}>View all</button>}>
                <NotificationList limit={4} />
              </Card>
            </div>
          </div>
        </>
      )
    }}</Load>
  )
}

export const Interviews = () => <InterviewTable heading="My interviews" />

export function Feedback() {
  return (
    <>
      <InterviewTable heading="Waiting for your feedback"
        filter={(i) => ['accepted', 'completed'].includes(i.status) && !i.has_feedback && new Date(i.end) < new Date()} />
      <InterviewTable heading="Submitted feedback" filter={(i) => i.has_feedback} />
    </>
  )
}

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

function Weekly({ initial, tz }) {
  const { act } = useApp()
  const [windows, set] = useState(() => initial.map((w) => ({ ...w, start_time: w.start_time.slice(0, 5), end_time: w.end_time.slice(0, 5) })))
  const patch = (w, change) => set(windows.map((x) => (x === w ? { ...x, ...change } : x)))
  return (
    <Card title={`Weekly availability (${tz})`} action={
      <button className="primary" onClick={() => act(() => api('/me/availability', { method: 'PUT', body: windows }), 'Availability saved')}>Save availability</button>}>
      {DAYS.map((name, d) => (
        <div className="day" key={name}>
          <b>{name}</b>
          <div>
            {windows.filter((w) => w.weekday === d).map((w, n) => (
              <span key={n} className="window">
                <input type="time" aria-label={`${name} start`} value={w.start_time} onChange={(e) => patch(w, { start_time: e.target.value })} />
                to
                <input type="time" aria-label={`${name} end`} value={w.end_time} onChange={(e) => patch(w, { end_time: e.target.value })} />
                <button className="link" onClick={() => set(windows.filter((x) => x !== w))}>Remove</button>
              </span>
            ))}
            <button className="link" onClick={() => set([...windows, { weekday: d, start_time: '09:00', end_time: '17:00' }])}>Add hours</button>
          </div>
        </div>
      ))}
    </Card>
  )
}

export function Availability() {
  const { user, tz, act, bump, toast } = useApp()
  const data = useLoad(() => api(`/panelists/${user.id}/calendar`), [])
  const [round, setRound] = useState(0)
  return (
    <Load of={data}>{(c) => (
      <div className="split">
        <Weekly key={JSON.stringify(c.availability)} initial={c.availability} tz={c.timezone} />
        <div className="stack">
          <Card title="Interview capacity">
            <Form key={`${c.daily_cap}-${c.weekly_cap}`} initial={c} submit="Save capacity" fields={[
              { name: 'daily_cap', label: 'Maximum per day', type: 'number', min: 1, max: 40 },
              { name: 'weekly_cap', label: 'Maximum per week', type: 'number', min: 1, max: 40 },
            ]} onSubmit={async (body) => { await api('/me/capacity', { method: 'PUT', body }); toast('Capacity saved'); bump() }} />
          </Card>
          <Card title="Block time">
            <Form key={round} submit="Add block" fields={[
              { name: 'start', label: `Starts (${tz})`, type: 'datetime-local' }, { name: 'end', label: 'Ends', type: 'datetime-local' },
              { name: 'reason', label: 'Reason', maxLength: 200 },
            ]} onSubmit={async (v) => {
              await api('/me/blocks', { method: 'POST', body: { start: zonedToIso(v.start, tz), end: zonedToIso(v.end, tz), reason: v.reason } })
              setRound(round + 1); toast('Time blocked'); bump()
            }} />
          </Card>
          <Card title="Calendar blocks">
            <Table empty="No blocks." rows={c.blocks.filter((b) => new Date(b.end) > new Date())} columns={[
              ['From', (b) => dateTime(b.start, tz)], ['To', (b) => dateTime(b.end, tz)], ['Reason', (b) => b.reason],
              ['', (b) => <button className="link" onClick={() => act(() => api(`/me/blocks/${b.id}`, { method: 'DELETE' }), 'Block removed')}>Remove</button>],
            ]} />
          </Card>
        </div>
      </div>
    )}</Load>
  )
}
