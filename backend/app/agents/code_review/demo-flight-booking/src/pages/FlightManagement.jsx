import AdminLayout from '../components/AdminLayout.jsx'
import { flights } from '../data/flights.js'

export default function FlightManagement() {
  return <AdminLayout><div className="page-heading"><div><p className="eyebrow">Operations</p><h1>Flight management</h1></div><button className="primary-button">Add flight</button></div><div className="table-card"><table><thead><tr><th>Flight</th><th>Route</th><th>Departure</th><th>Seats</th><th>Status</th><th>Fare</th><th></th></tr></thead><tbody>{flights.map(f => <tr key={f.id}><td><strong>{f.number}</strong><br /><small>{f.airline}</small></td><td>{f.from} → {f.to}</td><td>{f.depart}</td><td>{f.seats}</td><td><span className="status confirmed">{f.status}</span></td><td>₹{f.price.toLocaleString('en-IN')}</td><td><button className="icon-button">•••</button></td></tr>)}</tbody></table></div></AdminLayout>
}
