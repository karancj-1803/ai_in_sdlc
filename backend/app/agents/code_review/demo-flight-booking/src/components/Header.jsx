import { Link, NavLink } from 'react-router-dom'

export default function Header({ admin = false }) {
  return (
    <header className="topbar">
      <Link className="brand" to={admin ? '/admin' : '/'}>
        <span className="brand-mark">S</span>
        <span>Skyway</span>
      </Link>
      <nav className="main-nav">
        {admin ? (
          <>
            <NavLink to="/admin">Dashboard</NavLink>
            <NavLink to="/admin/flights">Flights</NavLink>
            <NavLink to="/admin/bookings">Bookings</NavLink>
            <NavLink to="/admin/customers">Customers</NavLink>
            <NavLink to="/admin/reports">Reports</NavLink>
          </>
        ) : (
          <>
            <NavLink to="/">Book</NavLink>
            <NavLink to="/bookings">My Trips</NavLink>
            <NavLink to="/profile">Profile</NavLink>
          </>
        )}
      </nav>
      <div className="header-actions">
        {admin && <Link className="outline-button small" to="/">Customer view</Link>}
        <button className="avatar-button" aria-label="Open account">AS</button>
      </div>
    </header>
  )
}
