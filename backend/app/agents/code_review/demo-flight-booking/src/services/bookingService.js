import { bookings } from '../data/flights.js'

const STORAGE_KEY = 'skyway_demo_bookings'

export function getBookings() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored) return JSON.parse(stored)
  } catch {
    return [...bookings]
  }
  return [...bookings]
}

export function saveBooking(booking) {
  const existing = getBookings()
  const numericAmount = Number(booking.amount)

  if (!Number.isFinite(numericAmount) || numericAmount <= 0) {
    throw new Error('Invalid booking amount')
  }

  const next = [{ ...booking, amount: Math.round(numericAmount * 100) / 100 }, ...existing]
  localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  return next
}

export function updateBookingStatus(id, status) {
  const next = getBookings().map(booking => booking.id === id ? { ...booking, status } : booking)
  localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  return next
}

export function resetBookings() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(bookings))
  return [...bookings]
}
