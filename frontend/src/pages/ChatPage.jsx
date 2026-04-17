import { useEffect, useState } from 'react'

import { fetchDatasetCoverage, sendChatFeedback, sendChatMessage } from '../api/client'
import publicConfig from '../config'
import ChatPanel from '../components/ChatPanel'
import Dashboard from '../components/Dashboard'
import { hasDisplayableAnalytics } from '../components/AnalyticsPanel'

const MAX_PINNED_ANALYSES = 4

function createMessage(
  role,
  text,
  suggestions = [],
  analytics = null,
  sourceQuestion = '',
  sql = '',
  intentFamily = ''
) {
  return {
    id: `${role}-${Date.now()}-${Math.random().toString(16).slice(2)}`,
    role,
    text,
    suggestions: Array.isArray(suggestions) ? suggestions.filter(Boolean) : [],
    analytics,
    sourceQuestion,
    sql,
    intentFamily,
    feedback: {
      status: 'idle',
      feedbackType: '',
      feedbackId: '',
      error: ''
    }
  }
}

function sortTrendData(rows) {
  return [...rows].sort((a, b) => {
    const left = new Date(a.date).getTime()
    const right = new Date(b.date).getTime()
    return left - right
  })
}

function parseDashboardPayload(payload) {
  const trendData = payload?.dashboard?.trendData || payload?.trend_data || []
  const modeData = payload?.dashboard?.modeData || payload?.mode_data || []
  const chartMeta = payload?.dashboard?.chartMeta || payload?.chart_meta || {}
  const renderMeta = payload?.dashboard?.renderMeta || payload?.dashboard?.render_meta || {}
  const scopeLabel =
    payload?.dashboard?.scopeLabel || payload?.insights?.scopeLabel || payload?.scope_label || ''
  const summary =
    payload?.dashboard?.summary ||
    payload?.insights?.summary ||
    payload?.summary ||
    'Summary will appear after a successful chat response.'
  const insightItems =
    payload?.dashboard?.insightItems || payload?.insights?.items || payload?.insight_items || []

  return {
    totalRidership: payload?.dashboard?.totalRidership || payload?.total_ridership || 0,
    topMode: payload?.dashboard?.topMode || payload?.top_mode || 'N/A',
    trendData: sortTrendData(Array.isArray(trendData) ? trendData : []),
    modeData: Array.isArray(modeData) ? modeData : [],
    chartMeta,
    summary,
    insightItems,
    scopeLabel,
    renderMeta
  }
}

