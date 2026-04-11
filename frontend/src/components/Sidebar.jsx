import { NavLink, useNavigate } from 'react-router-dom'
import {
  LayoutDashboard,
  UploadCloud,
  Settings,
  HelpCircle,
  ShieldCheck,
} from 'lucide-react'

/** Fixed left navigation sidebar. */
function Sidebar() {
  const navigate = useNavigate()

  return (
    <aside className="sidebar">
      <div className="sidebar-logo">
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.625rem' }}>
          <ShieldCheck size={22} color="#ffffff" />
          <div>
            <div className="sidebar-logo-title">LARA</div>
            <div className="sidebar-logo-sub">AI Validator</div>
          </div>
        </div>
      </div>

      <nav className="sidebar-nav">
        <span className="sidebar-nav-label">Main</span>

        <NavLink
          to="/"
          end
          className={({ isActive }) => `sidebar-link${isActive ? ' active' : ''}`}
        >
          <LayoutDashboard size={18} />
          Dashboard
        </NavLink>

        <NavLink
          to="/upload"
          className={({ isActive }) => `sidebar-link${isActive ? ' active' : ''}`}
        >
          <UploadCloud size={18} />
          New Application
        </NavLink>

        <span className="sidebar-nav-label" style={{ marginTop: '1rem' }}>System</span>

        {/* Decorative links — no routes wired */}
        <button className="sidebar-link" onClick={() => { }}>
          <Settings size={18} />
          Settings
        </button>

        <button className="sidebar-link" onClick={() => { }}>
          <HelpCircle size={18} />
          Support
        </button>
      </nav>

      {/* <div className="sidebar-bottom">
        <div style={{ fontSize: '0.7rem', color: 'var(--on-surface-muted)', fontFamily: 'Inter, sans-serif' }}>
          TfL LARA Reviewer v1.0
        </div>
      </div> */}
    </aside>
  )
}

export default Sidebar
