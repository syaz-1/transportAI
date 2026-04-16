import {
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  BarChart,
  Bar,
  Legend
} from 'recharts'

const MULTI_LINE_COLORS = ['#1262ff', '#00a48a', '#ff7a18', '#7d56f4', '#d92d20', '#0f766e']

function Charts({ trendData, modeData, chartMeta = {} }) {
  const hasTrend = Array.isArray(trendData) && trendData.length > 0
  const hasMode = Array.isArray(modeData) && modeData.length > 0
  const trendKeys = hasTrend
    ? Object.keys(trendData[0] || {}).filter((key) => key !== 'date')
    : []
  const isMultiSeriesTrend =
    trendKeys.length > 1 || (trendKeys.length === 1 && trendKeys[0] !== 'ridership')
  const trendTitle = String(chartMeta?.trendTitle || 'Passenger Trips Trend')
  const comparisonTitle = String(chartMeta?.comparisonTitle || 'Comparison')
  const trendValueName = String(chartMeta?.trendValueName || 'Passenger Trips')
  const comparisonValueName = String(chartMeta?.comparisonValueName || 'Passenger Trips')

  if (!hasTrend && !hasMode) {
    return null
  }

  return (
    <section className="charts-grid" aria-label="Passenger trip charts">
      {hasTrend ? (
        <article className="panel chart-panel">
          <h3>{trendTitle}</h3>
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={trendData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#d8e1f0" />
                <XAxis dataKey="date" tick={{ fill: '#5f6d85', fontSize: 12 }} />
                <YAxis tick={{ fill: '#5f6d85', fontSize: 12 }} />
                <Tooltip />
                <Legend />
                {isMultiSeriesTrend ? (
                  trendKeys.map((key, idx) => (
                    <Line
                      key={key}
                      type="monotone"
                      dataKey={key}
                      stroke={MULTI_LINE_COLORS[idx % MULTI_LINE_COLORS.length]}
                      strokeWidth={3}
                      dot={false}
                      name={key}
                    />
                  ))
                ) : (
                  <Line
                    type="monotone"
                    dataKey="ridership"
                    stroke="#1262ff"
                    strokeWidth={3}
                    dot={false}
                    name={trendValueName}
                  />
                )}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </article>
      ) : null}

      {hasMode ? (
        <article className="panel chart-panel">
          <h3>{comparisonTitle}</h3>
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={modeData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#d8e1f0" />
                <XAxis dataKey="mode" tick={{ fill: '#5f6d85', fontSize: 12 }} />
                <YAxis tick={{ fill: '#5f6d85', fontSize: 12 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="ridership" fill="#00a48a" name={comparisonValueName} radius={[8, 8, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </article>
      ) : null}
    </section>
  )
}

export default Charts
