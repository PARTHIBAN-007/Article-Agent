import { useEffect, useRef, useState } from 'react'
import { Markdown } from './Markdown'
import './App.css'
import './theme.css'

const API_BASE = 'http://localhost:8000'

const Icon = ({ name, size = 20 }) => {
  const icons = {
    menu: <><path d="M4 6h16M4 12h16M4 18h16" /></>,
    plus: <><path d="M12 5v14M5 12h14" /></>,
    chat: <><path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z" /></>,
    book: <><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V5H6.5A2.5 2.5 0 0 0 4 7.5z" /><path d="M4 7.5v12" /></>,
    send: <><path d="M22 2 11 13" /><path d="m22 2-7 20-4-9-9-4z" /></>,
    close: <><path d="M18 6 6 18M6 6l12 12" /></>,
  }
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icons[name]}</svg>
}

function App() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [publicationsOpen, setPublicationsOpen] = useState(false)
  const [publications, setPublications] = useState([])
  const [publicationError, setPublicationError] = useState('')
  const [publicationForm, setPublicationForm] = useState({ name: '', slug: '', feedUrl: '' })
  const [messages, setMessages] = useState([])
  const [sessionId, setSessionId] = useState(null)
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const messagesEndRef = useRef(null)

  const loadPublications = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/publications`)
      if (!response.ok) throw new Error('Could not load publications')
      setPublications(await response.json())
      setPublicationError('')
    } catch (error) {
      setPublicationError(error.message)
    }
  }

  useEffect(() => { loadPublications() }, [])
  useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, loading])

  const addPublication = async (event) => {
    event.preventDefault()
    try {
      const response = await fetch(`${API_BASE}/api/publications`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: publicationForm.name,
          slug: publicationForm.slug,
          feed_url: publicationForm.feedUrl,
        }),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(body?.detail || 'Could not add publication')
      }
      await loadPublications()
      setPublicationForm({ name: '', slug: '', feedUrl: '' })
      setPublicationError('')
    } catch (error) {
      setPublicationError(error.message)
    }
  }

  const sendMessage = async (event) => {
    event.preventDefault()
    const text = question.trim()
    if (!text || loading) return

    setMessages((current) => [...current, { role: 'user', content: text }])
    setQuestion('')
    setLoading(true)

    try {
      const response = await fetch(`${API_BASE}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, session_id: sessionId }),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(body?.detail || 'Chat request failed')
      }

      setMessages((current) => [...current, { role: 'assistant', content: '', sources: [] }])
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      const processFrame = (frame) => {
        const lines = frame.split('\n').filter((line) => line.startsWith('data:'))
        for (const line of lines) {
          const payload = line.slice(5).trim()
          if (!payload) continue
          const data = JSON.parse(payload)

          if (data.type === 'session') setSessionId(data.session_id)
          if (data.type === 'sources') {
            setMessages((current) => {
              const updated = [...current]
              updated[updated.length - 1] = { ...updated[updated.length - 1], sources: data.sources }
              return updated
            })
          }
          if (data.type === 'token' || data.type === 'error') {
            setMessages((current) => {
              const updated = [...current]
              const last = updated[updated.length - 1]
              updated[updated.length - 1] = { ...last, content: last.content + (data.content || '') }
              return updated
            })
          }
        }
      }

      while (true) {
        const { done, value } = await reader.read()
        buffer += decoder.decode(value || new Uint8Array(), { stream: !done }).replace(/\r\n/g, '\n')
        const frames = buffer.split('\n\n')
        buffer = frames.pop() || ''

        for (const frame of frames) {
          processFrame(frame)
        }
        if (done) {
          if (buffer.trim()) processFrame(buffer)
          break
        }
      }
    } catch (error) {
      setMessages((current) => {
        const errorText = `I couldn’t reach the assistant service. ${error.message}.`
        const last = current[current.length - 1]
        if (last?.role === 'assistant' && !last.content) {
          const updated = [...current]
          updated[updated.length - 1] = { ...last, content: errorText }
          return updated
        }
        return [...current, { role: 'assistant', content: errorText }]
      })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="app-shell">
      {sidebarOpen && <button className="sidebar-backdrop" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} />}
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand-row">
          <button className="icon-button sidebar-close" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)}><Icon name="close" /></button>
        </div>

        <button className="new-chat" onClick={() => { setMessages([]); setSessionId(null) }}>
          <Icon name="plus" size={18} />
          <span>New chat</span>
        </button>

        <nav className="sidebar-nav" aria-label="Main navigation">
          <button className="nav-item active"><Icon name="chat" size={18} /><span>Chat</span></button>
          <button className="nav-item" onClick={() => setPublicationsOpen(true)}><Icon name="book" size={18} /><span>Publications</span><span className="count">{publications.length}</span></button>
        </nav>

      </aside>

      <main className="chat-main">
        <header className="topbar">
          <button className="icon-button menu-button" aria-label="Open sidebar" onClick={() => setSidebarOpen(true)}><Icon name="menu" /></button>
          <button className="publications-button" onClick={() => setPublicationsOpen(true)}><Icon name="book" size={17} /> Publications</button>
        </header>

        <section className="conversation">
          {messages.length === 0 ? (
            <div className="welcome">
              <span className="welcome-kicker">RESEARCH WORKSPACE</span>
            </div>
          ) : (
            <div className="messages">
              {messages.map((message, index) => (
                <div key={index} className={`message-row ${message.role}`}>
                  <div className="message-content">
                    {(message.content || message.role !== 'assistant' || !loading) && (
                      <div className="message-bubble">
                        {message.role === 'assistant' ? <Markdown content={message.content} /> : message.content}
                      </div>
                    )}
                    {message.sources?.length > 0 && (
                      <div className="sources">
                        <span>Sources</span>
                        {message.sources.map((source, sourceIndex) => (
                          <a key={sourceIndex} href={source.url} target="_blank" rel="noreferrer">{source.title || source.url}</a>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {loading && <div className="message-row assistant"><div className="typing"><i /><i /><i /></div></div>}
              <div ref={messagesEndRef} />
            </div>
          )}
        </section>

        <div className="composer-wrap">
          <form className="composer" onSubmit={sendMessage}>
            <textarea
              aria-label="Message"
              placeholder="Ask a question about your articles…"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) sendMessage(event)
              }}
              rows="1"
            />
            <button className="send-button" type="submit" aria-label="Send message" disabled={!question.trim() || loading}><Icon name="send" size={18} /></button>
          </form>
        </div>
      </main>

      {publicationsOpen && (
        <div className="publications-overlay" role="dialog" aria-modal="true" aria-label="Publications">
          <button className="overlay-backdrop" aria-label="Close publications" onClick={() => setPublicationsOpen(false)} />
          <aside className="publications-panel">
            <div className="panel-header">
              <div><p className="eyebrow">LIBRARY</p><h2>Publications</h2></div>
              <button className="icon-button" aria-label="Close publications" onClick={() => setPublicationsOpen(false)}><Icon name="close" /></button>
            </div>

            <form className="publication-form" onSubmit={addPublication}>
              <h3>Add a publication</h3>
              <label>Name<input required value={publicationForm.name} onChange={(e) => setPublicationForm({ ...publicationForm, name: e.target.value })} /></label>
              <label>Slug<input required value={publicationForm.slug} onChange={(e) => setPublicationForm({ ...publicationForm, slug: e.target.value })} /></label>
              <label>Feed URL<input required type="url" value={publicationForm.feedUrl} onChange={(e) => setPublicationForm({ ...publicationForm, feedUrl: e.target.value })} /></label>
              <button className="add-button" type="submit"><Icon name="plus" size={17} /> Add publication</button>
            </form>

            {publicationError && <div className="publication-error">{publicationError}</div>}
            <div className="publication-list">
              {publications.map((publication) => (
                <article className="publication-card" key={publication.id}>
                  <div className="publication-icon">{publication.name?.[0]?.toUpperCase() || 'P'}</div>
                  <div><strong>{publication.name}</strong><span>{publication.feed_url || 'No feed URL'}</span></div>
                </article>
              ))}
              {!publicationError && publications.length === 0 && <div className="empty-publications">No publications yet.</div>}
            </div>
          </aside>
        </div>
      )}
    </div>
  )
}

export default App
