import { useState } from 'react'
import { Link } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { getBookings } from '../services/bookingService.js'

export default function BookingHistory() {
  const [items] = useState(() => getBookings())

  return <><Header /><main className="page-shell"><div className="page-heading"><div><p className="eyebrow">My account</p><h1>My trips</h1></div><button className="outline-button">Past trips</button></div><div className="booking-list">{items.map(item => <article className="booking-card" key={item.id}><div className="booking-route"><span className="route-icon">✈</span><div><h3>{item.route}</h3><p>{item.flight} · {item.date}</p></div></div><div><span>Booking reference</span><strong>{item.id}</strong></div><div><span>Amount</span><strong>₹{item.amount.toLocaleString('en-IN')}</strong></div><span className={`status ${item.status.toLowerCase()}`}>{item.status}</span><Link className="text-button" to={`/ticket/${item.id}`}>View details</Link></article>)}</div></main></>
}
