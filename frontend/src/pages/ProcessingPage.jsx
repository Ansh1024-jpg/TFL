import { useState, useEffect } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import axios from 'axios'
import { CheckCircle, Clock, Loader, AlertCircle, FileSearch, BrainCircuit, ClipboardCheck } from 'lucide-react'
import { motion } from 'framer-motion'
import { API_BASE } from '../api/client'

const POLL_INTERVAL = 1500

/** Derive which processing step is currently active from the status message. */
function deriveStep(statusMsg) {
  const msg = (statusMsg || '').toLowerCase()
  if (msg.includes('validation complete')) return 3
  if (msg.includes('gemini') || msg.includes('ai') || msg.includes('validat') || msg.includes('rule')) return 2
  if (msg.includes('ocr') || msg.includes('extracting') || msg.includes('extract') || msg.includes('text')) return 1
  return 0
}

const STEPS = [
  { label: 'OCR Extraction', sub: 'Reading text from uploaded documents', icon: FileSearch },
  { label: 'AI Analysis', sub: 'AI cross-referencing fields and evidence', icon: BrainCircuit },
  { label: 'Validation & Report', sub: 'Applying 23-rule engine, generating PDF', icon: ClipboardCheck },
]

function StepIcon({ status }) {
  if (status === 'done') {
    return (
      <div className="step-icon done">
        <CheckCircle size={15} />
      </div>
    )
  }
  if (status === 'active') {
    return (
      <div className="step-icon active">
        <Loader size={15} className="spin" />
      </div>
    )
  }
  return (
    <div className="step-icon pending">
      <Clock size={15} />
    </div>
  )
}

function ProcessingPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [statusMessage, setStatusMessage] = useState('Initializing…')
  const [errorMsg, setErrorMsg] = useState('')
  const [activeStep, setActiveStep] = useState(0)

  useEffect(() => {
    let interval = setInterval(async () => {
      try {
        const res = await axios.get(`${API_BASE}/applications/${id}/status/`)
        const { status, result } = res.data

        setStatusMessage(status)
        setActiveStep(deriveStep(status))

        if (result) {
          clearInterval(interval)
          navigate(`/review/${id}`)
          return
        }

        if (status.toLowerCase().includes('error') || status.toLowerCase().includes('fatal')) {
          clearInterval(interval)
          setErrorMsg(status)
        }
      } catch {
        /* polling errors are transient — keep retrying */
      }
    }, POLL_INTERVAL)

    return () => clearInterval(interval)
  }, [id, navigate])

  /* Progress bar percentage: each step ~33% */
  const progressPct = Math.min(activeStep * 33 + (activeStep < 3 ? 10 : 0), 99)

  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: 'calc(100vh - 64px - 4rem)' }}>
      <motion.div
        className="processing-card"
        initial={{ opacity: 0, scale: 0.97 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.25 }}
      >
        <div className="processing-header">
          <div style={{ marginBottom: '1rem' }}>
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                width: 56,
                height: 56,
                borderRadius: '50%',
                background: 'rgba(0, 63, 135, 0.1)',
              }}
            >
              <Loader size={28} color="var(--primary)" className="spin" />
            </span>
          </div>
          <h2 className="processing-title">AI Verification Processing</h2>
          <p className="processing-sub">Do not close this window. Your application is being analysed.</p>
          <p style={{ fontSize: '0.75rem', color: 'var(--outline)', marginTop: '0.25rem', fontFamily: 'Inter, sans-serif' }}>
            Application ID: APP-{String(id).padStart(4, '0')}
          </p>
        </div>

        {errorMsg ? (
          <div className="alert-error">
            <AlertCircle size={16} />
            {errorMsg}
          </div>
        ) : (
          <>
            {/* Progress bar */}
            <div className="progress-bar-wrap">
              <motion.div
                className="progress-bar-fill"
                initial={{ width: '5%' }}
                animate={{ width: `${progressPct}%` }}
                transition={{ duration: 0.6, ease: 'easeInOut' }}
              />
            </div>

            {/* Steps */}
            <div className="steps-list">
              {STEPS.map((step, idx) => {
                const stepNum = idx + 1
                let status = 'pending'
                if (activeStep > stepNum) status = 'done'
                else if (activeStep === stepNum) status = 'active'

                return (
                  <div key={idx} className={`step-item${status === 'done' ? ' step-done' : ''}`}>
                    <StepIcon status={status} />
                    <div className="step-text-wrap">
                      <div className={`step-label${status === 'pending' ? ' pending' : ''}`}>
                        {step.label}
                      </div>
                      <div className="step-sub">{step.sub}</div>
                    </div>
                  </div>
                )
              })}
            </div>

            {/* Live status */}
            <div className="status-message">{statusMessage}</div>
          </>
        )}
      </motion.div>
    </div>
  )
}

export default ProcessingPage
