import axios from 'axios'
import publicConfig from '../config'

const api = axios.create({
  baseURL: publicConfig.api.baseUrl,
  timeout: publicConfig.api.timeoutMs
})

export async function sendChatMessage(question, sessionId) {
  const response = await api.post('/chat', { question, session_id: sessionId })
  return response.data
}

export async function fetchDatasetCoverage() {
  const response = await api.get('/dataset-coverage')
  return response.data
}

export async function sendChatFeedback(payload) {
  const response = await api.post('/feedback', payload)
  return response.data
}

export async function fetchFeedbackReviewList(status = 'all', limit = 50) {
  const response = await api.get('/feedback/review', {
    params: { status, limit }
  })
  return response.data
}

export async function updateFeedbackReview(feedbackId, payload) {
  const response = await api.post(`/feedback/review/${feedbackId}`, payload)
  return response.data
}

export default api
