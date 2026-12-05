import { Moon, Sun } from 'lucide-react'
import { useState } from 'react'
import { loginUser, registerUser, setStoredToken } from '../api/client'

export function AuthScreen({ theme, onToggleTheme, onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (submitting) return
    setError('')
    setSubmitting(true)
    try {
      const payload =
        mode === 'register'
          ? await registerUser({ email, username, password })
          : await loginUser({ email, password })
      setStoredToken(payload.access_token)
      onAuthenticated(payload.user)
    } catch (err) {
      setError(err.message || 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  const inputCls =
    'h-10 rounded-lg border border-line bg-bg px-3 text-sm text-ink placeholder:text-muted outline-none focus:border-line-strong focus:bg-surface'

  return (
    <div className="min-h-svh flex flex-col bg-bg text-ink">
      <header className="h-14 flex items-center justify-between px-6 border-b border-line bg-surface">
        <div className="flex items-center text-[11px] font-semibold tracking-[0.16em] text-muted">
          <span>Article Assistant</span>
        </div>
        <button
          type="button"
          onClick={onToggleTheme}
          title={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
          aria-label={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
          className="w-8.5 h-8.5 rounded-lg border border-line bg-soft text-ink hover:bg-highlight grid place-items-center cursor-pointer"
        >
          {theme === 'light' ? <Moon size={16} /> : <Sun size={16} />}
        </button>
      </header>

      <main className="flex-1 grid place-items-center px-4 py-8">
        <section
          aria-label="Authentication"
          className="w-full max-w-[410px] rounded-2xl border border-line bg-surface p-7"
        >
          <span className="inline-block px-2.5 py-0.5 rounded-full bg-highlight border border-line-strong text-muted text-[10px] font-semibold tracking-[0.12em]">
            RESEARCH WORKSPACE
          </span>
          <h1 className="mt-3 mb-1 font-serif text-3xl font-medium tracking-tight">
            {mode === 'login' ? 'Welcome back' : 'Create an account'}
          </h1>
          <p className="text-[13.5px] leading-relaxed text-muted">
            {mode === 'login'
              ? 'Sign in to access your synced chat sessions and publications.'
              : 'Register to save your research sessions across reloads.'}
          </p>

          <div
            role="tablist"
            aria-label="Authentication mode"
            className="grid grid-cols-2 gap-1 my-5 p-1 rounded-xl bg-soft border border-line"
          >
            {['login', 'register'].map((tab) => (
              <button
                key={tab}
                type="button"
                role="tab"
                aria-selected={mode === tab}
                onClick={() => {
                  setMode(tab)
                  setError('')
                }}
                className={`h-8.5 rounded-lg text-[13px] font-medium cursor-pointer ${
                  mode === tab
                    ? 'bg-surface border border-line-strong text-ink'
                    : 'text-muted hover:text-ink'
                }`}
              >
                {tab === 'login' ? 'Sign In' : 'Create Account'}
              </button>
            ))}
          </div>

          <form className="flex flex-col gap-3.5" onSubmit={handleSubmit}>
            <label className="flex flex-col gap-1.5 text-xs font-medium text-muted">
              Email
              <input
                type="email"
                required
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className={inputCls}
              />
            </label>

            {mode === 'register' && (
              <label className="flex flex-col gap-1.5 text-xs font-medium text-muted">
                Display Name
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={100}
                  autoComplete="username"
                  placeholder="Alex Researcher"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className={inputCls}
                />
              </label>
            )}

            <label className="flex flex-col gap-1.5 text-xs font-medium text-muted">
              Password
              <input
                type="password"
                required
                minLength={mode === 'register' ? 8 : 1}
                maxLength={128}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                placeholder={mode === 'register' ? 'At least 8 characters' : 'Enter password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={inputCls}
              />
            </label>

            {error && (
              <div
                role="alert"
                className="px-3 py-2 rounded-lg border border-line-strong bg-danger-bg text-danger-ink text-xs font-medium"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="h-10.5 mt-1 rounded-xl border border-line-strong bg-accent hover:bg-accent-hover text-accent-ink text-[13.5px] font-semibold cursor-pointer disabled:opacity-60"
            >
              {submitting ? 'Please wait…' : mode === 'login' ? 'Sign In' : 'Create Account'}
            </button>
          </form>
        </section>
      </main>
    </div>
  )
}
