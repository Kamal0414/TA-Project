import '@fontsource-variable/inter'
import {
  BarChart3, Bell, BookOpen, CalendarDays, ClipboardList, Clock, Gauge, LayoutDashboard, Menu, MessageSquare, ScrollText, Search, Settings2, UserCheck, Users,
} from 'lucide-react'
import { StrictMode, useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, session } from './api'
import { InterviewModal } from './interviews'
import * as admin from './pages/admin'
import * as manager from './pages/manager'
import Notifications from './pages/notifications'
import * as panel from './pages/panel'
import * as recruiter from './pages/recruiter'
import './styles.css'
import { App, title } from './ui'

const bell = ['notifications', 'Notifications', Bell, Notifications]
const calendar = ['calendar', 'Calendar', CalendarDays, recruiter.CalendarPage]
const home = (component) => ['dashboard', 'Dashboard', LayoutDashboard, component]
const ROLES = {
  recruiter: ['Recruiter dashboard', 'Book and track interviews', [home(recruiter.Dashboard), ['search', 'Search panels', Search, recruiter.Search], calendar,
    ['interviews', 'Interviews', ClipboardList, recruiter.Interviews], bell]],
  panel_member: ['Panel member dashboard', 'Manage your schedule and interviews', [home(panel.Dashboard), ['availability', 'My availability', Clock, panel.Availability],
    ['interviews', 'My interviews', ClipboardList, panel.Interviews], ['feedback', 'Feedback', MessageSquare, panel.Feedback], calendar, bell]],
  ta_manager: ['Hiring and TA manager dashboard', 'Interview pipeline and performance', [home(manager.Dashboard), ['pipeline', 'Interview pipeline', ClipboardList, manager.Pipeline],
    ['utilization', 'Panel utilization', Gauge, manager.PanelUtilization], ['reports', 'Reports', BarChart3, manager.Reports], calendar, bell]],
  admin: ['Administrator dashboard', 'Manage users, skills and system settings', [home(admin.Dashboard), ['users', 'Users and roles', Users, admin.Users],
    ['panelists', 'Panel members', UserCheck, admin.Panelists], ['skills', 'Skills and panels', BookOpen, admin.Skills], ['rules', 'Scheduling rules', Settings2, admin.Rules],
    ['holidays', 'Holidays', CalendarDays, admin.Holidays], ['audit', 'Audit logs', ScrollText, admin.AuditLogs], ['reports', 'Reports', BarChart3, manager.Reports], bell]],
}

const Logo = () => <div className="logo"><b>TA</b><span>Interview<br />Scheduler</span></div>
const initials = (name) => name.split(' ').map((w) => w[0]).join('').slice(0, 2)

function SignIn({ users, error, onPick, code, setCode }) {
  return (
    <main className="signin">
      <div className="card">
        <Logo />
        <h1>Choose a demo user</h1>
        <p>Each role has its own dashboard. All people and records are sample data.</p>
        {(error.includes('access code') || code) && <label>Access code<input type="password" value={code} onChange={(e) => setCode(e.target.value)} /></label>}
        {error && <div className="notice error" role="alert">{error}</div>}
        {Object.keys(ROLES).map((role) => (
          <section key={role}>
            <h3>{title(role)}</h3>
            <div className="chips">{users.filter((u) => u.role === role).map((u) => <button key={u.id} onClick={() => onPick(u.id)}>{u.name}</button>)}</div>
          </section>
        ))}
      </div>
    </main>
  )
}

