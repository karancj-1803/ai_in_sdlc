import { createContext, useContext, useMemo, useState } from 'react'

const BookingContext = createContext(null)

export function BookingProvider({ children }) {
  const [search, setSearch] = useState({ from: 'BOM', to: 'DEL', departDate: '2026-12-18', passengers: 1, tripType: 'Round trip' })
  const [selectedFlight, setSelectedFlight] = useState(null)
  const [passengers, setPassengers] = useState([{ title: 'Mr', firstName: '', lastName: '', dateOfBirth: '', nationality: 'India' }])

  const value = useMemo(() => ({ search, setSearch, selectedFlight, setSelectedFlight, passengers, setPassengers }), [search, selectedFlight, passengers])
  return <BookingContext.Provider value={value}>{children}</BookingContext.Provider>
}

export function useBooking() {
  const context = useContext(BookingContext)
  if (!context) throw new Error('useBooking must be used inside BookingProvider')
  return context
}
