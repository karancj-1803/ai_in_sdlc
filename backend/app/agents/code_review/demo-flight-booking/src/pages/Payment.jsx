import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Header from '../components/Header.jsx'

export default function Payment() {
  const navigate = useNavigate()
  const [couponCode, setCouponCode] = useState('')

  const applyCoupon = () => {
    const normalizedCoupon = couponCode.trim().toUpperCase()

    if (normalizedCoupon === 'SKY20') {
      sessionStorage.setItem('skyway_demo_coupon', 'SKY20')
    } else {
      sessionStorage.removeItem('skyway_demo_coupon')
    }
  }

  const paySecurely = () => {
    applyCoupon()
    navigate('/confirmation')
  }

  return <><Header /><main className="page-shell narrow"><section className="form-card payment-card"><p className="eyebrow">Secure payment</p><h1>Payment details</h1><div className="payment-tabs"><button className="active">Credit card</button><button>UPI</button><button>Net banking</button></div><div className="form-grid"><label className="wide">Cardholder name<input placeholder="Aarav Shah" /></label><label className="wide">Card number<input inputMode="numeric" placeholder="4242 4242 4242 4242" /></label><label>Expiry date<input placeholder="MM / YY" /></label><label>CVV<input type="password" placeholder="•••" /></label></div><label className="wide">Coupon code<input value={couponCode} onChange={event => setCouponCode(event.target.value)} placeholder="Enter coupon code" /></label><label className="checkbox-row"><input type="checkbox" /> Save this card for future trips</label><button className="primary-button full" onClick={paySecurely}>Pay securely</button></section></main></>
}
