import { useState } from 'react'
import { api } from './api'
import { addDays, date, dateTime, dayKey, keyLabel, time, today } from './time'
import { Badge, Card, Empty, Form, Load, Modal, Table, title, useApp, useLoad } from './ui'

export function SlotPicker({ slots, value, onPick, showName }) {
  const { tz } = useApp()
  const [chosen, setDay] = useState()
  const days = [...new Set(slots.map((s) => dayKey(s.start, tz)))]
  const day = days.includes(chosen) ? chosen : days[0]
  if (!days.length) return <Empty>No open slots. Try a wider date range.</Empty>
  return (
    <>
      <div className="chips">{days.map((d) => <button type="button" key={d} className={d === day ? 'on' : ''} onClick={() => setDay(d)}>{keyLabel(d)}</button>)}</div>
      <div className="slots">
        {slots.filter((s) => dayKey(s.start, tz) === day).map((s) => {
          const on = value?.start === s.start && value?.panelist_id === s.panelist_id
          return (
            <button type="button" key={s.start + s.panelist_id} className={on ? 'on' : ''} aria-pressed={on} onClick={() => onPick(s)}>
              {time(s.start, tz)} to {time(s.end, tz)}{showName && <small>{s.panelist_name}</small>}
            </button>
          )
        })}
      </div>
    </>
  )
}

function Reschedule({ interview: i, onDone }) {
  const { tz, bump, toast } = useApp()
  const [from, setFrom] = useState(today(tz))
  const [slot, setSlot] = useState()
  const [error, setError] = useState('')
  const slots = useLoad(() => api('/slots', { params: {
    round_id: i.round_id, candidate_id: i.candidate.id, exclude_interview_id: i.id, date_from: from, date_to: addDays(from, 13), limit: 500,
  } }), [from])
  async function save() {
    try {
      await api(`/interviews/${i.id}/schedule`, { method: 'PUT', body: { start: slot.start, panelist_id: slot.panelist_id } })
      toast('Interview rescheduled'); bump(); onDone()
    } catch (e) { setError(e.message) }
  }
  return (
    <div className="form">
      <label>Show two weeks from<input type="date" value={from} min={today(tz)} onChange={(e) => e.target.value && setFrom(e.target.value)} /></label>
      <Load of={slots}>{(data) => <SlotPicker slots={data} value={slot} onPick={setSlot} showName />}</Load>
      {error && <div className="notice error" role="alert">{error}</div>}
      <button className="primary" disabled={!slot} onClick={save}>Reschedule interview</button>
    </div>
  )
}

function Feedback({ id }) {
  const data = useLoad(() => api(`/interviews/${id}/feedback`), [id])
  return <Load of={data}>{(f) => <p><b>{title(f.recommendation)}</b>, rated {f.rating} of 5<br />{f.comments}</p>}</Load>
}

