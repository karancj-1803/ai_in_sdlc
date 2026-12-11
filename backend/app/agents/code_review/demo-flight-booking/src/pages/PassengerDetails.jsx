import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { useBooking } from '../context/BookingContext.jsx'

export default function PassengerDetails() {
  const navigate = useNavigate()
  const { passengers, setPassengers } = useBooking()
  const passenger = passengers[0]
  const update = (key, value) => setPassengers(current => [{ ...current[0], [key]: value }])

  return <><Header /><main className="page-shell narrow"><div className="progress-steps"><span className="done">1 Search</span><span className="done">2 Flight</span><span className="active">3 Travelers</span><span>4 Payment</span></div><section className="form-card"><p className="eyebrow">Traveler 1</p><h1>Passenger details</h1><p className="muted">Enter the name exactly as shown on the government-issued ID.</p><div className="form-grid"><label>Title<select value={passenger.title} onChange={e => update('title', e.target.value)}><option>Mr</option><option>Ms</option><option>Mrs</option></select></label><label>First name<input value={passenger.firstName} onChange={e => update('firstName', e.target.value)} placeholder="Aarav" /></label><label>Last name<input value={passenger.lastName} onChange={e => update('lastName', e.target.value)} placeholder="Shah" /></label><label>Date of birth<input type="date" value={passenger.dateOfBirth} onChange={e => update('dateOfBirth', e.target.value)} /></label><label>Nationality<select value={passenger.nationality} onChange={e => update('nationality', e.target.value)}><option>India</option><option>United States</option><option>United Kingdom</option></select></label></div><div className="form-actions"><button className="outline-button" onClick={() => navigate(-1)}>Back</button><button className="primary-button" onClick={() => navigate('/review')}>Continue to review</button></div></section></main></>
}
