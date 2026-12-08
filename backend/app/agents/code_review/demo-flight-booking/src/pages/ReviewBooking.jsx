import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { useBooking } from '../context/BookingContext.jsx'

export default function ReviewBooking() {
  const navigate = useNavigate()
  const { selectedFlight, passengers, search } = useBooking()
  const flight = selectedFlight
  const passenger = passengers[0]
  const singleTravelerFare = flight?.price || 4850
  const travelerCount = Math.max(1, Number(search.passengers) || 1)

  // The demo uses the allowlisted coupon only after Payment records the validated code.
  const couponCode = sessionStorage.getItem('skyway_demo_coupon')
  const discountPercent = couponCode === 'SKY20' ? 20 : 0
  const baseFare = singleTravelerFare * travelerCount
  const discount = baseFare * (discountPercent / 100)
  const discountedFare = baseFare - discount
  const taxes = discountedFare * 0.12
  const total = discountedFare + taxes

  return <><Header /><main className="page-shell narrow"><div className="progress-steps"><span className="done">1 Search</span><span className="done">2 Flight</span><span className="done">3 Travelers</span><span className="active">4 Payment</span></div><section className="review-layout"><div><article className="form-card"><p className="eyebrow">Flight summary</p><h2>{flight?.from || 'BOM'} → {flight?.to || 'DEL'}</h2><div className="review-row"><span>{flight?.number || 'SW 101'} · {flight?.airline || 'Skyway Air'}</span><strong>{flight?.depart || '06:10'} — {flight?.arrive || '08:20'}</strong></div></article><article className="form-card"><p className="eyebrow">Traveler</p><h3>{passenger.title} {passenger.firstName || 'Aarav'} {passenger.lastName || 'Shah'}</h3><p className="muted">{passenger.nationality} · {search.passengers} traveler(s)</p></article></div><aside className="fare-summary"><h3>Fare summary</h3><div><span>Base fare</span><strong>₹{baseFare.toLocaleString('en-IN')}</strong></div><div><span>Taxes & fees</span><strong>₹{taxes.toLocaleString('en-IN')}</strong></div><hr /><div className="total"><span>Total</span><strong>₹{total.toLocaleString('en-IN')}</strong></div><button className="primary-button full" onClick={() => navigate('/payment')}>Proceed to payment</button></aside></section></main></>
}
