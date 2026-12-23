import { api } from '../api'
import { dateTime } from '../time'
import { Card, Empty, Load, useApp, useLoad } from '../ui'

export function NotificationList({ limit }) {
  const { tz, open, bump } = useApp()
  const data = useLoad(() => api('/notifications'), [])
  async function view(n) {
    if (!n.is_read) { await api(`/notifications/${n.id}/read`, { method: 'POST' }); bump() }
    if (n.interview_id) open(n.interview_id)
  }
  return (
    <Load of={data}>{(list) => (list.length ? (
      <ul className="rows notes">
        {list.slice(0, limit).map((n) => (
          <li key={n.id} className={n.is_read ? '' : 'unread'}>
            <button onClick={() => view(n)}><span><b>{n.message}</b><small>{dateTime(n.created_at, tz)}</small></span></button>
          </li>
        ))}
      </ul>
    ) : <Empty>You have no notifications.</Empty>)}</Load>
  )
}

export default function Notifications() {
  const { act } = useApp()
  return (
    <Card title="Notifications" action={<button onClick={() => act(() => api('/notifications/read-all', { method: 'POST' }), 'All marked as read')}>Mark all as read</button>}>
      <NotificationList />
    </Card>
  )
}
