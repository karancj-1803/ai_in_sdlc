import { useParams } from 'react-router-dom'
import Header from '../components/Header.jsx'

export default function TicketDetails() {
  const { id } = useParams()
  return <><Header /><main className="page-shell narrow"><article className="ticket-card"><div className="ticket-header"><div><p>BOARDING PASS</p><strong>{id}</strong></div><span className="brand-mark">S</span></div><div className="ticket-main"><div><span>Passenger</span><strong>Aarav Shah</strong></div><div><span>Flight</span><strong>SW 101</strong></div><div><span>Seat</span><strong>14A</strong></div><div><span>Gate</span><strong>G18</strong></div></div><div className="ticket-route"><div><strong>06:10</strong><h2>BOM</h2><p>Mumbai</p></div><div className="ticket-plane">✈<span>2h 10m</span></div><div><strong>08:20</strong><h2>DEL</h2><p>New Delhi</p></div></div><div className="barcode">|||| ||||| | || |||| ||| |||||| | ||| ||||</div></article></main></>
}