function Root() {
  const [auth, setAuth] = useState(session.get)
  const [users, setUsers] = useState([])
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [route, setRoute] = useState(location.hash.slice(2))
  const [version, setVersion] = useState(0)
  const [note, setNote] = useState()
  const [openId, setOpenId] = useState()
  const [unread, setUnread] = useState(0)
  const [businessTz, setBusinessTz] = useState()
  const [menu, setMenu] = useState(false)

  const bump = useCallback(() => setVersion((v) => v + 1), [])
  const toast = useCallback((text, bad) => setNote({ text, bad, at: Date.now() }), [])
  const go = (page) => { location.hash = `/${page}`; setMenu(false) }
  const signOut = useCallback(() => { session.set(null); setAuth(null); setOpenId() }, [])

  useEffect(() => {
    const onHash = () => setRoute(location.hash.slice(2))
    window.addEventListener('hashchange', onHash)
    window.addEventListener('ta-logout', signOut)
    return () => { window.removeEventListener('hashchange', onHash); window.removeEventListener('ta-logout', signOut) }
  }, [signOut])
  useEffect(() => { api('/auth/demo-users').then(setUsers, (e) => setError(e.message)) }, [version, auth])
  useEffect(() => { if (note) { const t = setTimeout(() => setNote(), 4000); return () => clearTimeout(t) } }, [note])
  useEffect(() => {
    if (!auth) return
    const load = () => {
      api('/rules').then((r) => setBusinessTz(r.business_timezone), () => {})
      api('/notifications').then((n) => setUnread(n.filter((x) => !x.is_read).length), () => {})
    }
    load()
    const timer = setInterval(load, 30000)
    return () => clearInterval(timer)
  }, [auth, version])

  async function signIn(userId) {
    setError('')
    try {
      const next = await api('/auth/login', { method: 'POST', body: { user_id: userId, access_code: code } })
      session.set(next); setAuth(next); setOpenId(); setUnread(0); go('dashboard')
    } catch (e) { setError(e.message); toast(e.message, true) }
  }

  if (!auth) return <SignIn users={users} error={error} onPick={signIn} code={code} setCode={setCode} />
  const { user } = auth
  const [heading, subtitle, pages] = ROLES[user.role]
  const current = pages.find((p) => p[0] === route) || pages[0]
  const [key, label, , Page] = current
  const tz = user.role === 'panel_member' ? user.timezone : businessTz

  return (
    <App.Provider value={{
      user, tz, version, bump, toast, go, open: setOpenId,
      act: async (fn, message) => { try { await fn(); toast(message); bump() } catch (e) { toast(e.message, true) } },
    }}>
      <div className="shell">
        <aside className={menu ? 'open' : ''}>
          <Logo />
          <button className="menu" aria-label="Menu" aria-expanded={menu} onClick={() => setMenu(!menu)}><Menu size={22} /></button>
          <nav>
            {pages.map(([id, text, Icon]) => (
              <button key={id} className={id === key ? 'on' : ''} aria-current={id === key ? 'page' : undefined} onClick={() => go(id)}>
                <Icon size={18} />{text}{id === 'notifications' && unread > 0 && <em>{unread}</em>}
              </button>
            ))}
          </nav>
          <div className="who"><span className="avatar">{initials(user.name)}</span><span><b>{user.name}</b><small>{title(user.role)}</small></span></div>
        </aside>
        <main>
          <header className="top">
            <div><h1>{key === 'dashboard' ? heading : label}</h1><p>{key === 'dashboard' ? subtitle : `Signed in as ${user.name}`}</p></div>
            <div className="actions">
              <select aria-label="Switch demo user" value={user.id} onChange={(e) => signIn(Number(e.target.value))}>
                {Object.keys(ROLES).map((role) => (
                  <optgroup key={role} label={title(role)}>
                    {users.filter((u) => u.role === role).map((u) => <option key={u.id} value={u.id}>{u.name} ({title(role)})</option>)}
                  </optgroup>
                ))}
              </select>
              <button className="iconbtn" aria-label={`Notifications, ${unread} unread`} onClick={() => go('notifications')}><Bell size={20} />{unread > 0 && <i />}</button>
              <button onClick={signOut}>Sign out</button>
            </div>
          </header>
          {tz ? <Page key={`${user.id}-${key}`} /> : <div className="notice">Loading…</div>}
        </main>
      </div>
      {openId && <InterviewModal key={openId} id={openId} onClose={() => setOpenId()} />}
      {note && <div className={`toast ${note.bad ? 'bad' : ''}`} role="status">{note.text}</div>}
    </App.Provider>
  )
}

createRoot(document.getElementById('root')).render(<StrictMode><Root /></StrictMode>)
