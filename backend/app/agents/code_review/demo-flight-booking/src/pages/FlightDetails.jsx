import { useNavigate, useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { useBooking } from '../context/BookingContext.jsx'
import { flights } from '../data/flights.js'

export default function FlightDetails() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { selectedFlight } = useBooking()
  const flight = selectedFlight?.id === id ? selectedFlight : flights.find(item => item.id === id) || flights[0]

  return <><Header /><main className="page-shell narrow"><div className="progress-steps"><span className="done">1 Search</span><span className="active">2 Flight</span><span>3 Travelers</span><span>4 Payment</span></div><article className="detail-card"><p className="eyebrow">Selected flight</p><h1>{flight.from} to {flight.to}</h1><div className="detail-route"><div><strong>{flight.depart}</strong><span>{flight.from}</span></div><div className="detail-duration"><span>{flight.duration}</span><div className="route-line"><i /></div><span>{flight.stops}</span></div><div><strong>{flight.arrive}</strong><span>{flight.to}</span></div></div><div className="detail-meta"><div><span>Airline</span><strong>{flight.airline}</strong></div><div><span>Flight</span><strong>{flight.number}</strong></div><div><span>Baggage</span><strong>15 kg included</strong></div><div><span>Seats</span><strong>{flight.seats} available</strong></div></div><div className="price-footer"><div><span>Fare total</span><strong>₹{flight.price.toLocaleString('en-IN')}</strong></div><button className="primary-button" onClick={() => navigate('/passengers')}>Continue</button></div></article></main></>
}
