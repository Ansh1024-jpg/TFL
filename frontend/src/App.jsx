import { Routes, Route } from 'react-router-dom'
import Sidebar from './components/Sidebar.jsx'
import TopNav from './components/TopNav.jsx'
import DashboardPage from './pages/DashboardPage.jsx'
import UploadPage from './pages/UploadPage.jsx'
import ProcessingPage from './pages/ProcessingPage.jsx'
import ResultsPage from './pages/ResultsPage.jsx'
import ReviewPage from './pages/ReviewPage.jsx'

function App() {
  return (
    <div className="app-shell">
      <Sidebar />
      <div className="main-area">
        <TopNav />
        <main className="page-content">
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/upload" element={<UploadPage />} />
            <Route path="/processing/:id" element={<ProcessingPage />} />
            <Route path="/results/:id" element={<ResultsPage />} />
            <Route path="/review/:id" element={<ReviewPage />} />
          </Routes>
        </main>
      </div>
    </div>
  )
}

export default App
