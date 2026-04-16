import { useEffect, useRef, useState } from 'react'

import publicConfig from '../config'
import AnalyticsPanel, { hasDisplayableAnalytics } from './AnalyticsPanel'

const ISSUE_OPTIONS = [
  { value: 'wrong_answer', label: 'Wrong answer' },
  { value: 'wrong_chart', label: 'Wrong chart' },
  { value: 'wrong_scope', label: 'Wrong scope' },
  { value: 'missing_context', label: 'Missing context' },
  { value: 'other', label: 'Other' }
]

function FeedbackComposer({ message, onSubmitFeedback, loading }) {
  const [expanded, setExpanded] = useState(false)
  const [issueType, setIssueType] = useState('wrong_answer')
  const [comment, setComment] = useState('')
  const feedbackState = message?.feedback || { status: 'idle', feedbackType: '', error: '' }

  const submitPositive = async () => {
    await onSubmitFeedback(message.id, {
      question: message.sourceQuestion || '',
      answer: message.text || '',
      sql: message.sql || '',
      dashboard: message.analytics || null,
      feedback_type: 'positive',
      issue_type: null,
      comment: ''
    })
    setExpanded(false)
  }

  const submitNegative = async () => {
    await onSubmitFeedback(message.id, {
      question: message.sourceQuestion || '',
      answer: message.text || '',
      sql: message.sql || '',
      dashboard: message.analytics || null,
      feedback_type: 'negative',
      issue_type: issueType,
      comment
    })
    setExpanded(false)
  }

  if (!message?.sourceQuestion) {
    return null
  }

  return (
    <div className="feedback-card" aria-label="Answer feedback">
      <div className="feedback-row">
        <p className="feedback-label">Was this answer useful?</p>
        <div className="feedback-actions">
          <button
            type="button"
            className="feedback-btn"
            onClick={submitPositive}
            disabled={loading || feedbackState.status === 'submitting' || feedbackState.status === 'saved'}
          >
            Helpful
          </button>
          <button
            type="button"
            className="feedback-btn feedback-btn-warning"
            onClick={() => setExpanded((prev) => !prev)}
            disabled={loading || feedbackState.status === 'submitting' || feedbackState.status === 'saved'}
          >
            Needs Fix
          </button>
        </div>
      </div>

      {expanded ? (
        <div className="feedback-form">
          <div className="feedback-chip-row">
            {ISSUE_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                className={`feedback-chip ${issueType === option.value ? 'feedback-chip-active' : ''}`}
                onClick={() => setIssueType(option.value)}
                disabled={loading || feedbackState.status === 'submitting'}
              >
                {option.label}
              </button>
            ))}
          </div>
          <textarea
            className="feedback-textarea"
            placeholder="Optional: tell us what was wrong or what you expected."
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            disabled={loading || feedbackState.status === 'submitting'}
          />
          <div className="feedback-actions">
            <button
              type="button"
              className="feedback-btn feedback-btn-warning"
              onClick={submitNegative}
              disabled={loading || feedbackState.status === 'submitting'}
            >
              Save Feedback
            </button>
            <button
              type="button"
              className="feedback-btn"
              onClick={() => setExpanded(false)}
              disabled={loading || feedbackState.status === 'submitting'}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : null}

      {feedbackState.status === 'saved' ? (
        <p className="feedback-status">Feedback saved. We can use it to improve future answers.</p>
      ) : null}
      {feedbackState.status === 'error' && feedbackState.error ? (
        <p className="feedback-error">{feedbackState.error}</p>
      ) : null}
    </div>
  )
}

