import { useEffect, useState } from 'react'

import publicConfig from './config'
import AdminReviewPage from './pages/AdminReviewPage'
import ChatPage from './pages/ChatPage'

function getRouteFromHash() {
  if (typeof window === 'undefined') {
    return 'chat'
  }

  const hash = String(window.location.hash || '').trim().toLowerCase()
  return hash === '#/admin' ? 'admin' : 'chat'
}

function App() {
  const [route, setRoute] = useState(getRouteFromHash)

  useEffect(() => {
    document.title = route === 'admin'
      ? `${publicConfig.app.name} | Admin Review`
      : publicConfig.app.name
  }, [route])

  useEffect(() => {
    const handleHashChange = () => {
      setRoute(getRouteFromHash())
    }

    window.addEventListener('hashchange', handleHashChange)
    return () => window.removeEventListener('hashchange', handleHashChange)
  }, [])

  const openAdminReview = () => {
    window.location.hash = '/admin'
  }

  const openChat = () => {
    window.location.hash = '/'
  }

  return (
    <>
      <div className={route === 'chat' ? 'app-view' : 'app-view app-view-hidden'} aria-hidden={route !== 'chat'}>
        <ChatPage onOpenAdminReview={openAdminReview} />
      </div>
      <div className={route === 'admin' ? 'app-view' : 'app-view app-view-hidden'} aria-hidden={route !== 'admin'}>
        <AdminReviewPage active={route === 'admin'} onBackToChat={openChat} />
      </div>
    </>
  )
}

export default App