function createSessionId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `session-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function ChatPage({ onOpenAdminReview }) {
  const [sessionId, setSessionId] = useState(createSessionId)
  const [messages, setMessages] = useState([])
  const [datasetCoverage, setDatasetCoverage] = useState(null)
  const [pinnedAnalyses, setPinnedAnalyses] = useState([])
  const [isPinnedTrayOpen, setIsPinnedTrayOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true

    async function loadDatasetCoverage() {
      try {
        const data = await fetchDatasetCoverage()
        if (active) {
          setDatasetCoverage(data)
        }
      } catch (requestError) {
        if (active) {
          setDatasetCoverage(null)
        }
      }
    }

    loadDatasetCoverage()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (pinnedAnalyses.length === 0) {
      setIsPinnedTrayOpen(false)
    }
  }, [pinnedAnalyses.length])

  const handleSend = async (question) => {
    const userMessage = createMessage('user', question)
    setMessages((prev) => [...prev, userMessage])
    setLoading(true)
    setError('')

    try {
      const data = await sendChatMessage(question, sessionId)
      if (data?.session_id && data.session_id !== sessionId) {
        setSessionId(data.session_id)
      }
      const answer =
        data?.answer ||
        data?.message ||
        'I processed your request. The latest analysis is ready.'
      const suggestions = Array.isArray(data?.suggestions) ? data.suggestions : []
      const analytics = parseDashboardPayload(data)
      const assistantMessage = createMessage(
        'assistant',
        answer,
        suggestions,
        hasDisplayableAnalytics(analytics) ? analytics : null,
        question,
        data?.sql || '',
        String(data?.intentFamily || '').trim().toLowerCase()
      )

      setMessages((prev) => [...prev, assistantMessage])
    } catch (requestError) {
      const message = requestError?.response?.data?.message || requestError.message || 'Request failed.'
      setError(message)
      setMessages((prev) => [
        ...prev,
        createMessage('assistant', publicConfig.chat.defaultErrorText)
      ])
    } finally {
      setLoading(false)
    }
  }

  const handlePinAnalytics = (message) => {
    if (!hasDisplayableAnalytics(message?.analytics)) {
      return
    }

    if (pinnedAnalyses.some((item) => item.messageId === message.id)) {
      setIsPinnedTrayOpen(true)
      return
    }

    setIsPinnedTrayOpen(true)
    setPinnedAnalyses((prev) => {
      const next = [
        ...prev,
        {
          messageId: message.id,
          question: message.sourceQuestion || '',
          analytics: message.analytics
        }
      ]
      return next.slice(-MAX_PINNED_ANALYSES)
    })
  }

  const handleUnpinAnalytics = (messageId) => {
    setPinnedAnalyses((prev) => prev.filter((item) => item.messageId !== messageId))
  }

  const handleClearPinned = () => {
    setPinnedAnalyses([])
    setIsPinnedTrayOpen(false)
  }

  const handleSubmitFeedback = async (messageId, payload) => {
    setMessages((prev) => prev.map((message) => (
      message.id === messageId
        ? {
            ...message,
            feedback: {
              ...(message.feedback || {}),
              status: 'submitting',
              error: ''
            }
          }
        : message
    )))

    try {
      const data = await sendChatFeedback({
        session_id: sessionId,
        message_id: messageId,
        ...payload
      })
      setMessages((prev) => prev.map((message) => (
        message.id === messageId
          ? {
              ...message,
              feedback: {
                status: 'saved',
                feedbackType: payload.feedback_type,
                feedbackId: data?.feedback_id || '',
                error: ''
              }
            }
          : message
      )))
    } catch (requestError) {
      const message = requestError?.response?.data?.detail || requestError.message || 'Feedback failed.'
      setMessages((prev) => prev.map((item) => (
        item.id === messageId
          ? {
              ...item,
              feedback: {
                ...(item.feedback || {}),
                status: 'error',
                error: message
              }
            }
          : item
      )))
    }
  }

  const handleNewChat = () => {
    setSessionId(createSessionId())
    setMessages([])
    setPinnedAnalyses([])
    setIsPinnedTrayOpen(false)
    setError('')
    setLoading(false)
  }

  const pinnedMessageIds = pinnedAnalyses.map((item) => item.messageId)
  const layoutClassName = pinnedAnalyses.length > 0
    ? `layout ${isPinnedTrayOpen ? 'layout-with-panel' : 'layout-with-collapsed-panel'}`
    : 'layout layout-chat-only'

  return (
    <main className={layoutClassName}>
      <div className="left-pane">
        <ChatPanel
          messages={messages}
          datasetCoverage={datasetCoverage}
          onSend={handleSend}
          onNewChat={handleNewChat}
          onOpenAdminReview={onOpenAdminReview}
          onPinAnalytics={handlePinAnalytics}
          pinnedMessageIds={pinnedMessageIds}
          pinLimitReached={pinnedAnalyses.length >= MAX_PINNED_ANALYSES}
          maxPinnedAnalyses={MAX_PINNED_ANALYSES}
          onSubmitFeedback={handleSubmitFeedback}
          loading={loading}
          error={error}
        />
      </div>

      {pinnedAnalyses.length > 0 ? (
        <div className={`right-pane ${isPinnedTrayOpen ? 'right-pane-open' : 'right-pane-collapsed'}`}>
          <Dashboard
            pinnedItems={pinnedAnalyses}
            onRemove={handleUnpinAnalytics}
            onClear={handleClearPinned}
            isOpen={isPinnedTrayOpen}
            onToggleOpen={() => setIsPinnedTrayOpen((prev) => !prev)}
          />
        </div>
      ) : null}
    </main>
  )
}

export default ChatPage
