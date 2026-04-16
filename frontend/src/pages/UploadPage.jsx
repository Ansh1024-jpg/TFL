import { useState, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import axios from 'axios'
import { UploadCloud, FileText, AlertCircle, ShieldCheck, X, Loader } from 'lucide-react'
import { motion } from 'framer-motion'
import { API_BASE } from '../api/client'

const ACCEPTED_PROOFS = '.pdf,.png,.jpg,.jpeg'
const APP_FORM_MAX_BYTES = 25 * 1024 * 1024   // 25 MB
const PROOF_MAX_BYTES    = 25 * 1024 * 1024   // 25 MB per file

function UploadPage() {
  const [appFormFile, setAppFormFile] = useState(null)
  const [proofFiles, setProofFiles] = useState([])
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [appDragOver, setAppDragOver] = useState(false)
  const [proofDragOver, setProofDragOver] = useState(false)
  const appInputRef = useRef(null)
  const proofInputRef = useRef(null)
  // Stable counter for unique list keys — module-scope counter causes key collisions across remounts
  const proofIdRef = useRef(0)
  const navigate = useNavigate()

  /* ---- Helpers ---- */
  const isPdf = (file) => file.type === 'application/pdf' || file.name.endsWith('.pdf')
  const isValid = (file) => /\.(pdf|png|jpg|jpeg)$/i.test(file.name)

  const handleAppDrop = (e) => {
    e.preventDefault()
    setAppDragOver(false)
    const file = e.dataTransfer.files[0]
    if (!file) return
    if (!isPdf(file)) { setError('Application form must be a PDF file.'); return }
    if (file.size > APP_FORM_MAX_BYTES) { setError('Application form must be 25 MB or smaller.'); return }
    setAppFormFile(file)
  }

  const handleProofDrop = (e) => {
    e.preventDefault()
    setProofDragOver(false)
    const valid = Array.from(e.dataTransfer.files).filter(isValid)
    const oversized = valid.filter((f) => f.size > PROOF_MAX_BYTES)
    if (oversized.length) {
      setError(`${oversized.map((f) => f.name).join(', ')} exceed${oversized.length === 1 ? 's' : ''} the 25 MB limit.`)
      return
    }
    if (valid.length) setProofFiles((prev) => [...prev, ...valid.map((f) => ({ id: ++proofIdRef.current, file: f }))])
  }

  const removeProof = (id) => {
    setProofFiles((prev) => prev.filter((p) => p.id !== id))
  }

  /* ---- Submit ---- */
  const runValidation = async () => {
    if (!appFormFile) {
      setError('Please upload the Primary Application Form (PDF).')
      return
    }
    if (appFormFile.size > APP_FORM_MAX_BYTES) {
      setError('Application form must be 25 MB or smaller.')
      return
    }
    if (proofFiles.length === 0) {
      setError('Please upload at least one Supporting Document.')
      return
    }
    const oversized = proofFiles.filter(({ file }) => file.size > PROOF_MAX_BYTES)
    if (oversized.length) {
      setError(`${oversized.map(({ file }) => file.name).join(', ')} exceed${oversized.length === 1 ? 's' : ''} the 25 MB limit.`)
      return
    }

    setError('')
    setSubmitting(true)

    const formData = new FormData()
    formData.append('application_form', appFormFile)
    proofFiles.forEach(({ file }) => formData.append('supporting_docs', file))

    try {
      const res = await axios.post(`${API_BASE}/applications/submit-lara/`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      navigate(`/processing/${res.data.application_id}`)
    } catch {
      setError('Submission failed. Please check that the backend is running.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
      <div className="page-heading">
        <h1 className="page-title">Upload Application Documents</h1>
        <p className="page-sub">Upload the application form and all supporting evidence for AI validation.</p>
      </div>

      {error && (
        <div className="alert-error">
          <AlertCircle size={16} />
          {error}
        </div>
      )}

      <div className="upload-grid">
        {/* Application Form */}
        <div className="upload-card">
          <div className="upload-card-title">Main Application Form</div>
          <div className="upload-card-sub">Upload the primary PHV application PDF (Form D1 or equivalent).</div>

          <div
            className={`upload-zone${appDragOver ? ' dragover' : ''}${appFormFile ? ' has-file' : ''}`}
            onClick={() => appInputRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setAppDragOver(true) }}
            onDragLeave={() => setAppDragOver(false)}
            onDrop={handleAppDrop}
            role="button"
            tabIndex={0}
            aria-label="Upload application form"
            onKeyDown={(e) => e.key === 'Enter' && appInputRef.current?.click()}
          >
            <input
              ref={appInputRef}
              type="file"
              accept=".pdf"
              style={{ display: 'none' }}
              onChange={(e) => {
                const file = e.target.files[0]
                if (!file) return
                if (file.size > APP_FORM_MAX_BYTES) { setError('Application form must be 25 MB or smaller.'); return }
                setAppFormFile(file)
              }}
            />
            <UploadCloud size={32} className="upload-zone-icon" />
            {appFormFile ? (
              <>
                <span className="upload-zone-text" style={{ color: 'var(--success-container)' }}>
                  1 file selected
                </span>
                <span className="upload-zone-hint">Click to replace</span>
              </>
            ) : (
              <>
                <span className="upload-zone-text">Drop PDF here or click to browse</span>
                <span className="upload-zone-hint">PDF only · Max 25 MB</span>
              </>
            )}
          </div>

          {appFormFile && (
            <div className="file-list">
              <div className="file-chip">
                <FileText size={12} />
                <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {appFormFile.name}
                </span>
                <button
                  onClick={(e) => { e.stopPropagation(); setAppFormFile(null) }}
                  aria-label={`Remove ${appFormFile.name}`}
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--on-surface-muted)', display: 'flex', padding: 0 }}
                >
                  <X size={12} />
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Supporting Documents */}
        <div className="upload-card">
          <div className="upload-card-title">Supporting Documents</div>
          <div className="upload-card-sub">Upload ID proofs, utility bills, passports, DBS certificate, etc.</div>

          <div
            className={`upload-zone${proofDragOver ? ' dragover' : ''}${proofFiles.length > 0 ? ' has-file' : ''}`}
            onClick={() => proofInputRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setProofDragOver(true) }}
            onDragLeave={() => setProofDragOver(false)}
            onDrop={handleProofDrop}
            role="button"
            tabIndex={0}
            aria-label="Upload supporting documents"
            onKeyDown={(e) => e.key === 'Enter' && proofInputRef.current?.click()}
          >
            <input
              ref={proofInputRef}
              type="file"
              accept={ACCEPTED_PROOFS}
              multiple
              style={{ display: 'none' }}
              onChange={(e) => {
                const valid = Array.from(e.target.files).filter(isValid)
                const oversized = valid.filter((f) => f.size > PROOF_MAX_BYTES)
                if (oversized.length) {
                  setError(`${oversized.map((f) => f.name).join(', ')} exceed${oversized.length === 1 ? 's' : ''} the 25 MB limit.`)
                  return
                }
                setProofFiles((prev) => [...prev, ...valid.map((f) => ({ id: ++proofIdRef.current, file: f }))])
              }}
            />
            <UploadCloud size={32} className="upload-zone-icon" />
            {proofFiles.length > 0 ? (
              <>
                <span className="upload-zone-text" style={{ color: 'var(--success-container)' }}>
                  {proofFiles.length} file{proofFiles.length === 1 ? '' : 's'} selected
                </span>
                <span className="upload-zone-hint">Click or drop to add more</span>
              </>
            ) : (
              <>
                <span className="upload-zone-text">Drop files here or click to browse</span>
                <span className="upload-zone-hint">PDF, PNG, JPG · Max 25 MB per file</span>
              </>
            )}
          </div>

          {proofFiles.length > 0 && (
            <div className="file-list">
              {proofFiles.map(({ id, file }) => (
                <div className="file-chip" key={id}>
                  <FileText size={12} />
                  <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {file.name}
                  </span>
                  <button
                    onClick={(e) => { e.stopPropagation(); removeProof(id) }}
                    aria-label={`Remove ${file.name}`}
                    style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--on-surface-muted)', display: 'flex', padding: 0 }}
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Guidelines */}
      <div style={{
        background: 'rgba(0, 63, 135, 0.05)',
        borderRadius: '0.625rem',
        padding: '1rem 1.25rem',
        marginBottom: '1.5rem',
        fontSize: '0.8rem',
        color: 'var(--on-surface-muted)',
      }}>
        <strong style={{ color: 'var(--primary)', display: 'block', marginBottom: '0.375rem' }}>
          Document Guidelines
        </strong>
        Ensure all documents are clearly readable · All pages must be included in scanned PDFs · Photographs must be recent (within 6 months)
      </div>

      <button
        className="btn-primary"
        style={{ width: '100%', padding: '1rem' }}
        onClick={runValidation}
        disabled={submitting}
      >
        {submitting
          ? <><Loader size={18} className="spin" /> Submitting…</>
          : <><ShieldCheck size={20} /> Start AI Verification</>
        }
      </button>
    </motion.div>
  )
}

export default UploadPage
