import { BookOpen, CalendarDays, ScrollText, UserCheck, Users as UsersIcon } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { dateTime, keyLabel } from '../time'
import { Card, Form, Kpi, Load, Modal, Table, title, useApp, useLoad } from '../ui'

const ROLES = ['recruiter', 'panel_member', 'ta_manager', 'admin'].map((r) => [r, title(r)])
const ZONES = ['UTC', ...Intl.supportedValuesOf('timeZone').filter((z) => z !== 'UTC')].map((z) => [z, z])

/** List with add, edit and delete for one API resource. */
function Manage({ heading, noun, path, columns, fields, canAdd = true, canDelete, prepare = (x) => x, save }) {
  const { act, bump, toast } = useApp()
  const data = useLoad(() => api(path), [path])
  const [editing, setEditing] = useState()
  async function submit(body) {
    const id = editing.id
    await (save ? save(id, body) : api(id ? `${path}/${id}` : path, { method: id ? 'PUT' : 'POST', body }))
    setEditing(); toast(`${title(noun)} saved`); bump()
  }
  return (
    <Card title={heading} action={canAdd && <button className="primary" onClick={() => setEditing({})}>Add {noun}</button>}>
      <Load of={data}>{(rows) => (
        <Table rows={rows} columns={[...columns, ['', (r) => (
          <span className="actions">
            <button className="link" onClick={() => setEditing(prepare(r))}>Edit</button>
            {canDelete && <button className="link danger" onClick={() => window.confirm(`Delete ${noun} “${r.name}”?`) && act(() => api(`${path}/${r.id}`, { method: 'DELETE' }), `${title(noun)} deleted`)}>Delete</button>}
          </span>
        )]]} />
      )}</Load>
      {editing && (
        <Modal heading={`${editing.id ? 'Edit' : 'Add'} ${noun}`} onClose={() => setEditing()}>
          <Form fields={fields} initial={editing} onSubmit={submit} />
        </Modal>
      )}
    </Card>
  )
}

export const Users = () => (
  <Manage heading="Users and roles" noun="user" path="/users" prepare={(u) => u}
    columns={[['Name', (u) => <b>{u.name}</b>], ['Email', (u) => u.email], ['Role', (u) => title(u.role)], ['Active', (u) => (u.is_active ? 'Yes' : 'No')]]}
    fields={[{ name: 'name', label: 'Full name' }, { name: 'email', label: 'Email', type: 'email' }, { name: 'role', label: 'Role', type: 'select', options: ROLES },
      { name: 'timezone', label: 'Timezone', type: 'select', options: ZONES }, { name: 'is_active', label: 'Active', type: 'checkbox' }]} />
)

export function Panelists() {
  const skills = useLoad(() => api('/skills'), [])
  return (
    <Load of={skills}>{(list) => (
      <Manage heading="Panel members" noun="panel member" path="/panelists" canAdd={false}
        prepare={(p) => ({ ...p, skill_ids: p.skills.map((s) => s.id) })}
        columns={[['Name', (p) => <b>{p.name}</b>], ['Skills', (p) => p.skills.map((s) => s.name).join(', ')], ['Level', (p) => ['Junior', 'Mid', 'Senior', 'Lead'][p.max_level - 1]],
          ['Daily / weekly', (p) => `${p.daily_cap} / ${p.weekly_cap}`], ['Timezone', (p) => p.timezone]]}
        fields={[{ name: 'max_level', label: 'Highest level they interview', type: 'select', numeric: true, options: ['Junior', 'Mid', 'Senior', 'Lead'].map((l, n) => [n + 1, l]) },
          { name: 'daily_cap', label: 'Maximum per day', type: 'number', min: 1, max: 40 }, { name: 'weekly_cap', label: 'Maximum per week', type: 'number', min: 1, max: 40 },
          { name: 'timezone', label: 'Timezone', type: 'select', options: ZONES }, { name: 'skill_ids', label: 'Skills', type: 'checks', options: list.map((s) => [s.id, s.name]) }]} />
    )}</Load>
  )
}

export function Skills() {
  const people = useLoad(() => api('/panelists'), [])
  return (
    <>
      <Manage heading="Skills and technologies" noun="skill" path="/skills" canDelete
        columns={[['Skill', (s) => <b>{s.name}</b>], ['Technology', (s) => s.technology]]}
        fields={[{ name: 'name', label: 'Skill' }, { name: 'technology', label: 'Technology' }]} />
      <Load of={people}>{(list) => (
        <Manage heading="Panels" noun="panel" path="/panels" canDelete prepare={(p) => ({ ...p, member_ids: p.members.map((u) => u.id) })}
          columns={[['Panel', (p) => <b>{p.name}</b>], ['Members', (p) => p.members.map((u) => u.name).join(', ') || '–']]}
          fields={[{ name: 'name', label: 'Panel name' }, { name: 'member_ids', label: 'Members', type: 'checks', options: list.map((p) => [p.id, p.name]) }]} />
      )}</Load>
    </>
  )
}

