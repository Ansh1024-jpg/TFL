import { Routes, Route, Link } from 'react-router-dom'
import Sidebar from './components/Sidebar.jsx'
import TopNav from './components/TopNav.jsx'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import DashboardPage from './pages/DashboardPage.jsx'
import UploadPage from './pages/UploadPage.jsx'
import ProcessingPage from './pages/ProcessingPage.jsx'
import ResultsPage from './pages/ResultsPage.jsx'
import ReviewPage from './pages/ReviewPage.jsx'

function NotFoundPage() {
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        minHeight: '60vh',
        gap: '1rem',
        color: 'var(--on-surface-muted)',
      }}
    >
      <p style={{ fontSize: '3rem', fontWeight: 700, color: 'var(--primary)' }}>404</p>
      <p style={{ fontSize: '1rem', fontWeight: 600 }}>Page not found.</p>
      <Link to="/" className="btn-primary">Back to Dashboard</Link>
    </div>
  )
}

function App() {
  return (
    <div className="app-shell">
      <Sidebar />
      <div className="main-area">
        <TopNav />
        <main className="page-content">
          <ErrorBoundary>
            <Routes>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/upload" element={<UploadPage />} />
              <Route path="/processing/:id" element={<ProcessingPage />} />
              <Route path="/results/:id" element={<ResultsPage />} />
              <Route path="/review/:id" element={<ReviewPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </ErrorBoundary>
        </main>
      </div>
    </div>
  )
}

export default App
