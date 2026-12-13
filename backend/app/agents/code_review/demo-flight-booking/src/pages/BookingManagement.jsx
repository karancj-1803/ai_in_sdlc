import { useState } from 'react'
import AdminLayout from '../components/AdminLayout.jsx'
import { getBookings } from '../services/bookingService.js'

export default function BookingManagement() {
  const [items] = useState(() => getBookings())

  return <AdminLayout><div className="page-heading"><div><p className="eyebrow">Reservations</p><h1>Booking management</h1></div><button className="outline-button">Export</button></div><div className="table-card"><table><thead><tr><th>Reference</th><th>Customer</th><th>Route</th><th>Date</th><th>Amount</th><th>Status</th><th></th></tr></thead><tbody>{items.map(b => <tr key={b.id}><td><strong>{b.id}</strong></td><td>{b.customer}</td><td>{b.route}</td><td>{b.date}</td><td>₹{b.amount.toLocaleString('en-IN')}</td><td><span className={`status ${b.status.toLowerCase()}`}>{b.status}</span></td><td><button className="icon-button">•••</button></td></tr>)}</tbody></table></div></AdminLayout>
}
