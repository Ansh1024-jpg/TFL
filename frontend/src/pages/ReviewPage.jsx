import { useState, useEffect } from 'react'
import { useParams, useNavigate, Link } from 'react-router-dom'
import axios from 'axios'
import ReactMarkdown from 'react-markdown'
import rehypeSanitize from 'rehype-sanitize'
import {
  ArrowLeft, Download, CheckCircle, XCircle, AlertCircle,
  MinusCircle, Loader, ShieldCheck, FileText, TrendingUp,
  SlidersHorizontal, X,
} from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import { API_BASE } from '../api/client'
import useOverrideStore from '../stores/overrideStore'

const STATUS_META = {
  PASS:   { label: 'Pass',   color: 'var(--success-container)', bg: 'rgba(163,246,156,0.25)', Icon: CheckCircle },
  FAIL:   { label: 'Fail',   color: 'var(--error)',             bg: 'var(--error-bg)',         Icon: XCircle },
  MANUAL: { label: 'Manual', color: '#7a4f00',                  bg: '#fef3cd',                 Icon: AlertCircle },
  NA:     { label: 'N/A',    color: 'var(--outline)',           bg: 'var(--surface-low)',      Icon: MinusCircle },
}

/**
 * Inline officer override panel rendered inside the rule row.
 * Only shown for MANUAL (or already overridden) rules.
 */
function OverridePanel({ ruleId, applicationId, onSuccess, onCancel }) {
  const [pendingStatus, setPendingStatus] = useState(null)
  const [remark, setRemark] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const handleConfirm = async () => {
    if (!pendingStatus) return
    setSubmitting(true)
    setError('')
    try {
      const res = await axios.patch(
        `${API_BASE}/applications/${applicationId}/rules/${ruleId}/override/`,
        { status: pendingStatus, remark: remark.trim() || null },
      )
      onSuccess({ ruleId, status: res.data.status, remark: res.data.remark })
    } catch (err) {
      setError(err.response?.data?.detail ?? 'Override failed. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0, height: 0 }}
      animate={{ opacity: 1, height: 'auto' }}
      exit={{ opacity: 0, height: 0 }}
      transition={{ duration: 0.18 }}
      style={{ overflow: 'hidden' }}
    >
      <div style={{
        marginTop: '0.75rem',
        padding: '0.875rem 1rem',
        background: 'var(--surface-low)',
        borderRadius: '0.5rem',
        border: '1px solid var(--outline-variant)',
        display: 'flex',
        flexDirection: 'column',
        gap: '0.75rem',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--on-surface-muted)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
            Officer Decision
          </span>
          <button
            onClick={onCancel}
            aria-label="Close override panel"
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--outline)', display: 'flex', padding: '0.1rem' }}
          >
            <X size={14} />
          </button>
        </div>

        {/* Pass / Fail toggle */}
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          <button
            onClick={() => setPendingStatus('PASS')}
            aria-pressed={pendingStatus === 'PASS'}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
              padding: '0.4rem 0.9rem', borderRadius: '0.375rem', fontSize: '0.8rem', fontWeight: 600,
              cursor: 'pointer', transition: 'all 0.12s',
              border: pendingStatus === 'PASS' ? '2px solid var(--success-container)' : '2px solid var(--outline-variant)',
              background: pendingStatus === 'PASS' ? 'rgba(163,246,156,0.25)' : 'transparent',
              color: pendingStatus === 'PASS' ? 'var(--success-container)' : 'var(--on-surface-muted)',
            }}
          >
            <CheckCircle size={13} /> Pass
          </button>
          <button
            onClick={() => setPendingStatus('FAIL')}
            aria-pressed={pendingStatus === 'FAIL'}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
              padding: '0.4rem 0.9rem', borderRadius: '0.375rem', fontSize: '0.8rem', fontWeight: 600,
              cursor: 'pointer', transition: 'all 0.12s',
              border: pendingStatus === 'FAIL' ? '2px solid var(--error)' : '2px solid var(--outline-variant)',
              background: pendingStatus === 'FAIL' ? 'var(--error-bg)' : 'transparent',
              color: pendingStatus === 'FAIL' ? 'var(--error)' : 'var(--on-surface-muted)',
            }}
          >
            <XCircle size={13} /> Fail
          </button>
        </div>

        {/* Optional remark */}
        <input
          type="text"
          value={remark}
          onChange={(e) => setRemark(e.target.value)}
          placeholder="Remark (optional)"
          maxLength={300}
          style={{
            width: '100%', padding: '0.45rem 0.65rem', fontSize: '0.8rem',
            borderRadius: '0.375rem', border: '1px solid var(--outline-variant)',
            background: 'var(--surface)', color: 'var(--on-surface)',
            outline: 'none', boxSizing: 'border-box',
          }}
        />

        {error && (
          <div style={{ fontSize: '0.75rem', color: 'var(--error)', display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
            <AlertCircle size={12} /> {error}
          </div>
        )}

        {/* Actions */}
        <div style={{ display: 'flex', gap: '0.5rem', justifyContent: 'flex-end' }}>
          <button
            onClick={onCancel}
            style={{
              padding: '0.35rem 0.75rem', borderRadius: '0.375rem', fontSize: '0.78rem',
              background: 'none', border: '1px solid var(--outline-variant)',
              color: 'var(--on-surface-muted)', cursor: 'pointer',
            }}
          >
            Cancel
          </button>
          <button
            onClick={handleConfirm}
            disabled={!pendingStatus || submitting}
            style={{
              padding: '0.35rem 0.9rem', borderRadius: '0.375rem', fontSize: '0.78rem', fontWeight: 600,
              background: pendingStatus ? 'var(--primary)' : 'var(--outline-variant)',
              color: pendingStatus ? 'var(--on-primary)' : 'var(--on-surface-muted)',
              border: 'none', cursor: !pendingStatus || submitting ? 'not-allowed' : 'pointer',
              opacity: submitting ? 0.6 : 1, display: 'inline-flex', alignItems: 'center', gap: '0.3rem',
            }}
          >
            {submitting ? <><Loader size={12} className="spin" /> Saving…</> : 'Confirm'}
          </button>
        </div>
      </div>
    </motion.div>
  )
}

