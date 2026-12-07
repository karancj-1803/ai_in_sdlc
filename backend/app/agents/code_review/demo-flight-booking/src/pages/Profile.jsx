import { useState } from 'react'
import Header from '../components/Header.jsx'
import Footer from '../components/Footer.jsx'
import { getProfile, saveProfile } from '../services/profileService.js'

export default function Profile() {
  const [profile, setProfile] = useState(() => getProfile())
  const [saved, setSaved] = useState(false)
  const update = (key, value) => setProfile(current => ({ ...current, [key]: value }))

  const save = () => {
    saveProfile(profile)
    setSaved(true)
  }

  return <><Header /><main className="page-shell"><div className="profile-layout"><aside className="profile-menu"><div className="profile-avatar">AS</div><h2>{profile.firstName} {profile.lastName}</h2><p>Gold member</p><nav><button className="active">Personal details</button><button>Travel preferences</button><button>Payment methods</button><button>Notifications</button></nav></aside><section className="profile-content"><p className="eyebrow">Account</p><h1>Personal details</h1><div className="form-grid"><label>First name<input value={profile.firstName} onChange={event => update('firstName', event.target.value)} /></label><label>Last name<input value={profile.lastName} onChange={event => update('lastName', event.target.value)} /></label><label>Email<input value={profile.email} onChange={event => update('email', event.target.value)} /></label><label>Phone<input value={profile.phone} onChange={event => update('phone', event.target.value)} /></label><label>Date of birth<input type="date" value={profile.dateOfBirth} onChange={event => update('dateOfBirth', event.target.value)} /></label><label>Nationality<select value={profile.nationality} onChange={event => update('nationality', event.target.value)}><option>India</option><option>United States</option></select></label></div><button className="primary-button" onClick={save}>Save changes</button>{saved && <p className="muted">Profile saved successfully.</p>}</section></div></main><Footer /></>
}
