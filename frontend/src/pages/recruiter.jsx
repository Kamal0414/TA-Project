import { CalendarCheck, CalendarClock, CheckCircle2, Clock, Timer, XCircle } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import Calendar from '../calendar'
import { InterviewTable, SlotPicker, upcoming, UpcomingList } from '../interviews'
import { addDays, dateTime, keyLabel, today, weekday } from '../time'
import { Card, Empty, Form, Kpi, Load, Meter, Modal, Table, useApp, useLoad } from '../ui'

export function CalendarPage({ initial = 'month' }) {
  const { open } = useApp()
  const data = useLoad(() => Promise.all([api('/interviews'), api('/holidays')]), [])
  return <Load of={data}>{([items, holidays]) => <Calendar interviews={items} holidays={holidays} initial={initial} onOpen={(i) => open(i.id)} />}</Load>
}

export function Dashboard() {
  const { open, go } = useApp()
  const kpis = useLoad(() => api('/dashboard'), [])
  const list = useLoad(() => api('/interviews'), [])
  return (
    <>
      <Load of={kpis}>{(k) => (
        <div className="kpis">
          <Kpi icon={CalendarCheck} label="Today’s interviews" value={k.today} />
          <Kpi icon={Clock} label="Upcoming interviews" value={k.upcoming} />
          <Kpi icon={CalendarClock} label="Pending confirmations" value={k.pending_confirmations} tone="amber" />
          <Kpi icon={XCircle} label="Total cancellations" value={k.cancelled} tone="red" />
          <Kpi icon={CheckCircle2} label="Completed interviews" value={k.completed} tone="green" />
          <Kpi icon={Timer} label="Avg scheduling turnaround" value={k.turnaround_hours == null ? null : `${k.turnaround_hours} h`} tone="purple" />
        </div>
      )}</Load>
      <div className="split">
        <CalendarPage initial="day" />
        <Card title="Upcoming interviews" action={<button className="link" onClick={() => go('interviews')}>View all</button>}>
          <Load of={list}>{(items) => <UpcomingList items={upcoming(items).slice(0, 6)} onOpen={(i) => open(i.id)} />}</Load>
          <button className="primary block" onClick={() => go('search')}>Book an interview</button>
        </Card>
      </div>
    </>
  )
}

export const Interviews = () => <InterviewTable heading="All interviews" />

export function PanelistCalendar({ person, onClose }) {
  const { tz } = useApp()
  const data = useLoad(() => api(`/panelists/${person.id}/calendar`), [person.id])
  return (
    <Modal heading={`${person.name}’s calendar`} onClose={onClose}>
      <Load of={data}>{(c) => (
        <>
          <h3>Weekly availability ({c.timezone})</h3>
          <ul>{c.availability.sort((a, b) => a.weekday - b.weekday).map((w, n) => (
            <li key={n}>{keyLabel(addDays('2027-01-04', w.weekday), { weekday: 'long' })}: {w.start_time.slice(0, 5)} to {w.end_time.slice(0, 5)}</li>
          ))}</ul>
          <h3>Coming up (times in {tz})</h3>
          <Table empty="Nothing booked." rows={[...upcoming(c.interviews).map((i) => ({ ...i, what: `${i.round_name} with ${i.candidate.name}` })),
            ...c.blocks.filter((b) => new Date(b.end) > new Date()).map((b) => ({ ...b, id: `b${b.id}`, what: b.reason }))].sort((a, b) => a.start.localeCompare(b.start))}
            columns={[['When', (r) => dateTime(r.start, tz)], ['What', (r) => r.what]]} />
        </>
      )}</Load>
    </Modal>
  )
}

