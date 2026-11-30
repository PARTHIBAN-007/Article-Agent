import { useEffect, useRef, useState } from 'react'
import './App.css'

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
      if (!response.ok) throw new Error('Could not add publication')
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
        body: JSON.stringify({ message: text }),
      })
      if (!response.ok) throw new Error('Chat request failed')
      const data = await response.json()
      setMessages((current) => [...current, { role: 'assistant', content: data.answer, sources: data.sources || [] }])
    } catch (error) {
      setMessages((current) => [...current, { role: 'assistant', content: `I couldn’t reach the assistant service. ${error.message}.` }])
    } finally {
      setLoading(false)
    }
  }

  const samplePrompts = [
    'Summarize the latest ingested article',
    'What topics are in the publication library?',
    'Find articles about AI architecture',
  ]

  return (
    <div className="app-shell">
      {sidebarOpen && <button className="sidebar-backdrop" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)} />}
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand-row">
          <div className="brand-mark">A</div>
          <span className="brand-name">Article Agent</span>
          <button className="icon-button sidebar-close" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)}><Icon name="close" /></button>
        </div>

        <button className="new-chat" onClick={() => setMessages([])}>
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
          <div className="topbar-title"><span>Article Agent</span><small>Ready</small></div>
          <button className="publications-button" onClick={() => setPublicationsOpen(true)}><Icon name="book" size={17} /> Publications</button>
        </header>

        <section className="conversation">
          {messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-mark">A</div>
              <p className="eyebrow">YOUR RESEARCH ASSISTANT</p>
              <h1>What would you like to explore?</h1>
              <p className="welcome-copy">Search across your article library and ask questions grounded in ingested publications.</p>
              <div className="prompt-grid">
                {samplePrompts.map((prompt) => (
                  <button key={prompt} onClick={() => setQuestion(prompt)}>{prompt}<span>↗</span></button>
                ))}
              </div>
            </div>
          ) : (
            <div className="messages">
              {messages.map((message, index) => (
                <div key={index} className={`message-row ${message.role}`}>
                  {message.role === 'assistant' && <div className="assistant-avatar">A</div>}
                  <div className="message-content">
                    <div className="message-bubble">{message.content}</div>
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
              {loading && <div className="message-row assistant"><div className="assistant-avatar">A</div><div className="typing"><i /><i /><i /></div></div>}
              <div ref={messagesEndRef} />
            </div>
          )}
        </section>

        <div className="composer-wrap">
          <form className="composer" onSubmit={sendMessage}>
            <textarea
              aria-label="Message Article Agent"
              placeholder="Ask about your articles..."
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) sendMessage(event)
              }}
              rows="1"
            />
            <button className="send-button" type="submit" aria-label="Send message" disabled={!question.trim() || loading}><Icon name="send" size={18} /></button>
          </form>
          <p className="disclaimer">Article Agent can make mistakes. Check important sources.</p>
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
              <label>Name<input required value={publicationForm.name} onChange={(e) => setPublicationForm({ ...publicationForm, name: e.target.value })} placeholder="Example Journal" /></label>
              <label>Slug<input required value={publicationForm.slug} onChange={(e) => setPublicationForm({ ...publicationForm, slug: e.target.value })} placeholder="example-journal" /></label>
              <label>Feed URL<input type="url" value={publicationForm.feedUrl} onChange={(e) => setPublicationForm({ ...publicationForm, feedUrl: e.target.value })} placeholder="https://example.com/feed.xml" /></label>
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
