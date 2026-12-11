const PROFILE_KEY = 'skyway_demo_profile'

const defaultProfile = {
  firstName: 'Aarav',
  lastName: 'Shah',
  email: 'aarav.shah@example.com',
  phone: '+91 98765 43210',
  dateOfBirth: '1992-08-14',
  nationality: 'India',
}

export function getProfile() {
  try {
    const stored = localStorage.getItem(PROFILE_KEY)
    return stored ? { ...defaultProfile, ...JSON.parse(stored) } : defaultProfile
  } catch {
    return defaultProfile
  }
}

export function saveProfile(profile) {
  localStorage.setItem(PROFILE_KEY, JSON.stringify(profile))
  return profile
}
