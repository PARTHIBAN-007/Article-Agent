import { BookOpen, LogOut, MessageSquare, PanelLeft, Plus, Trash2 } from 'lucide-react'

export function Sidebar({
  open,
  onClose,
  onNewChat,
  loading,
  publicationsCount,
  onOpenPublications,
  sessions,
  sessionId,
  onSelectSession,
  onDeleteSession,
  user,
  onSignOut,
}) {
  return (
    <>
      {open && (
        <button
          type="button"
          aria-label="Close sidebar"
          onClick={onClose}
          className="fixed inset-0 z-40 bg-ink/20 md:hidden"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-[264px] flex-none flex flex-col bg-sidebar border-r border-line transition-all duration-200 md:static ${
          open
            ? 'translate-x-0 p-3.5 md:w-[264px]'
            : '-translate-x-full p-3.5 md:w-0 md:p-0 md:border-r-0 md:overflow-hidden md:invisible'
        }`}
      >
        <div className="h-10 flex items-center justify-between px-1">
          <div className="flex items-center text-[11px] font-semibold tracking-[0.16em] text-muted whitespace-nowrap">
            <span>Article Assistant</span>
          </div>
          <button
            type="button"
            title="Close sidebar"
            aria-label="Close sidebar"
            onClick={onClose}
            className="w-8 h-8 rounded-lg grid place-items-center text-muted hover:bg-soft hover:text-ink cursor-pointer"
          >
            <PanelLeft size={16} />
          </button>
        </div>

        <button
          type="button"
          onClick={onNewChat}
          disabled={loading}
          className="h-10 my-3 rounded-xl border border-line-strong bg-accent hover:bg-accent-hover text-accent-ink flex items-center justify-center gap-2 px-3 text-[13px] font-semibold cursor-pointer disabled:opacity-60"
        >
          <Plus size={16} />
          <span>New chat</span>
        </button>

        <button
          type="button"
          onClick={onOpenPublications}
          className="h-9.5 mb-3.5 rounded-lg border border-line bg-surface hover:bg-highlight hover:border-line-strong text-ink flex items-center gap-2.5 px-2.5 text-[13px] font-medium cursor-pointer"
        >
          <BookOpen size={16} />
          <span>Publications</span>
          <span className="ml-auto min-w-5.5 h-5 px-1.5 rounded-full grid place-items-center bg-highlight border border-line-strong text-ink text-[11px] font-semibold tabular-nums">
            {publicationsCount}
          </span>
        </button>

        <div className="flex-1 min-h-0 flex flex-col">
          <div className="px-1.5 pb-2 text-[10px] font-semibold tracking-[0.14em] text-muted">
            CONVERSATIONS
          </div>
          <div className="flex-1 min-h-0 overflow-y-auto flex flex-col gap-0.5 pr-0.5">
            {sessions.length === 0 ? (
              <div className="rounded-lg border border-dashed border-line-strong py-3.5 px-2.5 text-center text-xs text-muted">
                No saved sessions yet
              </div>
            ) : (
              sessions.map((item) => {
                const isActive = item.session_id === sessionId
                return (
                  <div
                    key={item.session_id}
                    className={`group flex items-center gap-1 rounded-lg border px-1 py-0.5 ${
                      isActive ? 'bg-highlight border-line-strong' : 'border-transparent hover:bg-soft'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectSession(item.session_id)}
                      title={item.title}
                      className="flex-1 min-w-0 h-8.5 flex items-center gap-2 px-1.5 text-left text-[12.5px] font-medium cursor-pointer"
                    >
                      <MessageSquare size={14} />
                      <span className="truncate">{item.title || 'New chat'}</span>
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${item.title || 'session'}`}
                      onClick={(e) => onDeleteSession(e, item.session_id)}
                      className={`w-6.5 h-6.5 flex-none rounded-md grid place-items-center text-muted hover:bg-danger-bg hover:text-danger-ink cursor-pointer ${
                        isActive ? 'opacity-100' : 'opacity-70 md:opacity-0 md:group-hover:opacity-100'
                      }`}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                )
              })
            )}
          </div>
        </div>

        <footer className="mt-3 pt-3 border-t border-line">
          <div className="flex items-center gap-2.5 px-3 py-2 rounded-xl border border-line bg-surface">
            <div className="flex-1 min-w-0">
              <strong className="block text-[12.5px] font-semibold truncate">{user.username}</strong>
            </div>
            <button
              type="button"
              title="Sign out"
              aria-label="Sign out"
              onClick={onSignOut}
              className="w-8 h-8 rounded-lg grid place-items-center text-muted hover:bg-soft hover:text-ink cursor-pointer"
            >
              <LogOut size={15} />
            </button>
          </div>
        </footer>
      </aside>
    </>
  )
}
