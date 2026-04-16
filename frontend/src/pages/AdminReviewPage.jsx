import { useEffect, useState } from 'react'

import { fetchFeedbackReviewList, updateFeedbackReview } from '../api/client'

const STATUS_OPTIONS = [
  { value: 'all', label: 'All' },
  { value: 'open', label: 'Open' },
  { value: 'accepted', label: 'Accepted' },
  { value: 'dismissed', label: 'Dismissed' }
]

function FeedbackReviewCard({ item, onSave, saving }) {
  const [reviewStatus, setReviewStatus] = useState(item.review_status || 'open')
  const [reviewNote, setReviewNote] = useState(item.review_note || '')
  const dashboardSummary = String(item?.dashboard?.summary || '').trim()
  const dashboardScope = String(item?.dashboard?.scopeLabel || '').trim()

  useEffect(() => {
    setReviewStatus(item.review_status || 'open')
    setReviewNote(item.review_note || '')
  }, [item.feedback_id, item.review_status, item.review_note])

  return (
    <article className="admin-card">
      <header className="admin-card-header">
        <div>
          <p className="admin-card-meta">
            {item.feedback_type} {item.issue_type ? `• ${item.issue_type}` : ''} {item.created_at ? `• ${item.created_at}` : ''}
          </p>
          <h3>{item.question}</h3>
        </div>
        <span className={`review-status-badge review-status-${item.review_status || 'open'}`}>
          {item.review_status || 'open'}
        </span>
      </header>

      <div className="admin-card-grid">
        <section className="panel">
          <h4>User saw</h4>
          <p className="admin-label">Answer</p>
          <p className="summary-text">{item.answer || 'No answer saved.'}</p>
          {item.comment ? (
            <>
              <p className="admin-label">User comment</p>
              <p className="summary-text">{item.comment}</p>
            </>
          ) : null}
        </section>

        <section className="panel">
          <h4>System context</h4>
          {item.sql ? (
            <>
              <p className="admin-label">SQL</p>
              <pre className="admin-pre">{item.sql}</pre>
            </>
          ) : null}
          {dashboardSummary ? (
            <>
              <p className="admin-label">Dashboard summary</p>
              <p className="summary-text">{dashboardSummary}</p>
            </>
          ) : null}
          {dashboardScope ? (
            <>
              <p className="admin-label">Dashboard scope</p>
              <p className="summary-text">{dashboardScope}</p>
            </>
          ) : null}
        </section>
      </div>

      <div className="admin-review-form">
        <div className="admin-review-row">
          <label className="admin-field">
            <span className="admin-label">Review status</span>
            <select value={reviewStatus} onChange={(event) => setReviewStatus(event.target.value)}>
              <option value="open">Open</option>
              <option value="accepted">Accepted</option>
              <option value="dismissed">Dismissed</option>
            </select>
          </label>
          <div className="admin-review-actions">
            <button
              type="button"
              className="feedback-btn feedback-btn-warning"
              onClick={() => onSave(item.feedback_id, reviewStatus, reviewNote)}
              disabled={saving}
            >
              {saving ? 'Saving...' : 'Save Review'}
            </button>
          </div>
        </div>

        <label className="admin-field">
          <span className="admin-label">Reviewer note</span>
          <textarea
            className="feedback-textarea"
            value={reviewNote}
            onChange={(event) => setReviewNote(event.target.value)}
            placeholder="Capture the fix path, prompt issue, rule issue, or regression note."
          />
        </label>

        {item.reviewed_by || item.reviewed_at ? (
          <p className="admin-review-meta">
            Last reviewed {item.reviewed_at || 'recently'}{item.reviewed_by ? ` by ${item.reviewed_by}` : ''}.
          </p>
        ) : null}
      </div>
    </article>
  )
}

function AdminReviewPage({ active = false, onBackToChat }) {
  const [statusFilter, setStatusFilter] = useState('all')
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [savingId, setSavingId] = useState('')

  const loadItems = async (filterValue = statusFilter) => {
    setLoading(true)
    setError('')
    try {
      const data = await fetchFeedbackReviewList(filterValue, 100)
      setItems(Array.isArray(data?.items) ? data.items : [])
      setTotal(Number(data?.total || 0))
    } catch (requestError) {
      const message = requestError?.response?.data?.detail || requestError.message || 'Review list failed.'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (!active) {
      return
    }
    loadItems(statusFilter)
  }, [active, statusFilter])

  const handleSave = async (feedbackId, reviewStatus, reviewNote) => {
    setSavingId(feedbackId)
    setError('')
    try {
      await updateFeedbackReview(feedbackId, {
        review_status: reviewStatus,
        review_note: reviewNote,
        reviewed_by: 'admin'
      })
      await loadItems(statusFilter)
    } catch (requestError) {
      const message = requestError?.response?.data?.detail || requestError.message || 'Review save failed.'
      setError(message)
    } finally {
      setSavingId('')
    }
  }

  return (
    <main className="admin-layout">
      <section className="admin-shell">
        <header className="admin-header">
          <div>
            <p className="chat-tag">Admin Review</p>
            <h1>Feedback review workspace</h1>
            <p>Review saved chat feedback, classify issues, and turn them into follow-up fixes or regression work.</p>
          </div>
          <div className="admin-header-actions">
            <label className="admin-field admin-filter-field">
              <span className="admin-label">Filter</span>
              <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                {STATUS_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" className="new-chat-btn" onClick={() => loadItems(statusFilter)} disabled={loading}>
              Refresh
            </button>
            <button type="button" className="analytics-action-btn" onClick={onBackToChat}>
              Back To Chat
            </button>
          </div>
        </header>

        <section className="admin-summary-bar">
          <p className="summary-text">
            Showing {items.length} item{items.length === 1 ? '' : 's'} from {total} total feedback record{total === 1 ? '' : 's'}.
          </p>
        </section>

        {error ? <p className="chat-error">{error}</p> : null}

        <div className="admin-list">
          {loading ? (
            <div className="dashboard-empty">
              <h3>Loading feedback</h3>
              <p>The review queue is being refreshed.</p>
            </div>
          ) : null}

          {!loading && items.length === 0 ? (
            <div className="dashboard-empty">
              <h3>No feedback yet</h3>
              <p>Once users submit feedback from chat answers, it will appear here for review.</p>
            </div>
          ) : null}

          {!loading ? items.map((item) => (
            <FeedbackReviewCard
              key={item.feedback_id}
              item={item}
              onSave={handleSave}
              saving={savingId === item.feedback_id}
            />
          )) : null}
        </div>
      </section>
    </main>
  )
}

export default AdminReviewPage