export function Rules() {
  const { bump, toast } = useApp()
  const data = useLoad(() => api('/rules'), [])
  return (
    <Card title="Scheduling rules" className="narrow">
      <Load of={data}>{(r) => (
        <Form key={JSON.stringify(r)} initial={r} fields={[
          { name: 'buffer_minutes', label: 'Buffer between interviews (minutes)', type: 'number', min: 0, max: 240 },
          { name: 'slot_step_minutes', label: 'Offer a start time every', type: 'select', numeric: true, options: [[15, '15 minutes'], [30, '30 minutes'], [60, '60 minutes']] },
          { name: 'sla_hours', label: 'Confirmation SLA (hours)', type: 'number', min: 1, max: 720 },
          { name: 'business_timezone', label: 'Business timezone', type: 'select', options: ZONES },
        ]} onSubmit={async (body) => { await api('/rules', { method: 'PUT', body }); toast('Scheduling rules saved'); bump() }} />
      )}</Load>
      <p className="hint">Daily and weekly limits are set for each panel member.</p>
    </Card>
  )
}

export function Holidays() {
  const { act, bump, toast } = useApp()
  const data = useLoad(() => api('/holidays'), [])
  const [round, setRound] = useState(0)
  return (
    <div className="split">
      <Card title="Business holidays">
        <Load of={data}>{(rows) => <Table rows={rows} empty="No holidays configured." columns={[
          ['Date', (h) => keyLabel(h.day, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })], ['Name', (h) => h.name],
          ['', (h) => <button className="link danger" onClick={() => act(() => api(`/holidays/${h.id}`, { method: 'DELETE' }), 'Holiday deleted')}>Delete</button>],
        ]} />}</Load>
      </Card>
      <Card title="Add a holiday">
        <Form key={round} submit="Add holiday" fields={[{ name: 'day', label: 'Date', type: 'date' }, { name: 'name', label: 'Name' }]}
          onSubmit={async (body) => { await api('/holidays', { method: 'POST', body }); setRound(round + 1); toast('Holiday added'); bump() }} />
      </Card>
    </div>
  )
}

export function AuditLogs() {
  const { tz } = useApp()
  const [page, setPage] = useState(0)
  const data = useLoad(() => Promise.all([api('/audit-logs', { params: { limit: 50, offset: page * 50 } }), api('/users')]), [page])
  return (
    <Card title="Audit logs">
      <Load of={data}>{([rows, users]) => (
        <>
          <Table rows={rows} columns={[['When', (a) => dateTime(a.created_at, tz)], ['Who', (a) => users.find((u) => u.id === a.actor_id)?.name || 'System'],
            ['Action', (a) => a.action], ['Record', (a) => `${a.entity} ${a.entity_id ?? ''}`], ['Detail', (a) => <span className="detail">{a.detail}</span>]]} />
          <div className="actions">
            <button disabled={!page} onClick={() => setPage(page - 1)}>Newer</button>
            <button disabled={rows.length < 50} onClick={() => setPage(page + 1)}>Older</button>
          </div>
        </>
      )}</Load>
    </Card>
  )
}

export function Dashboard() {
  const { go, bump, toast } = useApp()
  const data = useLoad(() => Promise.all([api('/dashboard'), api('/rules')]), [])
  const [resetting, setResetting] = useState(false)
  const link = (page, heading, text) => <li><button onClick={() => go(page)}><span><b>{heading}</b><small>{text}</small></span><span>›</span></button></li>
  return (
    <Load of={data}>{([k, r]) => (
      <>
        <div className="kpis">
          <Kpi icon={UsersIcon} label="Total users" value={k.users} />
          <Kpi icon={UserCheck} label="Panel members" value={k.panel_members} />
          <Kpi icon={BookOpen} label="Skills" value={k.skills} note={`${k.technologies} technologies`} tone="green" />
          <Kpi icon={CalendarDays} label="Holidays" value={k.holidays} tone="amber" />
          <Kpi icon={ScrollText} label="Audit log entries" value={k.audit_logs} tone="red" />
        </div>
        <div className="split">
          <Card title="System configuration">
            <ul className="rows">
              {link('rules', 'Scheduling rules', `Buffer ${r.buffer_minutes} min, SLA ${r.sla_hours} h, ${r.business_timezone}`)}
              {link('holidays', 'Business holidays', `${k.holidays} configured`)}
              {link('skills', 'Skills and technologies', `${k.skills} skills, ${k.technologies} technologies`)}
            </ul>
          </Card>
          <Card title="Quick actions">
            <div className="stack">
              <button onClick={() => go('users')}>Manage users</button>
              <button onClick={() => go('skills')}>Manage panels</button>
              <button className="danger" onClick={() => setResetting(true)}>Reset demo data</button>
            </div>
          </Card>
        </div>
        {resetting && (
          <Modal heading="Reset demo data" onClose={() => setResetting(false)}>
            <p>This erases every change and restores the sample data. It can’t be undone.</p>
            <Form submit="Reset demo data" fields={[{ name: 'confirm', label: 'Type RESET to confirm', pattern: 'RESET' }]}
              onSubmit={async (body) => { await api('/admin/reset', { method: 'POST', body }); setResetting(false); toast('Demo data reset'); bump() }} />
          </Modal>
        )}
      </>
    )}</Load>
  )
}
