import AdminLayout from '../components/AdminLayout.jsx'
import { customers } from '../data/flights.js'

export default function CustomerManagement() {
  return <AdminLayout><div className="page-heading"><div><p className="eyebrow">Customers</p><h1>Customer directory</h1></div><button className="primary-button">Add customer</button></div><div className="table-card"><table><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>Tier</th><th>Trips</th><th></th></tr></thead><tbody>{customers.map(c => <tr key={c.id}><td><strong>{c.name}</strong><br /><small>{c.id}</small></td><td>{c.email}</td><td>{c.phone}</td><td><span className="status confirmed">{c.tier}</span></td><td>{c.trips}</td><td><button className="icon-button">•••</button></td></tr>)}</tbody></table></div></AdminLayout>
}
