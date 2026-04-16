import AnalyticsPanel from './AnalyticsPanel'

function Dashboard({ pinnedItems, onRemove, onClear }) {
  const items = Array.isArray(pinnedItems) ? pinnedItems : []

  return (
    <section className="dashboard" aria-label="Pinned analytics workspace">
      <div className="dashboard-workspace-header">
        <div>
          <p className="dashboard-tag">Pinned Workspace</p>
          <h2>Pinned charts</h2>
          <p>Keep multiple visual answers visible while you continue the conversation.</p>
        </div>
        <button
          type="button"
          className="analytics-action-btn analytics-action-btn-secondary"
          onClick={onClear}
        >
          Clear All
        </button>
      </div>

      <div className="dashboard-stack">
        {items.map((item) => (
          <AnalyticsPanel
            key={item.messageId}
            analytics={item.analytics}
            variant="pinned"
            onClear={() => onRemove(item.messageId)}
            isPinned={true}
            sourceQuestion={item.question}
          />
        ))}
      </div>
    </section>
  )
}

export default Dashboard
