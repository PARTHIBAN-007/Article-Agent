import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createChatSession,
  createPublication,
  deleteChatSession,
  deletePublication,
  fetchMe,
  fetchPublications,
  fetchSessionMessages,
  fetchSessions,
  getSessionStorageKey,
  getStoredToken,
  setStoredToken,
  streamChat,
} from './api/client'
import {
  BookOpen,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  FileText,
  Moon,
  PanelLeft,
  Send,
  Square,
  Sun,
} from 'lucide-react'
import { AuthScreen } from './components/AuthScreen'
import { PublicationsDrawer } from './components/PublicationsDrawer'
import { Sidebar } from './components/Sidebar'
import { Markdown } from './Markdown'

const THEME_KEY = 'articleagent_theme'

const STARTER_PROMPTS = [
  { label: 'Synthesize findings', prompt: 'Synthesize the core findings and cited takeaways from my recent articles.' },
  { label: 'Compare perspectives', prompt: 'Compare technical approaches and trade-offs across my stored publications.' },
  { label: 'Evidence & claims', prompt: 'Trace the strongest claims and supporting evidence in recent articles.' },
]

export default function App() {
  const [theme, setTheme] = useState(() => window.localStorage.getItem(THEME_KEY) || 'light')
  const [authChecking, setAuthChecking] = useState(() => Boolean(getStoredToken()))
  const [user, setUser] = useState(null)

  const [sidebarOpen, setSidebarOpen] = useState(() => window.innerWidth >= 768)
  const closeSidebarOnMobile = () => {
    if (window.innerWidth < 768) setSidebarOpen(false)
  }
  const [publicationsOpen, setPublicationsOpen] = useState(false)
  const [publications, setPublications] = useState([])
  const [publicationError, setPublicationError] = useState('')
  const [publicationForm, setPublicationForm] = useState({ name: '', slug: '', feedUrl: '' })

  const [sessions, setSessions] = useState([])
  const [sessionId, setSessionId] = useState(null)
  const [messages, setMessages] = useState([])
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const [copiedKey, setCopiedKey] = useState('')
  const [openSources, setOpenSources] = useState({})

  const messagesEndRef = useRef(null)
  const textareaRef = useRef(null)
  const abortRef = useRef(null)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    window.localStorage.setItem(THEME_KEY, theme)
  }, [theme])

  const toggleTheme = () => setTheme((curr) => (curr === 'light' ? 'dark' : 'light'))

  const handleSignOut = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setStoredToken(null)
    setUser(null)
    setSessions([])
    setSessionId(null)
    setMessages([])
    setPublications([])
    setOpenSources({})
    setLoading(false)
  }, [])

  const loadSessionHistory = useCallback(
    async (targetId, uid) => {
      if (!targetId) return
      setLoadingHistory(true)
      try {
        const data = await fetchSessionMessages(targetId, handleSignOut)
        setSessionId(data.session_id)
        setOpenSources({})
        if (uid) window.localStorage.setItem(getSessionStorageKey(uid), data.session_id)
        setMessages(
          (data.messages || []).map((m) => ({
            id: m.id,
            role: m.role,
            content: m.content,
            retrievedDoc: m.retrieved_doc || [],
            latencyMs: m.latency_ms,
            traceId: m.trace_id,
            sources: m.sources || [],
          }))
        )
      } catch {
        setSessionId(null)
        setMessages([])
      } finally {
        setLoadingHistory(false)
      }
    },
    [handleSignOut]
  )

  const bootstrapWorkspace = useCallback(
    async (authUser) => {
      const [sessionList, pubList] = await Promise.all([
        fetchSessions(handleSignOut).catch(() => []),
        fetchPublications(handleSignOut).catch(() => []),
      ])
      setSessions(sessionList)
      setPublications(pubList)

      const savedId = window.localStorage.getItem(getSessionStorageKey(authUser.id))
      const initial = sessionList.find((s) => s.session_id === savedId) || sessionList[0] || null
      if (initial) {
        await loadSessionHistory(initial.session_id, authUser.id)
      } else {
        setSessionId(null)
        setMessages([])
      }
    },
    [handleSignOut, loadSessionHistory]
  )

  useEffect(() => {
    if (!getStoredToken()) {
      setAuthChecking(false)
      return
    }
    let cancelled = false
    fetchMe(handleSignOut)
      .then(async (me) => {
        if (cancelled) return
        setUser(me)
        await bootstrapWorkspace(me)
      })
      .catch(() => {
        if (!cancelled) handleSignOut()
      })
      .finally(() => {
        if (!cancelled) setAuthChecking(false)
      })
    return () => {
      cancelled = true
    }
  }, [bootstrapWorkspace, handleSignOut])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const handleNewChat = async () => {
    if (loading || !user) return
    try {
      const created = await createChatSession('New chat', handleSignOut)
      setSessions((curr) => [created, ...curr])
      setSessionId(created.session_id)
      setMessages([])
      setOpenSources({})
      window.localStorage.setItem(getSessionStorageKey(user.id), created.session_id)
      closeSidebarOnMobile()
    } catch (error) {
      setMessages([{ role: 'assistant', content: `Could not create a new session: ${error.message}` }])
    }
  }

  const handleDeleteSession = async (event, targetId) => {
    event.stopPropagation()
    if (!user || (loading && sessionId === targetId)) return
    try {
      await deleteChatSession(targetId, handleSignOut)
      const remaining = sessions.filter((s) => s.session_id !== targetId)
      setSessions(remaining)
      if (sessionId === targetId) {
        setOpenSources({})
        if (remaining[0]) {
          await loadSessionHistory(remaining[0].session_id, user.id)
        } else {
          window.localStorage.removeItem(getSessionStorageKey(user.id))
          setSessionId(null)
          setMessages([])
        }
      }
    } catch (error) {
      setMessages((curr) => [
        ...curr,
        { role: 'assistant', content: `Could not delete session: ${error.message}` },
      ])
    }
  }

  const addPublication = async (event) => {
    event.preventDefault()
    try {
      await createPublication(publicationForm, handleSignOut)
      setPublications(await fetchPublications(handleSignOut))
      setPublicationForm({ name: '', slug: '', feedUrl: '' })
      setPublicationError('')
    } catch (error) {
      setPublicationError(error.message || 'Could not add publication')
    }
  }

  const handleDeletePublication = async (publicationId) => {
    if (!user) return
    try {
      await deletePublication(publicationId, handleSignOut)
      setPublications((curr) => curr.filter((item) => item.id !== publicationId))
      setPublicationError('')
    } catch (error) {
      setPublicationError(error.message || 'Could not delete publication')
    }
  }

  const copyText = async (value, key) => {
    if (!value) return
    try {
      await navigator.clipboard.writeText(value)
      setCopiedKey(key)
      window.setTimeout(() => setCopiedKey((curr) => (curr === key ? '' : curr)), 1600)
    } catch {
      // Clipboard may be unavailable
    }
  }

  const submitPrompt = async (promptText) => {
    const text = promptText.trim()
    if (!text || loading || !user) return

    setMessages((curr) => [...curr, { role: 'user', content: text }])
    setQuestion('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
    setLoading(true)

    const controller = new AbortController()
    abortRef.current = controller

    try {
      setMessages((curr) => [...curr, { role: 'assistant', content: '', sources: [], latencyMs: null, traceId: null }])

      await streamChat(
        { message: text, sessionId, signal: controller.signal },
        {
          onUnauthorized: handleSignOut,
          onEvent: (data) => {
            if (data.type === 'session') {
              setSessionId(data.session_id)
              window.localStorage.setItem(getSessionStorageKey(user.id), data.session_id)
              setSessions((curr) => {
                const exists = curr.some((s) => s.session_id === data.session_id)
                if (exists) {
                  return curr.map((s) => (s.session_id === data.session_id ? { ...s, title: data.title || s.title } : s))
                }
                return [
                  {
                    session_id: data.session_id,
                    user_id: data.user_id,
                    title: data.title || 'New chat',
                    created_at: new Date().toISOString(),
                    updated_at: new Date().toISOString(),
                  },
                  ...curr,
                ]
              })
            }
            if (data.type === 'sources') {
              setMessages((curr) => {
                const updated = [...curr]
                updated[updated.length - 1] = { ...updated[updated.length - 1], sources: data.sources || [] }
                return updated
              })
            }
            if (data.type === 'token' || data.type === 'error') {
              setMessages((curr) => {
                const updated = [...curr]
                const last = updated[updated.length - 1]
                updated[updated.length - 1] = { ...last, content: last.content + (data.content || '') }
                return updated
              })
            }
            if (data.type === 'done') {
              setMessages((curr) => {
                const updated = [...curr]
                const last = updated[updated.length - 1]
                updated[updated.length - 1] = {
                  ...last,
                  latencyMs: data.latency_ms ?? last.latencyMs,
                  traceId: data.trace_id ?? last.traceId,
                }
                return updated
              })
            }
          },
        }
      )
      fetchSessions(handleSignOut).then(setSessions).catch(() => {})
    } catch (error) {
      setMessages((curr) => {
        const updated = [...curr]
        const last = updated[updated.length - 1]
        const fallback =
          error.name === 'AbortError'
            ? '_Generation stopped._'
            : `I couldn’t reach the assistant service. ${error.message}.`
        if (last?.role === 'assistant' && !last.content) {
          updated[updated.length - 1] = { ...last, content: fallback }
          return updated
        }
        return error.name === 'AbortError' ? updated : [...updated, { role: 'assistant', content: fallback }]
      })
    } finally {
      abortRef.current = null
      setLoading(false)
    }
  }

  if (authChecking) {
    return (
      <div className="h-svh grid place-items-center bg-bg text-ink">
        <div className="px-5 py-3 rounded-xl border border-line bg-surface text-[13px] font-medium">
          Verifying session…
        </div>
      </div>
    )
  }

  if (!user) {
    return (
      <AuthScreen
        theme={theme}
        onToggleTheme={toggleTheme}
        onAuthenticated={async (authUser) => {
          setUser(authUser)
          await bootstrapWorkspace(authUser)
        }}
      />
    )
  }

  const activeSession = sessions.find((s) => s.session_id === sessionId)

  return (
    <div className="h-svh flex overflow-hidden bg-bg text-ink">
      <Sidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onNewChat={handleNewChat}
        loading={loading}
        publicationsCount={publications.length}
        onOpenPublications={() => {
          setPublicationsOpen(true)
          closeSidebarOnMobile()
        }}
        sessions={sessions}
        sessionId={sessionId}
        onSelectSession={(id) => {
          if (!loading && id !== sessionId) {
            closeSidebarOnMobile()
            loadSessionHistory(id, user.id)
          }
        }}
        onDeleteSession={handleDeleteSession}
        user={user}
        onSignOut={handleSignOut}
      />

      <main className="min-w-0 flex-1 flex flex-col bg-bg">
        <header className="h-14.5 flex-none flex items-center justify-between gap-3 px-4 md:px-6 border-b border-line bg-surface">
          <div className="min-w-0 flex items-center gap-2.5">
            {!sidebarOpen && (
              <button
                type="button"
                title="Open sidebar"
                aria-label="Open sidebar"
                onClick={() => setSidebarOpen(true)}
                className="w-8.5 h-8.5 rounded-lg border border-line bg-soft hover:bg-highlight text-ink grid place-items-center cursor-pointer"
              >
                <PanelLeft size={16} />
              </button>
            )}
            <strong className="text-[13.5px] font-semibold tracking-tight max-w-[200px] sm:max-w-[380px] truncate">
              {activeSession?.title || 'New chat'}
            </strong>
          </div>

          <div className="flex items-center gap-2 flex-none">
            <button
              type="button"
              onClick={toggleTheme}
              title={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
              aria-label={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
              className="w-8.5 h-8.5 rounded-lg border border-line bg-soft hover:bg-highlight text-ink grid place-items-center cursor-pointer"
            >
              {theme === 'light' ? <Moon size={16} /> : <Sun size={16} />}
            </button>
            <button
              type="button"
              onClick={() => setPublicationsOpen(true)}
              className="h-8.5 rounded-lg border border-line bg-surface hover:bg-highlight text-ink flex items-center gap-1.5 px-3 text-xs font-medium cursor-pointer"
            >
              <BookOpen size={15} />
              <span>Publications</span>
            </button>
          </div>
        </header>

        <section className="flex-1 min-h-0 overflow-y-auto">
          {loadingHistory ? (
            <div className="min-h-full max-w-[760px] mx-auto flex flex-col items-center justify-center text-center px-5 py-9">
              <span className="inline-block px-2.5 py-0.5 rounded-full bg-highlight border border-line-strong text-muted text-[10px] font-semibold tracking-[0.14em] mb-3">
                SYNCING CONVERSATION
              </span>
              <h1 className="font-serif text-3xl font-medium tracking-tight">Loading messages…</h1>
            </div>
          ) : messages.length === 0 ? (
            <div className="min-h-full max-w-[760px] mx-auto flex flex-col items-center justify-center text-center px-5 py-9">
              <span className="inline-block px-2.5 py-0.5 rounded-full bg-highlight border border-line-strong text-muted text-[10px] font-semibold tracking-[0.14em] mb-3.5">
                RESEARCH WORKSPACE
              </span>
              <h1 className="font-serif text-[34px] sm:text-[42px] leading-tight font-medium tracking-tight mb-2.5">
                Article Assistant
              </h1>
              <p className="max-w-[490px] text-sm leading-relaxed text-muted">
                Your personal research assistant for exploring ideas and finding grounded answers.
              </p>
              <div className="flex flex-wrap items-center justify-center gap-2 mt-6">
                {STARTER_PROMPTS.map((item) => (
                  <button
                    key={item.label}
                    type="button"
                    onClick={() => submitPrompt(item.prompt)}
                    className="h-8.5 px-3.5 rounded-full border border-line bg-surface hover:bg-highlight hover:border-line-strong text-xs font-medium text-ink cursor-pointer"
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="w-[min(800px,calc(100%-24px))] md:w-[min(800px,calc(100%-40px))] mx-auto py-7">
              {messages.map((msg, idx) => (
                <div key={msg.id || idx} className={`flex my-5 items-start ${msg.role === 'user' ? 'justify-end' : ''}`}>
                  <div className="max-w-[88%] md:max-w-[82%] min-w-0">
                    {(msg.content || msg.role !== 'assistant' || !loading) && (
                      <div
                        className={`rounded-2xl px-4 py-3 text-sm leading-[1.65] ${
                          msg.role === 'user'
                            ? 'bg-accent border border-line-strong text-accent-ink rounded-br-xs whitespace-pre-wrap'
                            : 'bg-surface border border-line text-ink rounded-bl-xs'
                        }`}
                      >
                        {msg.role === 'assistant' ? <Markdown content={msg.content} /> : msg.content}
                      </div>
                    )}

                    {msg.role === 'assistant' && msg.content && (
                      <div className="flex items-center flex-wrap gap-1.5 mt-1.5">
                        <button
                          type="button"
                          onClick={() => copyText(msg.content, `msg-${idx}`)}
                          className="h-5.5 px-2 rounded-full border border-line bg-soft hover:bg-highlight text-muted hover:text-ink text-[10.5px] font-mono inline-flex items-center gap-1 cursor-pointer"
                        >
                          <Copy size={11} />
                          <span>{copiedKey === `msg-${idx}` ? 'Copied' : 'Copy'}</span>
                        </button>
                        {msg.sources?.length > 0 && (() => {
                          const srcKey = msg.id || idx
                          const isOpen = Boolean(openSources[srcKey])
                          return (
                            <button
                              type="button"
                              aria-expanded={isOpen}
                              onClick={() =>
                                setOpenSources((curr) => ({ ...curr, [srcKey]: !curr[srcKey] }))
                              }
                              className={`h-5.5 px-2 rounded-full border text-[10.5px] font-mono inline-flex items-center gap-1 cursor-pointer ${
                                isOpen
                                  ? 'border-line-strong bg-highlight text-ink'
                                  : 'border-line bg-soft hover:bg-highlight text-muted hover:text-ink'
                              }`}
                            >
                              <FileText size={11} />
                              <span>Sources ({msg.sources.length})</span>
                              {isOpen ? <ChevronUp size={11} /> : <ChevronDown size={11} />}
                            </button>
                          )
                        })()}
                        {typeof msg.latencyMs === 'number' && (
                          <span className="h-5.5 px-2 rounded-full border border-line bg-soft text-muted text-[10.5px] font-mono tabular-nums inline-flex items-center">
                            {Math.round(msg.latencyMs)} ms
                          </span>
                        )}
                      </div>
                    )}

                    {msg.sources?.length > 0 && Boolean(openSources[msg.id || idx]) && (
                      <div className="mt-2 rounded-xl border border-line bg-soft p-2 flex flex-col gap-1">
                        {msg.sources.map((src, sIdx) => (
                          <a
                            key={sIdx}
                            href={src.url}
                            target="_blank"
                            rel="noreferrer"
                            className="flex items-center justify-between gap-2 rounded-lg border border-transparent hover:border-line-strong hover:bg-highlight px-2.5 py-1.5 text-xs font-medium text-ink no-underline"
                          >
                            <span className="truncate">{src.title || src.url}</span>
                            <ExternalLink size={12} className="flex-none text-muted" />
                          </a>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {loading && !messages[messages.length - 1]?.content && (
                <div className="flex my-5 items-start">
                  <div aria-label="Assistant is typing" className="h-9.5 px-3.5 rounded-xl border border-line bg-surface flex items-center gap-1.5">
                    <span className="w-1.5 h-1.5 rounded-full bg-muted animate-bounce" />
                    <span className="w-1.5 h-1.5 rounded-full bg-muted animate-bounce [animation-delay:0.15s]" />
                    <span className="w-1.5 h-1.5 rounded-full bg-muted animate-bounce [animation-delay:0.3s]" />
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>
          )}
        </section>

        <div className="flex-none px-3 py-3 md:px-6 md:pb-4.5 bg-bg border-t border-line">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              submitPrompt(question)
            }}
            className="w-full max-w-[800px] min-h-13.5 mx-auto flex items-end gap-2 p-2 rounded-2xl border border-line bg-surface focus-within:border-line-strong"
          >
            <textarea
              ref={textareaRef}
              aria-label="Message"
              placeholder="Ask a research question across your articles…"
              value={question}
              onChange={(e) => {
                setQuestion(e.target.value)
                e.target.style.height = 'auto'
                e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  submitPrompt(question)
                }
              }}
              rows="1"
              className="flex-1 resize-none border-0 outline-none min-h-9.5 max-h-40 px-2 py-2 text-sm text-ink placeholder:text-muted bg-transparent"
            />
            {loading ? (
              <button
                type="button"
                aria-label="Stop generating"
                onClick={() => abortRef.current?.abort()}
                className="w-9.5 h-9.5 flex-none rounded-xl border border-line-strong bg-accent text-accent-ink grid place-items-center cursor-pointer"
              >
                <Square size={15} />
              </button>
            ) : (
              <button
                type="submit"
                aria-label="Send message"
                disabled={!question.trim()}
                className="w-9.5 h-9.5 flex-none rounded-xl border border-line-strong bg-accent hover:bg-accent-hover text-accent-ink grid place-items-center cursor-pointer disabled:border-line disabled:bg-soft disabled:text-muted disabled:cursor-not-allowed"
              >
                <Send size={16} />
              </button>
            )}
          </form>
        </div>
      </main>

      <PublicationsDrawer
        open={publicationsOpen}
        onClose={() => setPublicationsOpen(false)}
        publications={publications}
        form={publicationForm}
        setForm={setPublicationForm}
        error={publicationError}
        onSubmit={addPublication}
        onDelete={handleDeletePublication}
      />
    </div>
  )
}
