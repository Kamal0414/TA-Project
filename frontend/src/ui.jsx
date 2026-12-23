import { createContext, useContext, useEffect, useRef, useState } from 'react'

export const App = createContext(null)
export const useApp = () => useContext(App)
const NAMES = { ta_manager: 'TA manager', admin: 'Administrator' }
export const title = (s) => NAMES[s] || (s ? s.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase()) : '')

/** Loads data, and reloads whenever deps change or anything is saved. */
export function useLoad(fn, deps = []) {
  const { version } = useApp()
  const [state, set] = useState({ loading: true })
  useEffect(() => {
    let live = true
    fn().then((data) => live && set({ data }), (e) => live && set({ error: e.message }))
    return () => { live = false }
  }, [version, ...deps])
  return state
}

export function Load({ of, children }) {
  if (of.error) return <div className="notice error" role="alert">{of.error}</div>
  if (of.data === undefined) return <div className="notice">Loading…</div>
  return children(of.data)
}

export const Card = ({ title: heading, action, children, className = '' }) => (
  <section className={`card ${className}`}>
    {(heading || action) && <header><h2>{heading}</h2>{action}</header>}
    {children}
  </section>
)

export const Kpi = ({ icon: Icon, label, value, note, tone = 'blue' }) => (
  <div className="card kpi">
    <span className={`kpi-icon ${tone}`}><Icon size={20} /></span>
    <div><span>{label}</span><strong>{value ?? '–'}</strong>{note && <small>{note}</small>}</div>
  </div>
)

export const Badge = ({ value }) => <span className={`badge ${value}`}>{title(value)}</span>
export const Empty = ({ children }) => <p className="empty">{children}</p>

export function Table({ columns, rows, empty = 'Nothing here yet.', onRow }) {
  if (!rows.length) return <Empty>{empty}</Empty>
  return (
    <div className="scroll">
      <table>
        <thead><tr>{columns.map((c) => <th key={c[0]}>{c[0]}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={onRow ? 'clickable' : ''} onClick={onRow && (() => onRow(r))}
              tabIndex={onRow ? 0 : undefined} onKeyDown={onRow && ((e) => e.key === 'Enter' && onRow(r))}>
              {columns.map((c) => <td key={c[0]}>{c[1](r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Modal({ heading, onClose, children }) {
  const ref = useRef(null)
  useEffect(() => { if (!ref.current.open) ref.current.showModal() }, [])
  return (
    <dialog ref={ref} onCancel={(e) => { e.preventDefault(); onClose() }}>
      <header><h2>{heading}</h2><button className="link" onClick={onClose}>Close</button></header>
      {children}
    </dialog>
  )
}

/** fields: { name, label, type?, options?: [value, label][], ...input props } */
export function Form({ fields, initial = {}, submit = 'Save changes', onSubmit }) {
  const [values, set] = useState(() => Object.fromEntries(fields.map((f) =>
    [f.name, initial[f.name] ?? (f.type === 'checks' ? [] : f.type === 'checkbox' ? false : f.options?.[0]?.[0] ?? '')])))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const put = (name, value) => set((v) => ({ ...v, [name]: value }))
  async function send(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = { ...values }
      fields.forEach((f) => {
        if (f.type === 'number' || f.numeric) body[f.name] = Number(body[f.name])
      })
      await onSubmit(body)
    } catch (err) { setError(err.message) }
    setBusy(false)
  }
  return (
    <form onSubmit={send} className="form">
      {fields.map(({ name, label, type = 'text', options, numeric, ...props }) => {
        if (type === 'checks') return (
          <fieldset key={name}>
            <legend>{label}</legend>
            {options.map(([value, text]) => (
              <label key={value} className="check">
                <input type="checkbox" checked={values[name].includes(value)}
                  onChange={(e) => put(name, e.target.checked ? [...values[name], value] : values[name].filter((v) => v !== value))} />
                {text}
              </label>
            ))}
          </fieldset>
        )
        if (type === 'checkbox') return (
          <label key={name} className="check">
            <input type="checkbox" checked={values[name]} onChange={(e) => put(name, e.target.checked)} />{label}
          </label>
        )
        const common = { value: values[name], onChange: (e) => put(name, e.target.value), required: true, ...props }
        return (
          <label key={name}>{label}
            {type === 'select' ? <select {...common}>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
              : type === 'textarea' ? <textarea rows={3} {...common} /> : <input type={type} {...common} />}
          </label>
        )
      })}
      {error && <div className="notice error" role="alert">{error}</div>}
      <button className="primary" disabled={busy}>{submit}</button>
    </form>
  )
}

export const Bars = ({ data, unit = '' }) => {
  const max = Math.max(1, ...data.map((d) => d[1]))
  return (
    <div className="bars">
      {data.map(([label, value]) => (
        <div key={label}><b>{value}{unit}</b><i style={{ height: `${(value / max) * 140}px` }} /><span>{label}</span></div>
      ))}
    </div>
  )
}

const COLORS = { pending: '#f59e2b', accepted: '#1b62e0', completed: '#12a878', cancelled: '#e5484d', rejected: '#8b97b0' }

export function Donut({ data }) {
  const total = data.reduce((n, d) => n + d[1], 0)
  let at = 0
  const stops = data.map(([k, v]) => `${COLORS[k]} ${at}% ${(at += total ? (v / total) * 100 : 0)}%`)
  return (
    <div className="donut-wrap">
      <div className="donut" style={{ background: `conic-gradient(${stops.join(',') || '#e2e8f5 0 100%'})` }}>
        <div><strong>{total}</strong>Total</div>
      </div>
      <ul className="legend">
        {data.map(([k, v]) => (
          <li key={k}><i style={{ background: COLORS[k] }} />{title(k)}<b>{v} ({total ? Math.round((v / total) * 100) : 0}%)</b></li>
        ))}
      </ul>
    </div>
  )
}

export const Meter = ({ value }) => (
  <span className="meter"><i style={{ width: `${Math.min(value, 100)}%` }} className={value >= 80 ? 'high' : ''} /><b>{Math.round(value)}%</b></span>
)
