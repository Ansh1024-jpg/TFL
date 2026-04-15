import { useState, useEffect, useRef } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import axios from 'axios'
import { CheckCircle, Clock, Loader, AlertCircle, FileSearch, BrainCircuit, ClipboardCheck } from 'lucide-react'
import { motion } from 'framer-motion'
import { API_BASE } from '../api/client'

const POLL_INTERVAL = 1500
const POLL_TIMEOUT_MS = 5 * 60 * 1000  // 5 minutes
const MAX_CONSECUTIVE_ERRORS = 3

/** Derive which processing step is currently active from the status message. */
function deriveStep(statusMsg) {
  const msg = (statusMsg || '').toLowerCase()
  if (msg.includes('validation complete')) return 3
  // Step 2: rule engine, PDF generation, any AI/validation phase
  if (msg.includes('rule') || msg.includes('validat') || msg.includes('generating') || msg.includes('pdf') || msg.includes('gemini') || msg.includes('ai')) return 2
  // Step 1: all document reading/extraction phases — includes "analysing supporting document N of M"
  if (msg.includes('extract') || msg.includes('analys') || msg.includes('ocr') || msg.includes('text') || msg.includes('document')) return 1
  return 0
}

const STEPS = [
  { label: 'OCR Extraction', sub: 'Reading text from uploaded documents', icon: FileSearch },
  { label: 'AI Analysis', sub: 'AI cross-referencing fields and evidence', icon: BrainCircuit },
  { label: 'Validation & Report', sub: 'Applying validation rules, generating PDF', icon: ClipboardCheck },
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
  const [isComplete, setIsComplete] = useState(false)
  // Mutable refs — no re-render needed
  const consecutiveErrorsRef = useRef(0)
  const startTimeRef = useRef(Date.now())

  useEffect(() => {
    let interval = setInterval(async () => {
      // Timeout guard: stop polling after POLL_TIMEOUT_MS
      if (Date.now() - startTimeRef.current > POLL_TIMEOUT_MS) {
        clearInterval(interval)
        setErrorMsg('Validation timed out. Please refresh or contact support.')
        return
      }

      try {
        const res = await axios.get(`${API_BASE}/applications/${id}/status/`)
        consecutiveErrorsRef.current = 0  // reset on success
        const { status, result } = res.data

        setStatusMessage(status)
        // Only advance the step — never go backwards, regardless of status text
        setActiveStep((prev) => Math.max(prev, deriveStep(status)))

        if (result) {
          clearInterval(interval)
          // Mark all steps done and hold on the completion screen briefly so the
          // user can see every stage tick to "done" before we navigate away.
          setActiveStep(3)
          setIsComplete(true)
          return
        }

        if (status.toLowerCase().includes('error') || status.toLowerCase().includes('fatal')) {
          clearInterval(interval)
          setErrorMsg(status)
        }
      } catch (err) {
        consecutiveErrorsRef.current += 1
        // Stop on permanent errors (auth/bad request) or repeated failures
        const status = err.response?.status
        const isPermanent = status === 400 || status === 401 || status === 403 || status === 404
        if (isPermanent || consecutiveErrorsRef.current >= MAX_CONSECUTIVE_ERRORS) {
          clearInterval(interval)
          setErrorMsg(
            isPermanent
              ? `Server error (${status}). Please return to the dashboard and try again.`
              : 'Connection lost. Please refresh the page.'
          )
        }
      }
    }, POLL_INTERVAL)

    return () => clearInterval(interval)
  }, [id, navigate])

  // Navigate to the review page after a short pause so the user sees all stages complete
  useEffect(() => {
    if (!isComplete) return
    const timer = setTimeout(() => navigate(`/review/${id}`), 2000)
    return () => clearTimeout(timer)
  }, [isComplete, id, navigate])

  /* Progress bar percentage — reaches 100% when all steps are done */
  const progressPct = isComplete ? 100 : Math.min(activeStep * 33 + (activeStep < 3 ? 10 : 0), 99)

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
                if (activeStep >= 3 || activeStep > stepNum) status = 'done'
                else if (activeStep === stepNum) status = 'active'

                return (
                  <div key={step.label} className={`step-item${status === 'done' ? ' step-done' : ''}`}>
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
