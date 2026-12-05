import { Plus, Trash2, X } from 'lucide-react'

export function PublicationsDrawer({
  open,
  onClose,
  publications,
  form,
  setForm,
  error,
  onSubmit,
  onDelete,
}) {
  if (!open) return null

  const inputCls =
    'h-10 rounded-lg border border-line bg-bg px-2.5 text-[13.5px] font-normal text-ink outline-none focus:border-line-strong focus:bg-surface'

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Publications">
      <button
        type="button"
        aria-label="Close publications"
        onClick={onClose}
        className="absolute inset-0 bg-ink/25"
      />
      <aside className="absolute right-0 top-0 bottom-0 w-[min(420px,92vw)] bg-surface border-l border-line p-5.5 overflow-y-auto">
        <div className="flex items-start justify-between border-b border-line pb-4">
          <div>
            <p className="mb-1 text-[10px] font-semibold tracking-[0.14em] text-muted">LIBRARY</p>
            <h2 className="font-serif text-2xl font-medium tracking-tight">Publications</h2>
          </div>
          <button
            type="button"
            aria-label="Close publications"
            onClick={onClose}
            className="w-8 h-8 rounded-lg grid place-items-center text-muted hover:bg-soft"
          >
            <X size={18} />
          </button>
        </div>

        <form className="flex flex-col gap-3 py-5" onSubmit={onSubmit}>
          <h3 className="text-[13px] font-semibold">Add a publication</h3>
          <label className="flex flex-col gap-1.5 text-[11px] font-medium text-muted">
            Name
            <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={inputCls} />
          </label>
          <label className="flex flex-col gap-1.5 text-[11px] font-medium text-muted">
            Slug
            <input required value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} className={inputCls} />
          </label>
          <label className="flex flex-col gap-1.5 text-[11px] font-medium text-muted">
            Feed URL
            <input required type="url" value={form.feedUrl} onChange={(e) => setForm({ ...form, feedUrl: e.target.value })} className={inputCls} />
          </label>
          <button
            type="submit"
            className="h-10 rounded-lg border border-line-strong bg-accent hover:bg-accent-hover text-accent-ink flex items-center justify-center gap-2 text-xs font-semibold cursor-pointer"
          >
            <Plus size={16} /> Add publication
          </button>
        </form>

        {error && (
          <div className="mb-3 rounded-lg border border-line-strong bg-danger-bg text-danger-ink p-2.5 text-xs">
            {error}
          </div>
        )}

        <div className="flex flex-col gap-2">
          {publications.map((pub) => (
            <article
              key={pub.id}
              className="flex items-center justify-between gap-2 rounded-xl border border-line bg-bg hover:bg-highlight px-3 py-2.5"
            >
              <div className="min-w-0">
                <strong className="block text-xs font-semibold truncate">{pub.name}</strong>
                <span className="block truncate text-[11px] text-muted mt-0.5">
                  {pub.feed_url || 'No feed URL'}
                </span>
              </div>
              <button
                type="button"
                aria-label={`Delete ${pub.name}`}
                title="Delete publication"
                onClick={() => onDelete(pub.id)}
                className="w-7.5 h-7.5 flex-none rounded-lg grid place-items-center text-muted hover:bg-danger-bg hover:text-danger-ink cursor-pointer"
              >
                <Trash2 size={14} />
              </button>
            </article>
          ))}
          {!error && publications.length === 0 && (
            <div className="rounded-xl border border-dashed border-line-strong text-muted p-6 text-center text-xs">
              No publications yet.
            </div>
          )}
        </div>
      </aside>
    </div>
  )
}
