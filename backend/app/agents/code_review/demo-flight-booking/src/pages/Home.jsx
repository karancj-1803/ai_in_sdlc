import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'
import Footer from '../components/Footer.jsx'
import { useBooking } from '../context/BookingContext.jsx'
import { airports } from '../data/flights.js'

export default function Home() {
  const navigate = useNavigate()
  const { search, setSearch } = useBooking()
  const update = (key, value) => setSearch(current => ({ ...current, [key]: value }))

  return (
    <>
      <Header />
      <main>
        <section className="hero">
          <div className="hero-content">
            <p className="eyebrow">Explore without limits</p>
            <h1>Where will your next journey take you?</h1>
            <p>Compare routes, find the right fare, and book with confidence.</p>
            <div className="search-card">
              <div className="trip-tabs">
                {['Round trip', 'One way', 'Multi-city'].map(type => <button key={type} className={search.tripType === type ? 'active' : ''} onClick={() => update('tripType', type)}>{type}</button>)}
              </div>
              <div className="search-grid">
                <label>From<select value={search.from} onChange={e => update('from', e.target.value)}>{airports.map(a => <option key={a.code} value={a.code}>{a.city} ({a.code})</option>)}</select></label>
                <label>To<select value={search.to} onChange={e => update('to', e.target.value)}>{airports.map(a => <option key={a.code} value={a.code}>{a.city} ({a.code})</option>)}</select></label>
                <label>Departure<input type="date" value={search.departDate} onChange={e => update('departDate', e.target.value)} /></label>
                <label>Passengers<select value={search.passengers} onChange={e => update('passengers', Number(e.target.value))}>{[1,2,3,4,5,6].map(n => <option key={n} value={n}>{n} {n === 1 ? 'traveler' : 'travelers'}</option>)}</select></label>
              </div>
              <button className="primary-button search-button" onClick={() => navigate('/search')}>Search flights</button>
            </div>
          </div>
        </section>
        <section className="content-section">
          <div className="section-heading"><div><p className="eyebrow">Popular destinations</p><h2>Great fares to inspiring places</h2></div><button className="text-button">View all</button></div>
          <div className="destination-grid">
            {[['Goa','GOI','Starting ₹3,890','Sea & sunshine'],['Bengaluru','BLR','Starting ₹4,120','Garden city'],['Hyderabad','HYD','Starting ₹4,460','City of history']].map(([city,code,price,label]) => <article className="destination-card" key={code}><div className="destination-art"><span>{code}</span></div><div><h3>{city}</h3><p>{label}</p><strong>{price}</strong></div></article>)}
          </div>
        </section>
      </main>
      <Footer />
    </>
  )
}