export function Search() {
  const { tz, toast, bump } = useApp()
  const refs = useLoad(() => Promise.all([api('/skills'), api('/candidates'), api('/requisitions')]), [])
  const monday = today(tz)
  const [q, setQ] = useState({ skill: '', level: 1, round: '', candidate: '', from: monday, to: addDays(monday, weekday(monday) > 3 ? 17 : 13), min: 1 })
  const [found, setFound] = useState()
  const [person, setPerson] = useState()
  const [slot, setSlot] = useState()
  const [viewing, setViewing] = useState()
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const reset = () => { setFound(); setPerson(); setSlot(); setError('') }
  const change = (patch) => { setQ({ ...q, ...patch }); if (!('candidate' in patch)) reset(); else { setSlot(); setError('') } }

  return (
    <Load of={refs}>{([skills, candidates, jobs]) => {
      const rounds = jobs.filter((j) => j.is_open).flatMap((j) => j.rounds.map((r) => ({ ...r, job: j.title })))
      const skill = Number(q.skill || rounds[0]?.skill_id || skills[0]?.id)
      const matching = rounds.filter((r) => r.skill_id === skill && r.level <= q.level)
      const round = rounds.find((r) => r.id === Number(q.round))

      async function search(e) {
        e?.preventDefault()
        setBusy(true); reset()
        try {
          const people = await api('/panelists', { params: { skill_id: skill, level: q.level } })
          const results = await Promise.all(people.map(async (p) => ({ ...p, slots: await api('/slots', { params: {
            skill_id: skill, level: q.level, duration: round?.duration_minutes, panelist_id: p.id, candidate_id: q.candidate,
            date_from: q.from, date_to: q.to, min_remaining: q.min, limit: 500 } }) })))
          const list = results.filter((p) => p.slots.length).sort((a, b) => a.utilization - b.utilization)
          setFound(list); setPerson(list[0]?.id)
        } catch (err) { setError(err.message) }
        setBusy(false)
      }
      async function book() {
        setBusy(true); setError('')
        try {
          await api('/interviews', { method: 'POST', body: { candidate_id: Number(q.candidate), round_id: round.id, panelist_id: slot.panelist_id, start: slot.start } })
          toast('Interview booked. Awaiting the panelist’s confirmation.'); reset(); bump()
        } catch (err) { setError(err.message) }
        setBusy(false)
      }
      const chosen = found?.find((p) => p.id === person)
      return (
        <div className="booking">
          <Card title="Search criteria">
            <form className="form" onSubmit={search}>
              <label>Candidate
                <select value={q.candidate} onChange={(e) => change({ candidate: e.target.value })}>
                  <option value="">Choose a candidate</option>
                  {candidates.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
              <button type="button" className="link" onClick={() => setAdding(true)}>Add a new candidate</button>
              <label>Technology or skill
                <select value={skill} onChange={(e) => change({ skill: e.target.value, round: '' })}>
                  {skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </label>
              <label>Interview level
                <select value={q.level} onChange={(e) => change({ level: Number(e.target.value), round: '' })}>
                  {['Junior', 'Mid', 'Senior', 'Lead'].map((l, n) => <option key={l} value={n + 1}>{l}</option>)}
                </select>
              </label>
              <label>Job round
                <select value={q.round} onChange={(e) => {
                  const r = rounds.find((x) => x.id === Number(e.target.value))
                  change(r ? { round: r.id, skill: r.skill_id, level: Math.max(q.level, r.level) } : { round: '' })
                }}>
                  <option value="">Choose a round</option>
                  {(matching.length ? matching : rounds).map((r) => <option key={r.id} value={r.id}>{r.job}: {r.name}</option>)}
                </select>
              </label>
              <label>From<input type="date" required value={q.from} min={today(tz)} onChange={(e) => change({ from: e.target.value })} /></label>
              <label>To<input type="date" required value={q.to} min={q.from} max={q.from && addDays(q.from, 31)} onChange={(e) => change({ to: e.target.value })} /></label>
              <label>Minimum remaining weekly capacity<input type="number" min="1" max="10" value={q.min} onChange={(e) => change({ min: e.target.value })} /></label>
              <button className="primary" disabled={busy}>Search panels</button>
            </form>
          </Card>
          <Card title={found ? `Available panelists (${found.length} found)` : 'Available panelists'}>
            {!found && <Empty>{busy ? 'Searching…' : 'Set your criteria, then search panels.'}</Empty>}
            {found?.length === 0 && <Empty>No one is free with that skill and level. Widen the dates or lower the level.</Empty>}
            {found?.map((p, n) => (
              <div key={p.id} className={`person ${p.id === person ? 'on' : ''}`}>
                <button className="pick" aria-pressed={p.id === person} onClick={() => { setPerson(p.id); setSlot() }}>
                  <span className="avatar">{p.name.split(' ').map((w) => w[0]).join('')}</span>
                  <span><b>{p.name}</b><small>{p.skills.map((s) => s.name).join(', ')}</small>{n === 0 && <small className="good">Recommended: lowest load</small>}</span>
                </button>
                <Meter value={p.utilization} />
                <button onClick={() => setViewing(p)}>View calendar</button>
              </div>
            ))}
          </Card>
          <Card title="Available slots">
            {chosen ? <SlotPicker key={chosen.id} slots={chosen.slots} value={slot} onPick={setSlot} /> : <Empty>Choose a panelist to see open times.</Empty>}
            {error && <div className="notice error" role="alert">{error}</div>}
            {chosen && (!q.candidate || !round) && <p className="hint">Choose a candidate and a job round to book.</p>}
            <button className="primary block" disabled={!slot || !q.candidate || !round || busy} onClick={book}>Book interview</button>
          </Card>
          {viewing && <PanelistCalendar person={viewing} onClose={() => setViewing()} />}
          {adding && (
            <Modal heading="Add candidate" onClose={() => setAdding(false)}>
              <Form submit="Add candidate" fields={[{ name: 'name', label: 'Full name' }, { name: 'email', label: 'Email', type: 'email' }]}
                onSubmit={async (body) => {
                  const c = await api('/candidates', { method: 'POST', body })
                  setQ({ ...q, candidate: c.id }); setAdding(false); bump(); toast('Candidate added')
                }} />
            </Modal>
          )}
        </div>
      )
    }}</Load>
  )
}
