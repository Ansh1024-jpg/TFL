import { useState, useEffect, useCallback, Fragment } from 'react'
import { useNavigate } from 'react-router-dom'
import axios from 'axios'
import { UploadCloud, FileText, Clock, CheckCircle, AlertCircle, RefreshCw, Trash2, X } from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import { API_BASE } from '../api/client'

/** Format an ISO date string to a readable short date. */
function formatDate(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
}

/** Returns the appropriate row navigation target based on application status. */
function rowRoute(app) {
  if (['Approved', 'Review', 'Rejected'].includes(app.status)) {
    return `/review/${app.id}`
  }
  if (['Processing', 'Pending'].includes(app.status)) {
    return `/processing/${app.id}`
  }
  return null
}

/** Inline confirmation dialog rendered inside the table row. */
function DeleteConfirm({ app, onConfirm, onCancel, deleting }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: -4 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -4 }}
      transition={{ duration: 0.15 }}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: '0.75rem',
        background: 'var(--error-bg)',
        borderRadius: '0.5rem',
        padding: '0.625rem 0.875rem',
        fontSize: '0.8rem',
        color: 'var(--error)',
        fontWeight: 500,
      }}
    >
      <AlertCircle size={14} style={{ flexShrink: 0 }} />
      <span style={{ flex: 1 }}>
        Delete <strong>APP-{String(app.id).padStart(4, '0')}</strong>? This cannot be undone.
      </span>
      <button
        onClick={onConfirm}
        disabled={deleting}
        style={{
          background: 'var(--error)',
          color: '#fff',
          border: 'none',
          borderRadius: '0.375rem',
          padding: '0.3rem 0.75rem',
          fontSize: '0.75rem',
          fontWeight: 700,
          cursor: deleting ? 'not-allowed' : 'pointer',
          opacity: deleting ? 0.6 : 1,
          display: 'flex',
          alignItems: 'center',
          gap: '0.3rem',
        }}
      >
        {deleting ? <RefreshCw size={12} className="spin" /> : <Trash2 size={12} />}
        {deleting ? 'Deleting…' : 'Delete'}
      </button>
      <button
        onClick={onCancel}
        disabled={deleting}
        aria-label="Cancel delete"
        style={{
          background: 'none',
          border: 'none',
          cursor: 'pointer',
          color: 'var(--error)',
          display: 'flex',
          padding: '0.2rem',
        }}
      >
        <X size={14} />
      </button>
    </motion.div>
  )
}

