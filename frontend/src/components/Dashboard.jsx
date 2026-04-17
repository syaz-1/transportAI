import AnalyticsPanel from './AnalyticsPanel'

function Dashboard({ pinnedItems, onRemove, onClear, isOpen = true, onToggleOpen }) {
  const items = Array.isArray(pinnedItems) ? pinnedItems : []
  const itemCount = items.length

  return (
    <section
      className={`dashboard ${isOpen ? 'dashboard-open' : 'dashboard-collapsed'}`}
      aria-label="Pinned analytics workspace"
    >
      <div className="dashboard-workspace-header">
        <div className="dashboard-workspace-copy">
          <p className="dashboard-tag">{isOpen ? 'Pinned Workspace' : 'Pinned'}</p>
          <h2>{isOpen ? 'Pinned charts' : itemCount}</h2>
          <p>
            {isOpen
              ? `${itemCount} pinned ${itemCount === 1 ? 'answer' : 'answers'} ready for side-by-side review.`
              : `${itemCount === 1 ? 'Chart' : 'Charts'} saved.`}
          </p>
        </div>
        <div className="dashboard-workspace-actions">
          <span className="dashboard-count-badge">{itemCount}</span>
          {isOpen ? (
            <button
              type="button"
              className="analytics-action-btn analytics-action-btn-secondary"
              onClick={onClear}
            >
              Clear All
            </button>
          ) : null}
          <button
            type="button"
            className="analytics-action-btn"
            onClick={onToggleOpen}
          >
            {isOpen ? 'Collapse' : 'Open'}
          </button>
        </div>
      </div>

      {isOpen ? (
        <div className="dashboard-stack">
          {items.map((item) => (
            <AnalyticsPanel
              key={item.messageId}
              analytics={item.analytics}
              variant="pinned"
              onClear={() => onRemove(item.messageId)}
              clearLabel="Unpin"
              isPinned={true}
              sourceQuestion={item.question}
            />
          ))}
        </div>
      ) : (
        <div className="dashboard-collapsed-hint">
          <p>Open the workspace when you want to compare pinned results.</p>
        </div>
      )}
    </section>
  )
}

export default Dashboard