function ChatPanel({
  messages,
  onSend,
  onNewChat,
  onOpenAdminReview,
  onPinAnalytics,
  pinnedMessageIds,
  pinLimitReached,
  maxPinnedAnalyses,
  onSubmitFeedback,
  loading,
  error
}) {
  const [input, setInput] = useState('')
  const messagesRef = useRef(null)

  useEffect(() => {
    const container = messagesRef.current
    if (!container) return
    container.scrollTop = container.scrollHeight
  }, [messages, loading])

  const handleSubmit = (event) => {
    event.preventDefault()
    const value = input.trim()
    if (!value || loading) return
    onSend(value)
    setInput('')
  }

  return (
    <section className="chat-panel" aria-label="Chat panel">
      <header className="chat-header">
        <div className="chat-header-top">
          <div>
            <p className="chat-tag">Stakeholder Briefing</p>
            <h2>{publicConfig.app.assistantName}</h2>
          </div>
          <div>
            <button
              type="button"
              className="new-chat-btn"
              onClick={onNewChat}
              disabled={loading}
            >
              New Chat
            </button>
            {typeof onOpenAdminReview === 'function' ? (
              <button
                type="button"
                className="analytics-action-btn"
                onClick={onOpenAdminReview}
                disabled={loading}
              >
                Review Feedback
              </button>
            ) : null}
          </div>
        </div>
        <p>{publicConfig.chat.description}</p>
        <div className="dataset-note" aria-label="Dataset scope disclaimer">
          <p className="dataset-note-title">{publicConfig.dataset.noteTitle}</p>
          <p>
            {publicConfig.dataset.mainCoverage}
          </p>
          <p>
            {publicConfig.dataset.stationCoverage}
          </p>
          <p>
            Source: <strong>{publicConfig.dataset.source}</strong>
          </p>
          <p>
            Best for: {publicConfig.dataset.bestFor}
          </p>
          <p>
            Not available yet: <strong>{publicConfig.dataset.unavailable}</strong>
          </p>
        </div>
      </header>

      <div className="chat-messages" ref={messagesRef}>
        {messages.map((message) => (
          <div key={message.id} className="chat-message-group">
            <div
              className={`chat-bubble ${message.role === 'user' ? 'user' : 'assistant'}`}
            >
              {message.text}
            </div>
            {message.role === 'assistant' && hasDisplayableAnalytics(message.analytics) ? (
              <AnalyticsPanel
                analytics={message.analytics}
                variant="inline"
                onPin={
                  typeof onPinAnalytics === 'function'
                    ? () => onPinAnalytics(message)
                    : undefined
                }
                isPinned={Array.isArray(pinnedMessageIds) && pinnedMessageIds.includes(message.id)}
                pinDisabled={Boolean(pinLimitReached) && !(Array.isArray(pinnedMessageIds) && pinnedMessageIds.includes(message.id))}
                pinDisabledReason={`You can pin up to ${maxPinnedAnalyses} charts at once.`}
                sourceQuestion={message.sourceQuestion}
              />
            ) : null}
            {message.role === 'assistant' && Array.isArray(message.suggestions) && message.suggestions.length > 0 ? (
              <div className="suggestion-row" aria-label="Suggested follow-up questions">
                {message.suggestions.map((suggestion) => (
                  <button
                    key={`${message.id}-${suggestion}`}
                    type="button"
                    className="suggestion-chip"
                    onClick={() => onSend(suggestion)}
                    disabled={loading}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            ) : null}
            {message.role === 'assistant' && typeof onSubmitFeedback === 'function' ? (
              <FeedbackComposer
                message={message}
                onSubmitFeedback={onSubmitFeedback}
                loading={loading}
              />
            ) : null}
          </div>
        ))}

        {loading && <div className="chat-bubble assistant">{publicConfig.chat.loadingText}</div>}
      </div>

      {error ? <p className="chat-error">{error}</p> : null}

      <form className="chat-form" onSubmit={handleSubmit}>
        <input
          type="text"
          placeholder={publicConfig.chat.inputPlaceholder}
          value={input}
          onChange={(event) => setInput(event.target.value)}
        />
        <button type="submit" disabled={loading || !input.trim()}>
          Send
        </button>
      </form>
    </section>
  )
}

export default ChatPanel
