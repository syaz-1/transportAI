function KPICards({ totalRidership, topMode }) {
  const hasTotal = Number(totalRidership || 0) > 0
  const hasTopMode = Boolean(topMode && topMode !== 'N/A')

  if (!hasTotal && !hasTopMode) {
    return null
  }

  return (
    <section className="kpi-grid" aria-label="Passenger trips KPI cards">
      {hasTotal ? (
        <article className="kpi-card">
          <p className="kpi-label">Total Passenger Trips</p>
          <p className="kpi-value">{Number(totalRidership || 0).toLocaleString()}</p>
          <p className="kpi-subtext">Across the current query scope</p>
        </article>
      ) : null}
      {hasTopMode ? (
        <article className="kpi-card">
          <p className="kpi-label">Top Category</p>
          <p className="kpi-value">{topMode || 'N/A'}</p>
          <p className="kpi-subtext">Highest usage contributor</p>
        </article>
      ) : null}
    </section>
  )
}

export default KPICards
