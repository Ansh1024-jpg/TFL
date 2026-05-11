import { Component } from 'react'
import { AlertCircle } from 'lucide-react'

/**
 * Error boundary for catching unhandled render errors.
 * Must be a class component — React does not support functional error boundaries.
 */
class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  componentDidCatch(error, info) {
    console.error('Unhandled render error:', error, info)
  }

  render() {
    if (this.state.hasError) {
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
          <AlertCircle size={40} color="var(--error)" />
          <p style={{ fontSize: '1rem', fontWeight: 600 }}>Something went wrong.</p>
          <p style={{ fontSize: '0.85rem' }}>Refresh the page or contact support if the issue persists.</p>
          <button
            className="btn-primary"
            onClick={() => this.setState({ hasError: false })}
          >
            Try again
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

export default ErrorBoundary
