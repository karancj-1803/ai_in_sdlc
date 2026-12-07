import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import { useBooking } from '../context/BookingContext.jsx'
import { flights } from '../data/flights.js'

export default function SearchResults() {
  const navigate = useNavigate()
  const { search, setSelectedFlight } = useBooking()
  const selectFlight = flight => { setSelectedFlight(flight); navigate(`/flight/${flight.id}`) }

  return <><Header /><main className="page-shell"><div className="search-summary"><div><span>{search.from}</span><strong>→</strong><span>{search.to}</span></div><p>{search.departDate} · {search.passengers} traveler(s)</p><button className="outline-button" onClick={() => navigate('/')}>Modify search</button></div><div className="results-layout"><aside className="filter-panel"><h3>Filters</h3><label>Stops<select><option>All flights</option><option>Nonstop only</option><option>1 stop or fewer</option></select></label><label>Departure time<select><option>Any time</option><option>Morning</option><option>Afternoon</option><option>Evening</option></select></label><label className="checkbox-row"><input type="checkbox" /> Direct flights</label></aside><section className="flight-list"><div className="results-heading"><h2>{flights.length} flights found</h2><select defaultValue="Recommended"><option>Recommended</option><option>Lowest fare</option><option>Earliest departure</option></select></div>{flights.map(f => <article className="flight-card" key={f.id}><div className="airline-cell"><span className="airline-logo">{f.airline[0]}</span><div><strong>{f.airline}</strong><small>{f.number}</small></div></div><div className="time-block"><strong>{f.depart}</strong><span>{f.from}</span></div><div className="duration-block"><span>{f.duration}</span><div className="route-line"><i /></div><small>{f.stops}</small></div><div className="time-block"><strong>{f.arrive}</strong><span>{f.to}</span></div><div className="fare-block"><strong>₹{f.price.toLocaleString('en-IN')}</strong><small>per traveler</small><button className="primary-button small" onClick={() => selectFlight(f)}>Select</button></div></article>)}</section></div></main></>
}
