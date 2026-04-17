function numberFromEnv(value, fallback) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

const publicConfig = {
  app: {
    env: import.meta.env.MODE,
    name: import.meta.env.VITE_PUBLIC_APP_NAME || 'TransitGPT Malaysia',
    assistantName:
      import.meta.env.VITE_PUBLIC_ASSISTANT_NAME || 'TransitGPT Assistant'
  },
  api: {
    baseUrl: import.meta.env.VITE_API_BASE_URL || '',
    timeoutMs: numberFromEnv(import.meta.env.VITE_API_TIMEOUT_MS, 60000)
  },
  chat: {
    introText:
      import.meta.env.VITE_PUBLIC_CHAT_INTRO ||
      'Hello. Ask me about Malaysia transport usage and I will analyze the passenger trips.',
    description:
      import.meta.env.VITE_PUBLIC_CHAT_DESCRIPTION ||
      'Ask about Malaysia public transport usage trends, comparisons, and time periods.',
    inputPlaceholder:
      import.meta.env.VITE_PUBLIC_CHAT_PLACEHOLDER ||
      'Example: Which station is the busiest this year?',
    loadingText: import.meta.env.VITE_PUBLIC_CHAT_LOADING || 'Thinking...',
    defaultErrorText:
      import.meta.env.VITE_PUBLIC_CHAT_ERROR ||
      'I could not reach the backend /chat endpoint. Please try again.'
  },
  dashboard: {
    title: import.meta.env.VITE_PUBLIC_DASHBOARD_TITLE || 'AI Dashboard',
    subtitle:
      import.meta.env.VITE_PUBLIC_DASHBOARD_SUBTITLE ||
      'Live analytics from your latest question.',
    emptyTitle:
      import.meta.env.VITE_PUBLIC_EMPTY_DASHBOARD_TITLE ||
      'No data for this question yet',
    emptyDescription:
      import.meta.env.VITE_PUBLIC_EMPTY_DASHBOARD_DESCRIPTION ||
      'Try adding a date range or asking for a mode comparison, station result, or trend.',
    emptySummary: import.meta.env.VITE_PUBLIC_EMPTY_SUMMARY || 'No insights yet.'
  },
  dataset: {
    noteTitle:
      import.meta.env.VITE_PUBLIC_DATASET_NOTE_TITLE || 'Data scope for this app',
    mainCoverage:
      import.meta.env.VITE_PUBLIC_DATASET_MAIN_COVERAGE ||
      'Main trip data covers 2020 to Mar 2026 and shows total passenger trips by transport mode or line for each date.',
    stationCoverage:
      import.meta.env.VITE_PUBLIC_DATASET_STATION_COVERAGE ||
      'Station-level train data currently covers Jan 2025 to 15 Apr 2026 and is used for busiest station, station trend, and station comparison questions.',
    source:
      import.meta.env.VITE_PUBLIC_DATASET_SOURCE ||
      'Data.gov.my public transport datasets, including total daily trips and Rapid Rail station-to-station daily trips.',
    bestFor:
      import.meta.env.VITE_PUBLIC_DATASET_BEST_FOR ||
      'trends, busiest mode, lowest mode, busiest station, and comparisons by day, week, month, or year.',
    unavailable:
      import.meta.env.VITE_PUBLIC_DATASET_UNAVAILABLE ||
      'station-pair or route-level analysis, or hourly peak analysis such as 8am busiest route.'
  }
}

export default publicConfig
