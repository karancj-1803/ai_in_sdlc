export const airports = [
  { code: 'BOM', city: 'Mumbai', name: 'Chhatrapati Shivaji Maharaj International' },
  { code: 'DEL', city: 'New Delhi', name: 'Indira Gandhi International' },
  { code: 'BLR', city: 'Bengaluru', name: 'Kempegowda International' },
  { code: 'HYD', city: 'Hyderabad', name: 'Rajiv Gandhi International' },
  { code: 'MAA', city: 'Chennai', name: 'Chennai International' },
  { code: 'GOI', city: 'Goa', name: 'Dabolim International' },
]

export const flights = [
  { id: 'SW101', airline: 'Skyway Air', number: 'SW 101', from: 'BOM', to: 'DEL', depart: '06:10', arrive: '08:20', duration: '2h 10m', stops: 'Nonstop', price: 4850, seats: 18, status: 'On Time' },
  { id: 'IA204', airline: 'Indigo Wing', number: 'IW 204', from: 'BOM', to: 'DEL', depart: '07:35', arrive: '09:55', duration: '2h 20m', stops: 'Nonstop', price: 5280, seats: 9, status: 'On Time' },
  { id: 'AS318', airline: 'AeroStar', number: 'AS 318', from: 'BOM', to: 'DEL', depart: '10:15', arrive: '13:05', duration: '2h 50m', stops: '1 stop', price: 4390, seats: 24, status: 'Delayed' },
  { id: 'VT402', airline: 'VistaJet', number: 'VJ 402', from: 'BOM', to: 'DEL', depart: '14:25', arrive: '16:40', duration: '2h 15m', stops: 'Nonstop', price: 6120, seats: 6, status: 'On Time' },
  { id: 'SW515', airline: 'Skyway Air', number: 'SW 515', from: 'BOM', to: 'DEL', depart: '18:40', arrive: '21:10', duration: '2h 30m', stops: 'Nonstop', price: 4970, seats: 13, status: 'On Time' },
]

export const customers = [
  { id: 'CUST-1001', name: 'Aarav Shah', email: 'aarav.shah@example.com', phone: '+91 98765 43210', tier: 'Gold', trips: 12 },
  { id: 'CUST-1002', name: 'Priya Mehta', email: 'priya.mehta@example.com', phone: '+91 99876 54321', tier: 'Silver', trips: 7 },
  { id: 'CUST-1003', name: 'Rohan Nair', email: 'rohan.nair@example.com', phone: '+91 97654 32109', tier: 'Platinum', trips: 24 },
  { id: 'CUST-1004', name: 'Ishita Roy', email: 'ishita.roy@example.com', phone: '+91 96543 21098', tier: 'Member', trips: 3 },
]

export const bookings = [
  { id: 'SKY-8A21', customer: 'Aarav Shah', route: 'BOM → DEL', date: '18 Dec 2026', flight: 'SW 101', status: 'Confirmed', amount: 4850 },
  { id: 'SKY-4C88', customer: 'Priya Mehta', route: 'BLR → GOI', date: '22 Dec 2026', flight: 'AS 318', status: 'Confirmed', amount: 3920 },
  { id: 'SKY-7F12', customer: 'Rohan Nair', route: 'DEL → HYD', date: '03 Jan 2027', flight: 'VJ 402', status: 'Pending', amount: 5440 },
  { id: 'SKY-2D64', customer: 'Ishita Roy', route: 'MAA → BOM', date: '11 Jan 2027', flight: 'IW 204', status: 'Cancelled', amount: 4280 },
]
