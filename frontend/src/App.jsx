import React, { useState } from 'react';
import axios from 'axios';
import ReactMarkdown from 'react-markdown';
import { 
  Upload, 
  CheckCircle, 
  XCircle, 
  AlertCircle, 
  Loader2,
  ShieldCheck,
  Download
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

const API_BASE = "http://localhost:8000";

function App() {
  const [appFormFile, setAppFormFile] = useState(null);
  const [proofFiles, setProofFiles] = useState([]);
  
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [applicationId, setApplicationId] = useState(null);
  const [statusMessage, setStatusMessage] = useState('');

  const handleAppFormUpload = (e) => {
    if (e.target.files.length > 0) {
      setAppFormFile(e.target.files[0]);
    }
  };

  const handleProofsUpload = (e) => {
    if (e.target.files.length > 0) {
      setProofFiles(Array.from(e.target.files));
    }
  };

  const runValidation = async () => {
    if (!appFormFile) {
      setError('Please upload the Primary Application Form.');
      return;
    }
    if (proofFiles.length === 0) {
      setError('Please upload at least one Supporting Document.');
      return;
    }

    setError('');
    setLoading(true);
    setResult(null);

    const formData = new FormData();
    formData.append('application_form', appFormFile);
    proofFiles.forEach(file => {
      formData.append('supporting_docs', file);
    });

    try {
      const res = await axios.post(`${API_BASE}/applications/submit-lara/`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });
      setApplicationId(res.data.application_id);
      setStatusMessage("Starting processing...");
    } catch (err) {
      console.error(err);
      setError('An error occurred during validation. Please check the backend logs.');
      setLoading(false);
    }
  };

  // Status Polling Effect
  React.useEffect(() => {
    let interval;
    if (loading && applicationId && !result) {
      interval = setInterval(async () => {
        try {
          const res = await axios.get(`${API_BASE}/applications/${applicationId}/status/`);
          setStatusMessage(res.data.status);
          
          if (res.data.result) {
            setResult(res.data.result);
            setLoading(false);
            setApplicationId(null);
          }
          
          if (res.data.status.includes("Error") || res.data.status.includes("Fatal")) {
             setError(res.data.status);
             setLoading(false);
             setApplicationId(null);
          }
        } catch (err) {
          console.error("Polling error", err);
        }
      }, 1500);
    }
    return () => clearInterval(interval);
  }, [loading, applicationId, result]);

  const downloadReport = async () => {
    if (!result || !result.report_url) return;
    try {
        const response = await axios({
            url: `${API_BASE}${result.report_url}`,
            method: 'GET',
            responseType: 'blob', // Important
        });
        // Specify the type as application/pdf to ensure correct browser handling
        const blob = new Blob([response.data], { type: 'application/pdf' });
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.setAttribute('download', `LARA_Report_${result.application_id}.pdf`);
        document.body.appendChild(link);
        link.click();
        link.parentNode.removeChild(link);
        window.URL.revokeObjectURL(url); // Clean up
    } catch (err) {
        console.error("Download failed", err);
        setError("Failed to download report.");
    }
  };

  return (
    <div className="container" style={{ maxWidth: '1200px', margin: '0 auto', padding: '2rem' }}>
      <header className="header" style={{ textAlign: 'center', marginBottom: '3rem' }}>
        <motion.div initial={{ opacity: 0, y: -20 }} animate={{ opacity: 1, y: 0 }}>
          <h1 style={{ fontSize: '3rem', fontWeight: 800, background: 'linear-gradient(to right, #8b5cf6, #ec4899)', WebkitBackgroundClip: 'text', color: 'transparent' }}>
            LARA AI Validator
          </h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '1.2rem' }}>
            High-Precision Taxonomy & Document Validation
          </p>
        </motion.div>
      </header>

      <div className="grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '2rem' }}>
        {/* Left Side: Upload Zone */}
        <motion.div className="glass-card" initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }}>
          <h2 style={{ marginBottom: '1.5rem', fontSize: '1.5rem' }}>Upload Documents</h2>
          
          {error && (
            <div style={{ padding: '1rem', background: 'rgba(239, 68, 68, 0.1)', color: '#ef4444', borderRadius: '8px', marginBottom: '1.5rem' }}>
              <AlertCircle size={18} style={{ display: 'inline', marginRight: '0.5rem', verticalAlign: 'middle' }} />
              {error}
            </div>
          )}

          <div style={{ marginBottom: '2rem' }}>
            <h3 style={{ marginBottom: '0.5rem', fontSize: '1.1rem', color: '#e2e8f0' }}>1. Primary Application Form</h3>
            <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>Upload the main PHV application PDF.</p>
            <label className="btn" style={{ width: '100%', justifyContent: 'center', border: '1px dashed var(--glass-border)', background: appFormFile ? 'rgba(34, 197, 94, 0.1)' : 'transparent' }}>
              <Upload size={20} style={{ color: appFormFile ? '#22c55e' : 'var(--text-muted)' }} />
              {appFormFile ? appFormFile.name : 'Select Application PDF'}
              <input type="file" hidden accept=".pdf" onChange={handleAppFormUpload} />
            </label>
          </div>

          <div style={{ marginBottom: '2rem' }}>
            <h3 style={{ marginBottom: '0.5rem', fontSize: '1.1rem', color: '#e2e8f0' }}>2. Supporting Evidence</h3>
            <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>Upload ID proofs, utility bills, etc. (Can be merged PDFs).</p>
            <label className="btn" style={{ width: '100%', justifyContent: 'center', border: '1px dashed var(--glass-border)', background: proofFiles.length > 0 ? 'rgba(34, 197, 94, 0.1)' : 'transparent' }}>
              <Upload size={20} style={{ color: proofFiles.length > 0 ? '#22c55e' : 'var(--text-muted)' }} />
              {proofFiles.length > 0 ? `${proofFiles.length} file(s) selected` : 'Select Supporting Docs'}
              <input type="file" hidden multiple accept=".pdf,.png,.jpg,.jpeg" onChange={handleProofsUpload} />
            </label>
            {proofFiles.length > 0 && (
                <ul style={{ marginTop: '0.5rem', fontSize: '0.8rem', color: 'var(--text-muted)', paddingLeft: '1.5rem' }}>
                    {proofFiles.map((f, i) => <li key={i}>{f.name}</li>)}
                </ul>
            )}
          </div>

          <button 
            className="btn" 
            style={{ width: '100%', padding: '1rem', marginTop: '1.5rem', background: 'linear-gradient(to right, #6366f1, #a855f7)', fontSize: '1.1rem', fontWeight: 600 }}
            onClick={runValidation}
            disabled={loading}
          >
            {loading ? <Loader2 className="animate-spin" size={24} /> : <ShieldCheck size={24} />}
            {loading ? 'Analyzing with Gemini...' : 'Start AI Validation'}
          </button>
        </motion.div>

        {/* Right Side: Results Zone */}
        <motion.div className="glass-card" initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} style={{ display: 'flex', flexDirection: 'column' }}>
          <h2 style={{ marginBottom: '1.5rem', fontSize: '1.5rem' }}>Validation Results</h2>
          
          {!result && !loading && (
             <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', textAlign: 'center' }}>
                 Upload documents and start validation to see the AI analysis report here.
             </div>
          )}

          {loading && (
             <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: 'var(--primary)' }}>
                 <Loader2 className="animate-spin" size={48} style={{ marginBottom: '1.5rem' }} />
                 <p style={{ fontSize: '1.2rem', fontWeight: 500, textAlign: 'center' }}>{statusMessage || 'Initializing...'}</p>
                 <p style={{ fontSize: '0.9rem', color: 'var(--text-muted)', marginTop: '0.5rem' }}>AI is cross-referencing documents...</p>
             </div>
          )}

          {result && (
            <AnimatePresence>
                <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '1.5rem' }}>
                        <span className={`status-badge status-${result.decision.toUpperCase()}`} style={{ fontSize: '1.2rem', padding: '0.5rem 1rem' }}>
                            Decision: {result.decision.toUpperCase()}
                        </span>
                        <button className="btn" onClick={downloadReport} style={{ background: 'rgba(255,255,255,0.1)' }}>
                            <Download size={18} /> Download PDF
                        </button>
                    </div>

                    <div style={{ 
                        flex: 1, 
                        background: 'rgba(0,0,0,0.3)', 
                        padding: '1.5rem', 
                        borderRadius: '8px', 
                        overflowY: 'auto',
                        maxHeight: '500px',
                        border: '1px solid var(--glass-border)',
                        color: '#f8fafc',
                        lineHeight: '1.6'
                    }}>
                        {/* Render the markdown summary directly */}
                        <ReactMarkdown
                            components={{
                                h2: ({node, ...props}) => <h2 style={{ color: '#a855f7', marginTop: '1.5rem', marginBottom: '0.5rem', fontSize: '1.3rem', borderBottom: '1px solid rgba(168,85,247,0.3)', paddingBottom: '0.25rem' }} {...props} />,
                                h3: ({node, ...props}) => <h3 style={{ color: '#e2e8f0', marginTop: '1rem', marginBottom: '0.5rem', fontSize: '1.1rem' }} {...props} />,
                                ul: ({node, ...props}) => <ul style={{ paddingLeft: '1.5rem', marginBottom: '1rem' }} {...props} />,
                                li: ({node, ...props}) => <li style={{ marginBottom: '0.25rem' }} {...props} />,
                                p: ({node, ...props}) => <p style={{ marginBottom: '1rem' }} {...props} />,
                                strong: ({node, ...props}) => <strong style={{ color: '#fbbf24' }} {...props} />,
                            }}
                        >
                            {result.summary}
                        </ReactMarkdown>
                    </div>
                </motion.div>
            </AnimatePresence>
          )}

        </motion.div>
      </div>
    </div>
  );
}

export default App;
