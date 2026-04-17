import KPICards from './KPICards'
import Charts from './Charts'
import Insights from './Insights'

function normalizeRenderMeta(renderMeta, analytics) {
  const trendData = Array.isArray(analytics?.trendData) ? analytics.trendData : []
  const modeData = Array.isArray(analytics?.modeData) ? analytics.modeData : []
  const summary = String(analytics?.summary || '').trim()
  const insightItems = Array.isArray(analytics?.insightItems) ? analytics.insightItems.filter(Boolean) : []
  const scopeLabel = String(analytics?.scopeLabel || '').trim()
  const hasTrend = trendData.length > 0
  const hasMode = modeData.length > 0
  const looksLikeStat = !hasTrend && !hasMode && /^.+:\s[\d,]+$/.test(summary)

  if (renderMeta && typeof renderMeta === 'object' && Object.keys(renderMeta).length > 0) {
    return {
      mode: String(renderMeta.mode || 'none'),
      showKpis: Boolean(renderMeta.showKpis),
      showCharts: Boolean(renderMeta.showCharts),
      showInsights: Boolean(renderMeta.showInsights),
      primaryStat: renderMeta.primaryStat || null
    }
  }

  if (looksLikeStat) {
    const [label, rawValue] = summary.split(':', 2)
    return {
      mode: 'stat',
      showKpis: false,
      showCharts: false,
      showInsights: false,
      primaryStat: {
        label: label.trim(),
        value: String(rawValue || '').trim(),
        subtext: scopeLabel ? `Within ${scopeLabel}` : 'For the current query scope'
      }
    }
  }

  if (hasTrend && hasMode) {
    return { mode: 'trend_comparison', showKpis: true, showCharts: true, showInsights: true, primaryStat: null }
  }
  if (hasTrend) {
    return { mode: 'trend', showKpis: true, showCharts: true, showInsights: true, primaryStat: null }
  }
  if (modeData.length > 1) {
    return { mode: 'comparison', showKpis: true, showCharts: true, showInsights: true, primaryStat: null }
  }
  if (modeData.length === 1) {
    return { mode: 'kpi', showKpis: true, showCharts: false, showInsights: true, primaryStat: null }
  }
  if (summary || insightItems.length > 0 || scopeLabel) {
    return { mode: 'summary', showKpis: false, showCharts: false, showInsights: true, primaryStat: null }
  }
  return { mode: 'none', showKpis: false, showCharts: false, showInsights: false, primaryStat: null }
}

export function hasDisplayableAnalytics(analytics) {
  if (!analytics || typeof analytics !== 'object') return false

  const renderMeta = normalizeRenderMeta(analytics.renderMeta, analytics)
  const totalTrips = Number(analytics.totalRidership || 0)
  const topMode = String(analytics.topMode || '').trim()
  const hasTrend = Array.isArray(analytics.trendData) && analytics.trendData.length > 0
  const hasMode = Array.isArray(analytics.modeData) && analytics.modeData.length > 0
  const summary = String(analytics.summary || '').trim()
  const hasInsights = Boolean(summary || String(analytics.scopeLabel || '').trim())
    || (Array.isArray(analytics.insightItems) && analytics.insightItems.filter(Boolean).length > 0)

  return Boolean(
    renderMeta.primaryStat
      || (renderMeta.showKpis && (totalTrips > 0 || (topMode && topMode !== 'N/A')))
      || (renderMeta.showCharts && (hasTrend || hasMode))
      || (renderMeta.showInsights && hasInsights)
  )
}

function PrimaryStat({ stat }) {
  if (!stat?.label || !stat?.value) {
    return null
  }

  return (
    <article className="panel primary-stat-card" aria-label={stat.label}>
      <p className="kpi-label">{stat.label}</p>
      <p className="primary-stat-value">{stat.value}</p>
      {stat.subtext ? <p className="kpi-subtext">{stat.subtext}</p> : null}
    </article>
  )
}

function AnalyticsPanel({
  analytics,
  variant = 'inline',
  onPin,
  onClear,
  clearLabel = 'Close',
  isPinned = false,
  pinDisabled = false,
  pinDisabledReason = '',
  sourceQuestion = ''
}) {
  if (!hasDisplayableAnalytics(analytics)) {
    return null
  }

  const renderMeta = normalizeRenderMeta(analytics?.renderMeta, analytics)
  const totalTrips = Number(analytics?.totalRidership || 0)
  const topMode = String(analytics?.topMode || '').trim()
  const scopeLabel = String(analytics?.scopeLabel || '').trim()
  const trendData = Array.isArray(analytics?.trendData) ? analytics.trendData : []
  const modeData = Array.isArray(analytics?.modeData) ? analytics.modeData : []
  const insightItems = Array.isArray(analytics?.insightItems) ? analytics.insightItems : []
  const summary = String(analytics?.summary || '').trim()
  const showKpis =
    renderMeta.showKpis && (totalTrips > 0 || (topMode && topMode !== 'N/A'))
  const showCharts = renderMeta.showCharts && (trendData.length > 0 || modeData.length > 0)
  const showInsights =
    renderMeta.showInsights &&
    (scopeLabel.length > 0 || summary.length > 0 || insightItems.filter(Boolean).length > 0)
  const panelClass = `analytics-panel analytics-panel-${variant}`

  return (
    <section className={panelClass} aria-label={variant === 'pinned' ? 'Pinned analysis' : 'Inline analysis'}>
      <header className="analytics-panel-header">
        <div>
          <p className="analytics-panel-tag">
            {variant === 'pinned' ? 'Pinned Analysis' : 'Visual Answer'}
          </p>
          {variant === 'pinned' ? (
            <h3 className="analytics-panel-title">{sourceQuestion || 'Pinned analysis'}</h3>
          ) : null}
        </div>
        <div className="analytics-panel-actions">
          {typeof onPin === 'function' ? (
            <button
              type="button"
              className="analytics-action-btn"
              onClick={onPin}
              disabled={isPinned || pinDisabled}
              title={!isPinned && pinDisabled ? pinDisabledReason : ''}
            >
              {isPinned ? 'Pinned' : 'Pin'}
            </button>
          ) : null}
          {typeof onClear === 'function' ? (
            <button
              type="button"
              className="analytics-action-btn analytics-action-btn-secondary"
              onClick={onClear}
            >
              {clearLabel}
            </button>
          ) : null}
        </div>
      </header>

      {renderMeta.primaryStat ? <PrimaryStat stat={renderMeta.primaryStat} /> : null}

      {showKpis ? (
        <KPICards totalRidership={totalTrips} topMode={topMode} />
      ) : null}

      {showCharts ? (
        <Charts
          trendData={trendData}
          modeData={modeData}
          chartMeta={analytics?.chartMeta || {}}
        />
      ) : null}

      {showInsights ? (
        <Insights
          scopeLabel={scopeLabel}
          summary={summary}
          items={insightItems}
        />
      ) : null}
    </section>
  )
}

export default AnalyticsPanel
