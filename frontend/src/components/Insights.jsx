function Insights({ scopeLabel, summary, items }) {
  const scope = String(scopeLabel || '').trim()
  const text = String(summary || '').trim()
  const hasSummary =
    text.length > 0 &&
    !/^No insights yet\.?$/i.test(text) &&
    !/^No summary available yet\.?$/i.test(text) &&
    !/^No (transport usage|ridership) data available\.?$/i.test(text)
  const insightItems = Array.isArray(items) ? items.filter(Boolean) : []
  const hasItems = insightItems.length > 0

  if (!scope && !hasSummary && !hasItems) {
    return null
  }

  return (
    <section className="panel insights-panel" aria-label="AI insights">
      <h3>Insights</h3>
      {scope ? <p className="scope-label">Scope: {scope}</p> : null}
      {hasSummary ? <p className="summary-text">{text}</p> : null}
      {hasItems ? (
        <ul className="insight-list">
          {insightItems.map((item, idx) => (
            <li key={`${item}-${idx}`}>{item}</li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}

export default Insights
