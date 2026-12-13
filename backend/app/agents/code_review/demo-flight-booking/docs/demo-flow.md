# Demo application flow

1. Open `/` and search for a flight.
2. Open `/search` and select a flight.
3. Review `/flight/:id`.
4. Enter traveler details at `/passengers`.
5. Review the fare at `/review`.
6. Complete the simulated payment at `/payment`.
7. View `/confirmation` and `/ticket/:id`.
8. Review trips at `/bookings` and account details at `/profile`.
9. Open `/admin` for the operations dashboard.
10. Use `/admin/flights`, `/admin/customers`, `/admin/bookings`, and `/admin/reports` for management screens.

This demo is frontend-only. SQL files in `database/` describe the intended data model; React uses mock JavaScript data and browser localStorage.
