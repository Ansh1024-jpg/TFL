import { Bell, UserCircle } from 'lucide-react'

/** Fixed top navigation bar shown across all pages. */
function TopNav() {
  return (
    <header className="topnav">
      <div className="topnav-left">
        <span className="topnav-title">Verification Portal</span>
        <span className="topnav-sub">PHV / Taxi Licence Application Review</span>
      </div>

      <div className="topnav-right">
        <div className="session-pill">
          <span className="session-dot" />
          Secure Session Active
        </div>

        <button className="icon-btn" aria-label="Notifications">
          <Bell size={18} />
        </button>

        <button className="icon-btn" aria-label="Account">
          <UserCircle size={20} />
        </button>
      </div>
    </header>
  )
}

export default TopNav
