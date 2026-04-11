import { useState, useEffect } from 'react'
import { useParams, useNavigate, Link } from 'react-router-dom'
import axios from 'axios'
import ReactMarkdown from 'react-markdown'
import {
  ArrowLeft, Download, CheckCircle, XCircle, AlertCircle,
  MinusCircle, Loader, ShieldCheck,
} from 'lucide-react'
import { motion } from 'framer-motion'
import { API_BASE } from '../api/client'

const STATUS_META = {
  PASS:   { label: 'Pass',   color: 'var(--success-container)', bg: 'rgba(163,246,156,0.25)', Icon: CheckCircle },
  FAIL:   { label: 'Fail',   color: 'var(--error)',             bg: 'var(--error-bg)',         Icon: XCircle },
  MANUAL: { label: 'Manual', color: '#7a4f00',                  bg: '#fef3cd',                 Icon: AlertCircle },
  NA:     { label: 'N/A',    color: 'var(--outline)',           bg: 'var(--surface-low)',      Icon: MinusCircle },
}

/** Single rule row inside a section card. */
function RuleRow({ rule }) {
  const meta = STATUS_META[rule.status] ?? STATUS_META.NA
  const { Icon } = meta
  return (
    <div className="rule-row">
      <span className="rule-row-id">R{rule.rule_id}</span>
      <div className="rule-row-text">
        <div className="rule-row-name">{rule.rule}</div>
        {rule.message && <div className="rule-row-msg">{rule.message}</div>}
      </div>
      <span className="rule-status-pill" style={{ color: meta.color, background: meta.bg }}>
        <Icon size={11} />
        {meta.label}
      </span>
    </div>
  )
}

/** Animated score bar. */
function ScoreBar({ score }) {
  const color =
    score >= 80 ? 'var(--success-container)'
    : score >= 50 ? '#d4900a'
    : 'var(--error)'

  return (
    <div className="score-bar-track">
      <motion.div
        className="score-bar-fill"
        initial={{ width: 0 }}
        animate={{ width: `${score}%` }}
        transition={{ duration: 0.9, ease: 'easeOut', delay: 0.3 }}
        style={{ background: color }}
      />
    </div>
  )
}

function ReviewPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState(false)

  useEffect(() => {
    const fetchReview = async () => {
      try {
        const res = await axios.get(`${API_BASE}/applications/${id}/review/`)
        setData(res.data)
      } catch (err) {
        if (err.response?.status === 404) {
          /* Validation not yet complete — redirect to processing page */
          navigate(`/processing/${id}`)
        } else {
          setError('Could not load validation result. Please try again.')
        }
      } finally {
        setLoading(false)
      }
    }
    fetchReview()
  }, [id, navigate])

  const downloadReport = async () => {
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

  if (!data && !loading && !error) return null

  /* ---- Loading state ---- */
  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '60vh', flexDirection: 'column', gap: '1rem', color: 'var(--on-surface-muted)' }}>
        <Loader size={32} className="spin" color="var(--primary)" />
        <span>Loading validation summary…</span>
      </div>
    )
  }

  /* ---- Error state ---- */
  if (error) {
    return (
      <div>
        <Link to="/" className="btn-ghost" style={{ marginBottom: '1.5rem', display: 'inline-flex' }}>
          <ArrowLeft size={16} /> Back to Dashboard
        </Link>
        <div className="alert-error"><AlertCircle size={16} /> {error}</div>
      </div>
    )
  }

  const { decision, applicant_name, rules_check = [], sections, markdown_summary } = data

  /* ---- Score computation ---- */
  const effective = rules_check.filter((r) => r.status !== 'NA')
  const passed    = effective.filter((r) => r.status === 'PASS').length
  const failed    = effective.filter((r) => r.status === 'FAIL').length
  const manual    = effective.filter((r) => r.status === 'MANUAL').length
  const na        = rules_check.length - effective.length
  const score     = effective.length > 0 ? Math.round((passed / effective.length) * 100) : 0

  const scoreColor =
    score >= 80 ? 'var(--success-container)'
    : score >= 50 ? '#d4900a'
    : 'var(--error)'

  /* ---- Group rules by section ---- */
  const grouped = {}
  for (const rule of rules_check) {
    const sec = rule.section
    if (!grouped[sec]) grouped[sec] = []
    grouped[sec].push(rule)
  }

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
      <Link to="/" className="btn-ghost" style={{ marginBottom: '1.5rem', display: 'inline-flex' }}>
        <ArrowLeft size={16} /> Back to Dashboard
      </Link>

      {/* ── Header card ─────────────────────────────────── */}
      <div className="results-header-card">
        <div>
          <div className="results-decision-label">Validation Decision</div>
          <div className="results-decision" style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <ShieldCheck size={28} color="rgba(255,255,255,0.9)" />
            {decision === 'Approved'
              ? 'Application Approved'
              : decision === 'Rejected'
              ? 'Application Rejected'
              : 'Manual Review Required'}
          </div>
          <div style={{ marginTop: '0.5rem', fontSize: '0.72rem', color: 'rgba(255,255,255,0.6)', fontFamily: 'Inter, sans-serif' }}>
            {applicant_name} · APP-{String(id).padStart(4, '0')}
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
            {downloading ? <Loader size={15} className="spin" /> : <Download size={15} />}
            {downloading ? 'Downloading…' : 'Download Report'}
          </button>
        </div>
      </div>

      {/* ── Score + count chips ──────────────────────────── */}
      <div className="review-score-row">
        {/* Score card */}
        <div className="score-card">
          <div className="score-card-label">Verification Integrity Score</div>
          <div className="score-value" style={{ color: scoreColor }}>
            {score}
            <span style={{ fontSize: '1.25rem', fontWeight: 500, color: 'var(--on-surface-muted)' }}>/100</span>
          </div>
          <ScoreBar score={score} />
          <div style={{ fontSize: '0.72rem', color: 'var(--on-surface-muted)', fontFamily: 'Inter', marginTop: '0.5rem' }}>
            {passed} of {effective.length} applicable rules passed
          </div>
        </div>

        {/* Count chips */}
        <div className="review-count-chips">
          {[
            { label: 'Passed',  count: passed, color: 'var(--success-container)', bg: 'rgba(163,246,156,0.25)' },
            { label: 'Failed',  count: failed, color: 'var(--error)',             bg: 'var(--error-bg)' },
            { label: 'Manual',  count: manual, color: '#7a4f00',                  bg: '#fef3cd' },
            { label: 'N/A',     count: na,     color: 'var(--outline)',           bg: 'var(--surface-low)' },
          ].map(({ label, count, color, bg }) => (
            <div key={label} className="count-chip" style={{ color, background: bg }}>
              <span className="count-chip-num">{count}</span>
              <span className="count-chip-label">{label}</span>
            </div>
          ))}
        </div>
      </div>

      {/* ── AI Markdown Summary ──────────────────────────── */}
      {markdown_summary && (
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
              {markdown_summary}
            </ReactMarkdown>
          </div>
        </div>
      )}

      {/* ── Rule sections ────────────────────────────────── */}
      {Object.keys(grouped)
        .sort((a, b) => Number(a) - Number(b))
        .map((secNum) => {
          const secLabel =
            sections?.[secNum] ?? sections?.[Number(secNum)] ?? `Section ${secNum}`
          return (
            <div key={secNum} className="report-card" style={{ marginBottom: '1rem' }}>
              <div className="report-card-title">{secLabel}</div>
              <div className="rules-list">
                {grouped[secNum].map((rule) => (
                  <RuleRow key={rule.rule_id} rule={rule} />
                ))}
              </div>
            </div>
          )
        })}
    </motion.div>
  )
}

export default ReviewPage
