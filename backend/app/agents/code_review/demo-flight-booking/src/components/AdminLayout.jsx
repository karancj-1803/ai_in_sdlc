import Header from './Header.jsx'

export default function AdminLayout({ children }) {
  return (
    <div className="admin-shell">
      <Header admin />
      <main className="admin-main">{children}</main>
    </div>
  )
}