export function InterviewModal({ id, onClose }) {
  const { user, tz, bump, toast } = useApp()
  const [mode, setMode] = useState()
  const [error, setError] = useState('')
  const list = useLoad(() => api('/interviews'), [])
  const i = list.data?.find((x) => x.id === id)
  const done = () => setMode()
  async function post(path, body, message) {
    await api(`/interviews/${id}/${path}`, { method: 'POST', body })
    toast(message); bump(); done()
  }
  const respond = (action) => post('respond', { action }, action === 'accept' ? 'Interview accepted' : 'Interview rejected').catch((e) => setError(e.message))
  const open = i && ['pending', 'accepted'].includes(i.status)
  const ended = i && new Date(i.end) < new Date()
  return (
    <Modal heading={i ? `${i.candidate.name}, ${i.round_name}` : 'Interview'} onClose={onClose}>
      {!i ? <Load of={list}>{() => <Empty>This interview no longer exists.</Empty>}</Load> : (
        <>
          <dl>
            <dt>Status</dt><dd><Badge value={i.status} /></dd>
            <dt>When</dt><dd>{dateTime(i.start, tz)} to {time(i.end, tz)} ({tz})</dd>
            <dt>Role</dt><dd>{i.job_title} ({i.skill}, {title(i.category)})</dd>
            <dt>Panelist</dt><dd>{i.panelist.name}</dd>
            <dt>Recruiter</dt><dd>{i.recruiter.name}</dd>
            {i.cancel_reason && <><dt>Cancelled because</dt><dd>{i.cancel_reason}</dd></>}
          </dl>
          {i.has_feedback && <Feedback id={id} />}
          {error && <div className="notice error" role="alert">{error}</div>}
          {!mode && (
            <div className="actions">
              {user.role === 'recruiter' && open && <>
                <button className="primary" onClick={() => setMode('move')}>Reschedule</button>
                <button className="danger" onClick={() => setMode('cancel')}>Cancel interview</button>
              </>}
              {user.role === 'panel_member' && i.status === 'pending' && <>
                <button className="primary" onClick={() => respond('accept')}>Accept</button>
                <button className="danger" onClick={() => respond('reject')}>Reject</button>
              </>}
              {user.role === 'panel_member' && ['accepted', 'completed'].includes(i.status) && ended && !i.has_feedback &&
                <button className="primary" onClick={() => setMode('feedback')}>Submit feedback</button>}
            </div>
          )}
          {mode === 'move' && <Reschedule interview={i} onDone={done} />}
          {mode === 'cancel' && <Form submit="Cancel interview" fields={[{ name: 'reason', label: 'Reason for cancelling', minLength: 3, maxLength: 200 }]}
            onSubmit={(body) => post('cancel', body, 'Interview cancelled')} />}
          {mode === 'feedback' && <Form submit="Submit feedback" onSubmit={(body) => post('feedback', body, 'Feedback submitted')} fields={[
            { name: 'recommendation', label: 'Recommendation', type: 'select', options: ['strong_hire', 'hire', 'hold', 'no_hire'].map((v) => [v, title(v)]) },
            { name: 'rating', label: 'Rating (1 to 5)', type: 'number', min: 1, max: 5 },
            { name: 'comments', label: 'Comments', type: 'textarea', maxLength: 2000 },
          ]} />}
        </>
      )}
    </Modal>
  )
}

export function UpcomingList({ items, onOpen }) {
  const { tz } = useApp()
  if (!items.length) return <Empty>No upcoming interviews.</Empty>
  return (
    <ul className="rows">
      {items.map((i) => (
        <li key={i.id}>
          <button onClick={() => onOpen(i)}>
            <span><b>{time(i.start, tz)}</b><small>{date(i.start, tz)}</small></span>
            <span><b>{i.candidate.name}</b><small>{i.job_title}</small></span>
            <Badge value={i.status} />
          </button>
        </li>
      ))}
    </ul>
  )
}

export const upcoming = (list) => list.filter((i) => ['pending', 'accepted'].includes(i.status) && new Date(i.start) > new Date())

export function InterviewTable({ heading, filter = () => true }) {
  const { tz, open } = useApp()
  const [status, setStatus] = useState('')
  const [text, setText] = useState('')
  const data = useLoad(() => api('/interviews'), [])
  return (
    <Card title={heading} action={
      <div className="filters">
        <input type="search" placeholder="Search name, job or panelist" aria-label="Search interviews" value={text} onChange={(e) => setText(e.target.value)} />
        <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {['pending', 'accepted', 'completed', 'cancelled', 'rejected'].map((s) => <option key={s} value={s}>{title(s)}</option>)}
        </select>
      </div>}>
      <Load of={data}>{(list) => (
        <Table onRow={(i) => open(i.id)} empty="No interviews match."
          rows={list.filter(filter).filter((i) => (!status || i.status === status) && `${i.candidate.name} ${i.job_title} ${i.panelist.name}`.toLowerCase().includes(text.toLowerCase())).reverse()}
          columns={[
            ['When', (i) => dateTime(i.start, tz)], ['Candidate', (i) => <b>{i.candidate.name}</b>], ['Round', (i) => `${i.job_title}: ${i.round_name}`],
            ['Panelist', (i) => i.panelist.name], ['Status', (i) => <Badge value={i.status} />], ['Feedback', (i) => (i.has_feedback ? 'Submitted' : '–')],
          ]} />
      )}</Load>
    </Card>
  )
}