/** Single rule row inside a section card. */
function RuleRow({ rule, applicationId, onOverrideSuccess }) {
  const meta = STATUS_META[rule.status] ?? STATUS_META.NA
  const { Icon } = meta
  const [panelOpen, setPanelOpen] = useState(false)

  // A rule is eligible for override if it's MANUAL, or has already been overridden
  const canOverride = rule.status === 'MANUAL' || rule.officer_override === true

  const handleSuccess = (result) => {
    setPanelOpen(false)
    onOverrideSuccess(result)
  }

  return (
    <div className="rule-row" style={{ flexDirection: 'column', alignItems: 'stretch', gap: '0.5rem', padding: '0.85rem 1rem' }}>
      {/* Top line: ID + rule name + status pill + override button */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
        <span className="rule-row-id">R{rule.rule_id}</span>
        <div className="rule-row-name" style={{ flex: 1 }}>{rule.rule}</div>

        {/* Overridden badge — shown when officer already recorded a decision */}
        {rule.officer_override && !panelOpen && (
          <span style={{
            fontSize: '0.68rem', fontWeight: 600, padding: '0.15rem 0.5rem',
            borderRadius: '999px', background: 'var(--surface-low)',
            color: 'var(--on-surface-muted)', border: '1px solid var(--outline-variant)',
            letterSpacing: '0.03em', flexShrink: 0,
          }}>
            Overridden
          </span>
        )}

        <span className="rule-status-pill" style={{ color: meta.color, background: meta.bg, flexShrink: 0 }}>
          <Icon size={11} />
          {meta.label}
        </span>

        {/* Override toggle — only for eligible rules */}
        {canOverride && (
          <button
            onClick={() => setPanelOpen((o) => !o)}
            aria-label={panelOpen ? 'Close override panel' : 'Override this rule'}
            title={panelOpen ? 'Close' : 'Override'}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: '0.25rem',
              padding: '0.25rem 0.55rem', borderRadius: '0.3rem', fontSize: '0.72rem',
              background: panelOpen ? 'var(--primary)' : 'var(--surface-low)',
              color: panelOpen ? 'var(--on-primary)' : 'var(--on-surface-muted)',
              border: '1px solid var(--outline-variant)', cursor: 'pointer',
              fontWeight: 600, flexShrink: 0, transition: 'all 0.12s',
            }}
          >
            <SlidersHorizontal size={11} />
            Override
          </button>
        )}
      </div>

      {/* Finding / message */}
      {rule.message && (
        <div className="rule-row-msg" style={{ lineHeight: '1.55', color: 'var(--on-surface-muted)', fontSize: '0.8rem' }}>
          {rule.message}
        </div>
      )}

      {/* Meta row: document reference */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '1.25rem', marginTop: '0.15rem', flexWrap: 'wrap' }}>
        {rule.document_reference && (
          <span style={{ display: 'flex', alignItems: 'center', gap: '0.3rem', fontSize: '0.72rem', color: 'var(--outline)', fontFamily: 'Inter, sans-serif' }}>
            <FileText size={11} />
            <strong style={{ color: 'var(--on-surface-muted)' }}>Reference:</strong>
            {rule.document_reference}
          </span>
        )}
      </div>

      {/* Inline override panel */}
      <AnimatePresence>
        {panelOpen && (
          <OverridePanel
            key={`panel-${rule.rule_id}`}
            ruleId={rule.rule_id}
            applicationId={applicationId}
            onSuccess={handleSuccess}
            onCancel={() => setPanelOpen(false)}
          />
        )}
      </AnimatePresence>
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

