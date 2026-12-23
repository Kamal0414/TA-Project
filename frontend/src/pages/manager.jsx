import { CalendarCheck, CheckCircle2, Gauge, MessageSquare, ShieldCheck, Target, Timer, XCircle } from 'lucide-react'
import { api } from '../api'
import { InterviewTable } from '../interviews'
import { keyLabel } from '../time'
import { Bars, Card, Donut, Kpi, Load, Meter, Table, title, useApp, useLoad } from '../ui'

const show = (v, unit) => (v == null ? null : `${v}${unit}`)
function Summary({ children }) {
  const data = useLoad(() => api('/reports/summary'), [])
  return <Load of={data}>{children}</Load>
}

const Utilization = ({ r }) => (
  <Card title="Panel utilization this week">
    <p className="hint">Overloaded (80% or more): {r.overloaded.join(', ') || 'none'}. Underutilized (30% or less): {r.underutilized.join(', ') || 'none'}.</p>
    <Table rows={[...r.panelists].sort((a, b) => b.utilization - a.utilization)} columns={[
      ['Panelist', (p) => <b>{p.name}</b>], ['Skills', (p) => p.skills.map((s) => s.name).join(', ')],
      ['Booked', (p) => `${p.booked_this_week} of ${p.weekly_cap}`], ['Utilization', (p) => <Meter value={p.utilization} />],
    ]} />
  </Card>
)

export function Dashboard() {
  const { go } = useApp()
  return (
    <Summary>{(r) => (
      <>
        <div className="kpis four">
          <Kpi icon={CalendarCheck} label="Total interviews" value={r.kpis.total} />
          <Kpi icon={Gauge} label="Panel utilization" value={show(r.utilization, '%')} tone="green" />
          <Kpi icon={ShieldCheck} label="SLA compliance" value={show(r.kpis.sla_compliance, '%')} note={`Confirmed within ${r.kpis.sla_hours} h`} tone="amber" />
          <Kpi icon={Timer} label="Avg turnaround" value={show(r.kpis.turnaround_hours, ' h')} tone="purple" />
          <Kpi icon={XCircle} label="Cancellation rate" value={show(r.kpis.cancellation_rate, '%')} tone="red" />
          <Kpi icon={Target} label="Completion rate" value={show(r.kpis.completion_rate, '%')} tone="green" />
          <Kpi icon={MessageSquare} label="Pending feedback" value={r.kpis.pending_feedback} tone="amber" />
          <Kpi icon={CheckCircle2} label="Pending confirmations" value={r.kpis.pending_confirmations} />
        </div>
        <div className="halves">
          <Card title="Interview pipeline" action={<button className="link" onClick={() => go('pipeline')}>View all</button>}><Donut data={Object.entries(r.by_status)} /></Card>
          <Card title="Technology breakdown"><Bars data={Object.entries(r.by_technology)} /></Card>
          <Card title="Scheduled per week"><Bars data={r.trends.map((t) => [keyLabel(t.week, { day: 'numeric', month: 'short' }), t.scheduled])} /></Card>
          <Card title="Completed per week"><Bars data={r.trends.map((t) => [keyLabel(t.week, { day: 'numeric', month: 'short' }), t.completed])} /></Card>
        </div>
        <Utilization r={r} />
      </>
    )}</Summary>
  )
}

export const Pipeline = () => (
  <>
    <InterviewTable heading="Pending confirmations" filter={(i) => i.status === 'pending'} />
    <InterviewTable heading="Pending feedback" filter={(i) => ['accepted', 'completed'].includes(i.status) && !i.has_feedback && new Date(i.end) < new Date()} />
    <InterviewTable heading="All interviews" />
  </>
)

export const PanelUtilization = () => <Summary>{(r) => <Utilization r={r} />}</Summary>

export function Reports() {
  const { toast } = useApp()
  async function download() {
    try {
      const url = URL.createObjectURL(await api('/reports/interviews.csv', { blob: true }))
      Object.assign(document.createElement('a'), { href: url, download: 'interviews.csv' }).click()
      URL.revokeObjectURL(url)
    } catch (e) { toast(e.message, true) }
  }
  return (
    <Summary>{(r) => (
      <>
        <Card title="Interview report" action={<button className="primary" onClick={download}>Download CSV</button>}>
          <Table rows={Object.entries(r.kpis).map(([id, value]) => ({ id, value }))} columns={[
            ['Measure', (x) => title(x.id)], ['Value', (x) => x.value ?? '–'],
          ]} />
          <p className="hint">Turnaround is request to panelist confirmation. SLA counts confirmations within the limit set in scheduling rules.</p>
        </Card>
        <div className="halves">
          <Card title="By status"><Donut data={Object.entries(r.by_status)} /></Card>
          <Card title="By technology"><Bars data={Object.entries(r.by_technology)} /></Card>
        </div>
      </>
    )}</Summary>
  )
}
