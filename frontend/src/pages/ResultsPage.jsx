import { useState, useEffect } from 'react'
import { useParams, useNavigate, Link } from 'react-router-dom'
import axios from 'axios'
import ReactMarkdown from 'react-markdown'
import { Download, ArrowLeft, AlertCircle, CheckCircle, XCircle, Clock, Loader } from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'

const API_BASE = 'http://localhost:8000'

/** Decision-specific display helpers. */
const DECISION_META = {
  Approved: { icon: CheckCircle, iconColor: 'var(--success-container)', label: 'Approved' },
  Review: { icon: AlertCircle, iconColor: '#7a4f00', label: 'Manual Review Required' },
  Rejected: { icon: XCircle, iconColor: 'var(--error)', label: 'Rejected' },
}

function ResultsPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState(false)

  useEffect(() => {
    const fetchResult = async () => {
      try {
        const res = await axios.get(`${API_BASE}/applications/${id}/status/`)
        if (res.data.result) {
          setResult(res.data.result)
        } else if (res.data.status.includes('Error') || res.data.status.includes('Fatal')) {
          setError(res.data.status)
        } else {
          /* Still processing — redirect back to the processing page */
          navigate(`/processing/${id}`)
        }
      } catch {
        setError('Could not load validation result. Please try again.')
      } finally {
        setLoading(false)
      }
    }

    fetchResult()
  }, [id, navigate])

  const downloadReport = async () => {
    if (!result) return
    setDownloading(true)
    try {
      const response = await axios({
        url: `${API_BASE}/applications/${id}/download-report/`,
        method: 'GET',
        responseType: 'blob',
      })
      const blob = new Blob([response.data], { type: 'application/pdf' })
      const url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', `LARA_Report_APP-${String(id).padStart(4, '0')}.pdf`)
      document.body.appendChild(link)
      link.click()
      link.parentNode.removeChild(link)
      window.URL.revokeObjectURL(url)
    } catch {
      setError('Failed to download report. Please try again.')
    } finally {
      setDownloading(false)
    }
  }

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '60vh', flexDirection: 'column', gap: '1rem', color: 'var(--on-surface-muted)' }}>
        <Loader size={32} className="spin" color="var(--primary)" />
        <span>Loading validation result…</span>
      </div>
    )
  }

  const decision = result?.decision
  const meta = DECISION_META[decision] || DECISION_META.Review
  const DecisionIcon = meta.icon

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
      {/* Back link */}
      <Link to="/" className="btn-ghost" style={{ marginBottom: '1.5rem', display: 'inline-flex' }}>
        <ArrowLeft size={16} /> Back to Dashboard
      </Link>

      {error && (
        <div className="alert-error" style={{ marginBottom: '1.5rem' }}>
          <AlertCircle size={16} /> {error}
        </div>
      )}

      {result && (
        <AnimatePresence>
          {/* Header card with gradient */}
          <div className="results-header-card">
            <div>
              <div className="results-decision-label">Validation Decision</div>
              <div className="results-decision" style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                <DecisionIcon size={28} color={meta.iconColor} />
                {meta.label}
              </div>
              <div style={{ marginTop: '0.5rem', fontFamily: 'Inter, sans-serif', fontSize: '0.72rem', color: 'rgba(255,255,255,0.6)' }}>
                Application ID: APP-{String(id).padStart(4, '0')}
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '0.75rem' }}>
              <span className={`decision-badge decision-${decision}`}>{decision}</span>
              <button
                className="btn-secondary"
                onClick={downloadReport}
                disabled={downloading}
                aria-label="Download PDF report"
              >
                {downloading
                  ? <Loader size={15} className="spin" />
                  : <Download size={15} />
                }
                {downloading ? 'Downloading…' : 'Download Report'}
              </button>
            </div>
          </div>

          {/* Markdown summary */}
          <div className="report-card">
            <div className="report-card-title">AI Validation Summary</div>
            <div className="report-markdown">
              <ReactMarkdown
                components={{
                  h2: ({ node, ...props }) => <h2 {...props} />,
                  h3: ({ node, ...props }) => <h3 {...props} />,
                  ul: ({ node, ...props }) => <ul {...props} />,
                  li: ({ node, ...props }) => <li {...props} />,
                  p: ({ node, ...props }) => <p {...props} />,
                  strong: ({ node, ...props }) => <strong {...props} />,
                  blockquote: ({ node, ...props }) => <blockquote {...props} />,
                }}
              >
                {result.summary || '*No summary available.*'}
              </ReactMarkdown>
            </div>
          </div>
        </AnimatePresence>
      )}
    </motion.div>
  )
}

export default ResultsPage