function DashboardPage() {
  const [applications, setApplications] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  /** ID of the application currently showing the delete confirmation. */
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  /** ID of the application currently being deleted (shows spinner). */
  const [deletingId, setDeletingId] = useState(null)
  const navigate = useNavigate()

  const fetchApplications = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await axios.get(`${API_BASE}/applications/`)
      setApplications(res.data)
    } catch {
      setError('Failed to load applications. Is the backend running?')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchApplications()
  }, [fetchApplications])

  const handleDeleteConfirm = async (id) => {
    setDeletingId(id)
    try {
      await axios.delete(`${API_BASE}/applications/${id}`)
      setApplications((prev) => prev.filter((a) => a.id !== id))
      setConfirmDeleteId(null)
    } catch {
      setError(`Failed to delete application APP-${String(id).padStart(4, '0')}. Please try again.`)
      setConfirmDeleteId(null)
    } finally {
      setDeletingId(null)
    }
  }

  const total = applications.length
  const pending = applications.filter((a) => ['Pending', 'Processing'].includes(a.status)).length
  const approved = applications.filter((a) => a.status === 'Approved').length

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
      <div className="page-heading">
        <h1 className="page-title">Welcome back.</h1>
        <p className="page-sub">
          {pending > 0
            ? `${pending} application${pending === 1 ? '' : 's'} pending review.`
            : 'All applications are up to date.'}
        </p>
      </div>

      {/* Stat Cards */}
      <div className="stats-row">
        <div className="stat-card">
          <div className="stat-card-label">Total Applications</div>
          <div className="stat-card-value">{total}</div>
          <span className="stat-card-badge badge-total">
            <FileText size={10} /> All time
          </span>
        </div>

        <div className="stat-card">
          <div className="stat-card-label">Pending AI Review</div>
          <div className="stat-card-value">{pending}</div>
          {pending > 0 && (
            <span className="stat-card-badge badge-urgent">
              <Clock size={10} /> Urgent
            </span>
          )}
        </div>

        <div className="stat-card">
          <div className="stat-card-label">Approved</div>
          <div className="stat-card-value">{approved}</div>
          <span className="stat-card-badge badge-live">
            <CheckCircle size={10} /> Verified
          </span>
        </div>
      </div>

      {/* Applications Table */}
      <div className="section-header">
        <span className="section-title">Recent Submissions</span>
        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
          <button className="icon-btn" onClick={fetchApplications} title="Refresh" aria-label="Refresh applications">
            <RefreshCw size={16} />
          </button>
          <button
            className="btn-primary"
            style={{ padding: '0.5rem 1rem', fontSize: '0.85rem' }}
            onClick={() => navigate('/upload')}
          >
            <UploadCloud size={16} /> New Application
          </button>
        </div>
      </div>

      {error && (
        <div className="alert-error">
          <AlertCircle size={16} />
          {error}
        </div>
      )}

      <div className="app-table-wrap">
        {loading ? (
          <div className="empty-state">
            <RefreshCw size={32} className="spin empty-state-icon" style={{ margin: '0 auto 1rem' }} />
            <p className="empty-state-sub">Loading applications…</p>
          </div>
        ) : applications.length === 0 ? (
          <div className="empty-state">
            <UploadCloud size={40} className="empty-state-icon" style={{ margin: '0 auto 0.75rem' }} />
            <div className="empty-state-title">No applications yet</div>
            <p className="empty-state-sub">Submit a new application to get started.</p>
          </div>
        ) : (
          <table className="app-table">
            <thead>
              <tr>
                <th>Applicant</th>
                <th>App ID</th>
                <th>Submitted</th>
                <th>Status</th>
                <th style={{ width: '48px' }} />
              </tr>
            </thead>
            <tbody>
              {applications.map((app) => {
                const route = rowRoute(app)
                const showConfirm = confirmDeleteId === app.id
                return (
                  <Fragment key={app.id}>
                    <tr
                      onClick={() => !showConfirm && route && navigate(route)}
                      style={{ cursor: showConfirm ? 'default' : route ? 'pointer' : 'default' }}
                    >
                      <td>
                        <div className="applicant-name">{app.applicant_name || 'Unknown'}</div>
                        <div className="applicant-type">PHV Application</div>
                      </td>
                      <td>
                        <span className="table-id">APP-{String(app.id).padStart(4, '0')}</span>
                      </td>
                      <td>
                        <span className="table-date">{formatDate(app.created_at)}</span>
                      </td>
                      <td>
                        <span className={`status-badge status-${app.status}`}>{app.status}</span>
                      </td>
                      <td>
                        <button
                          className="icon-btn"
                          aria-label={`Delete application APP-${String(app.id).padStart(4, '0')}`}
                          title="Delete application"
                          onClick={(e) => {
                            e.stopPropagation()
                            setConfirmDeleteId(showConfirm ? null : app.id)
                          }}
                          style={{ color: showConfirm ? 'var(--error)' : undefined }}
                        >
                          <Trash2 size={15} />
                        </button>
                      </td>
                    </tr>

                    {/* Inline confirmation row */}
                    <AnimatePresence>
                      {showConfirm && (
                        <motion.tr
                          key={`confirm-${app.id}`}
                          initial={{ opacity: 0 }}
                          animate={{ opacity: 1 }}
                          exit={{ opacity: 0 }}
                          transition={{ duration: 0.15 }}
                        >
                          <td colSpan={5} style={{ padding: '0 1.25rem 0.75rem' }}>
                            <DeleteConfirm
                              app={app}
                              onConfirm={() => handleDeleteConfirm(app.id)}
                              onCancel={() => setConfirmDeleteId(null)}
                              deleting={deletingId === app.id}
                            />
                          </td>
                        </motion.tr>
                      )}
                    </AnimatePresence>
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
    </motion.div>
  )
}

export default DashboardPage
