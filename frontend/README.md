# TransitGPT Malaysia Frontend

React + Vite frontend for session-based chat analytics, inline visual answers, and optional pinned analysis.

## Stack

- React 18
- Vite 5
- Axios
- Recharts

## Features

- Natural chat interface for transport usage questions.
- Session-aware chat (`session_id`) to support follow-up context.
- New Chat reset for fresh conversation state.
- Dataset scope disclaimer in the chat panel.
- Suggested follow-up chips from backend responses.
- Inline analytics rendering per assistant response:
  - text-only replies when no visual is needed
  - compact stat cards for scalar answers
  - trend and comparison charts when the question benefits from visuals
  - optional pin-to-side-panel workflow for keeping one analysis visible
- Internal chat-window scrolling for long conversations.

## Run Locally

```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0 --port 5173
```

Open:
- `http://localhost:5173`

## Build

```bash
npm run build
npm run preview
```

## Environment

Create a public frontend config file when you want to override defaults:

```bash
cp frontend/.env.example frontend/.env
```

Public-only config examples:

```bash
VITE_API_BASE_URL=
VITE_API_TIMEOUT_MS=60000
VITE_API_PROXY_TARGET=http://localhost:9000
VITE_DEV_SERVER_PORT=5173

VITE_PUBLIC_APP_NAME=TransitGPT Malaysia
VITE_PUBLIC_ASSISTANT_NAME=TransitGPT Assistant
VITE_PUBLIC_CHAT_INTRO=Hello. Ask me about Malaysia transport usage and I will analyze the passenger trips.
```

Rules:
- only `VITE_*` values are visible to the browser
- never place Oracle, wallet, or backend secrets in frontend env files
- if `VITE_API_BASE_URL` is blank, the app uses relative paths and the Vite proxy
- mode-specific files such as `frontend/.env.development` and `frontend/.env.production` are supported by Vite

## API Integration

Frontend sends:
- `POST /chat`
- body:

```json
{
  "question": "Which mode had the highest passenger trips this year?",
  "session_id": "browser-session-id"
}
```

Expected response (recommended shape):

```json
{
  "session_id": "browser-session-id",
  "answer": "Text response",
  "suggestions": ["Show it weekly", "What about daily?"],
  "dashboard": {
    "totalRidership": 1523400,
    "topMode": "MRT",
    "trendData": [{ "date": "2026-04-01", "ridership": 45000 }],
    "modeData": [{ "mode": "MRT", "ridership": 620000 }],
    "summary": "AI summary text",
    "insightItems": ["MRT leads the comparison in this scope."],
    "scopeLabel": "2026 year-to-date (through 31 Mar 2026)",
    "renderMeta": {
      "mode": "comparison",
      "showKpis": true,
      "showCharts": true,
      "showInsights": true
    }
  }
}
```

Fallback keys also accepted by parser in `ChatPage.jsx`:
- `trend_data`, `mode_data`, `total_ridership`, `top_mode`, `summary`, `insight_items`, `scope_label`

## Source Map

- `src/pages/ChatPage.jsx` - page state, session id, message lifecycle, dashboard mapping
- `src/config.js` - centralized public frontend config
- `src/components/ChatPanel.jsx` - chat input/history + New Chat control
- `src/components/Dashboard.jsx` - pinned analysis workspace
- `src/components/AnalyticsPanel.jsx` - shared inline/pinned analytics renderer
- `src/components/KPICards.jsx` - KPI cards
- `src/components/Charts.jsx` - trend/mode charts
- `src/components/Insights.jsx` - summary, scope label, and insight cards
- `src/api/client.js` - Axios client for `/chat`
- `src/styles.css` - stakeholder-oriented UI theme + responsive layout

## UX Notes

- Desktop: chat-first layout with optional pinned side panel
- Mobile/tablet: stacked layout
- Chat panel auto-scrolls to latest message
- Visuals appear inside the relevant assistant turn instead of forcing a chart for every question
- `New Chat` resets both messages and pinned analysis state
- Best results come from keeping one `session_id` for a full conversational thread
