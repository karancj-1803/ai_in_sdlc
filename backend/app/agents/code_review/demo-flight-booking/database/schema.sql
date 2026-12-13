CREATE TABLE airports (
  airport_code VARCHAR(3) PRIMARY KEY,
  city VARCHAR(100) NOT NULL,
  airport_name VARCHAR(200) NOT NULL
);

CREATE TABLE flights (
  flight_id VARCHAR(20) PRIMARY KEY,
  airline_name VARCHAR(100) NOT NULL,
  flight_number VARCHAR(20) NOT NULL,
  origin_code VARCHAR(3) NOT NULL,
  destination_code VARCHAR(3) NOT NULL,
  departure_time VARCHAR(5) NOT NULL,
  arrival_time VARCHAR(5) NOT NULL,
  duration_minutes INTEGER NOT NULL,
  stops INTEGER DEFAULT 0,
  base_fare DECIMAL(10,2) NOT NULL,
  available_seats INTEGER NOT NULL,
  status VARCHAR(30) DEFAULT 'On Time'
);

CREATE TABLE customers (
  customer_id VARCHAR(20) PRIMARY KEY,
  full_name VARCHAR(150) NOT NULL,
  email VARCHAR(150) UNIQUE NOT NULL,
  phone VARCHAR(30),
  loyalty_tier VARCHAR(30),
  trip_count INTEGER DEFAULT 0
);

CREATE TABLE bookings (
  booking_id VARCHAR(20) PRIMARY KEY,
  customer_id VARCHAR(20) NOT NULL,
  flight_id VARCHAR(20) NOT NULL,
  booking_date DATE NOT NULL,
  travel_date DATE NOT NULL,
  total_amount DECIMAL(10,2) NOT NULL,
  booking_status VARCHAR(30) NOT NULL,
  passenger_name VARCHAR(150) NOT NULL,
  seat_number VARCHAR(10)
);
