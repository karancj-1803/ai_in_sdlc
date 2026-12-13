import { Routes, Route } from 'react-router-dom'
import Home from '../pages/Home.jsx'
import SearchResults from '../pages/SearchResults.jsx'
import FlightDetails from '../pages/FlightDetails.jsx'
import PassengerDetails from '../pages/PassengerDetails.jsx'
import ReviewBooking from '../pages/ReviewBooking.jsx'
import Payment from '../pages/Payment.jsx'
import Confirmation from '../pages/Confirmation.jsx'
import Profile from '../pages/Profile.jsx'
import BookingHistory from '../pages/BookingHistory.jsx'
import TicketDetails from '../pages/TicketDetails.jsx'
import AdminDashboard from '../pages/AdminDashboard.jsx'
import FlightManagement from '../pages/FlightManagement.jsx'
import CustomerManagement from '../pages/CustomerManagement.jsx'
import BookingManagement from '../pages/BookingManagement.jsx'
import Reports from '../pages/Reports.jsx'

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/search" element={<SearchResults />} />
      <Route path="/flight/:id" element={<FlightDetails />} />
      <Route path="/passengers" element={<PassengerDetails />} />
      <Route path="/review" element={<ReviewBooking />} />
      <Route path="/payment" element={<Payment />} />
      <Route path="/confirmation" element={<Confirmation />} />
      <Route path="/profile" element={<Profile />} />
      <Route path="/bookings" element={<BookingHistory />} />
      <Route path="/ticket/:id" element={<TicketDetails />} />
      <Route path="/admin" element={<AdminDashboard />} />
      <Route path="/admin/flights" element={<FlightManagement />} />
      <Route path="/admin/customers" element={<CustomerManagement />} />
      <Route path="/admin/bookings" element={<BookingManagement />} />
      <Route path="/admin/reports" element={<Reports />} />
    </Routes>
  )
}