/** Compute score from a rules array — mirrors backend _compute_score(). */
function computeScore(rulesCheck) {
  if (!rulesCheck || rulesCheck.length === 0) return 0
  const invalidForm = rulesCheck.some((r) => (r.message || '').includes('INVALID APPLICATION FORM'))
  if (invalidForm) return 0
  const effective = rulesCheck.filter((r) => r.status !== 'NA')
  if (effective.length === 0) return 0
  const passed = effective.filter((r) => r.status === 'PASS').length
  const failed = effective.filter((r) => r.status === 'FAIL').length
  let score = Math.max(0, Math.round(((passed - failed) / effective.length) * 100))
  const r14 = rulesCheck.find((r) => r.rule_id === 14 && r.status === 'FAIL')
  if (r14) score = Math.min(score, 5)
  return score
}

/** Derive decision from rules — mirrors backend derive_decision(). */
function deriveDecision(rulesCheck) {
  if (rulesCheck.some((r) => r.status === 'FAIL')) return 'Rejected'
  if (rulesCheck.some((r) => r.status === 'MANUAL')) return 'Review'
  return 'Approved'
}

function ReviewPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [rulesCheck, setRulesCheck] = useState([])
  const [liveDecision, setLiveDecision] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState(false)

  const setScore = useOverrideStore((state) => state.setScore)
  const setStatus = useOverrideStore((state) => state.setStatus)

  useEffect(() => {
    const fetchReview = async () => {
      try {
        const res = await axios.get(`${API_BASE}/applications/${id}/review/`)
        setData(res.data)
        setRulesCheck(res.data.rules_check ?? [])
      } catch (err) {
        if (err.response?.status === 404) {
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

  /** Called by RuleRow when an override is saved successfully. */
  const handleOverrideSuccess = ({ ruleId, status, remark }) => {
    // Build updated rules outside the setter so we can derive decision cleanly
    const updated = rulesCheck.map((r) => {
      if (r.rule_id !== ruleId) return r
      const base = { ...r, status, officer_override: true }
      if (remark) {
        base.message = (r.message || '') + ` [Officer: ${remark}]`
      }
      return base
    })
    const newDecision = deriveDecision(updated)
    setRulesCheck(updated)
    setLiveDecision(newDecision)
    setScore(Number(id), computeScore(updated))
    setStatus(Number(id), newDecision)
  }

  const downloadReport = async () => {
    setDownloading(true)
    let url = null
    try {
      const response = await axios({
        url: `${API_BASE}/applications/${id}/download-report/`,
        method: 'GET',
        responseType: 'blob',
      })
      const blob = new Blob([response.data], { type: 'application/pdf' })
      url = window.URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', `LARA_Report_APP-${String(id).padStart(4, '0')}.pdf`)
      document.body.appendChild(link)
      link.click()
      link.parentNode.removeChild(link)
    } catch {
      setError('Failed to download report. Please try again.')
    } finally {
      if (url) window.URL.revokeObjectURL(url)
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

  const { decision: apiDecision, applicant_name, sections, markdown_summary } = data
  // Use live decision if overrides have changed it; fall back to what the API returned
  const decision = liveDecision ?? apiDecision

  /* ---- Score computation from live rulesCheck state ---- */
  const effective = rulesCheck.filter((r) => r.status !== 'NA')
  const passed    = effective.filter((r) => r.status === 'PASS').length
  const failed    = effective.filter((r) => r.status === 'FAIL').length
  const manual    = effective.filter((r) => r.status === 'MANUAL').length
  const na        = rulesCheck.length - effective.length
  const score     = computeScore(rulesCheck)

  const scoreColor =
    score >= 80 ? 'var(--success-container)'
    : score >= 50 ? '#d4900a'
    : 'var(--error)'

  /* ---- Group rules by section ---- */
  const grouped = {}
  for (const rule of rulesCheck) {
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
            <ReactMarkdown rehypePlugins={[rehypeSanitize]}>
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
                  <RuleRow
                    key={rule.rule_id}
                    rule={rule}
                    applicationId={id}
                    onOverrideSuccess={handleOverrideSuccess}
                  />
                ))}
              </div>
            </div>
          )
        })}
    </motion.div>
  )
}

export default ReviewPage
