import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { useBooking } from '../context/BookingContext.jsx'
import { saveBooking } from '../services/bookingService.js'

export default function Confirmation() {
  const saved = useRef(false)
  const { selectedFlight, search, passengers } = useBooking()

  useEffect(() => {
    if (saved.current) return
    saved.current = true
    const passenger = passengers[0]
    saveBooking({
      id: 'SKY-8A21',
      customer: `${passenger.firstName || 'Aarav'} ${passenger.lastName || 'Shah'}`,
      route: `${selectedFlight?.from || search.from} → ${selectedFlight?.to || search.to}`,
      date: search.departDate,
      flight: selectedFlight?.number || 'SW 101',
      status: 'Confirmed',
      amount: selectedFlight?.price || 4850,
    })
  }, [selectedFlight, search, passengers])

  return <><Header /><main className="page-shell narrow"><section className="confirmation-card"><div className="success-icon">✓</div><p className="eyebrow">Booking confirmed</p><h1>You’re ready to fly</h1><p>A confirmation has been sent to {passengers[0].firstName ? 'your email' : 'aarav.shah@example.com'}</p><div className="pnr-box"><span>Booking reference</span><strong>SKY-8A21</strong></div><div className="confirmation-actions"><Link className="primary-button" to="/ticket/SKY-8A21">View ticket</Link><Link className="outline-button" to="/">Book another flight</Link></div></section></main></>
}
