import { useState, useEffect } from 'react'
import { Mail, HardDrive, BarChart2, RefreshCw, Trash2, Archive, ChevronRight, ChevronLeft, AlertTriangle, CheckCircle, Loader, X } from 'lucide-react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts'
import './App.css'

const API = ''  // same origin, proxied in dev

// ─── helpers ────────────────────────────────────────────────────────────────

function fmtNum(n) {
  if (n == null) return '—'
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M'
  if (n >= 1_000) return (n / 1_000).toFixed(1) + 'K'
  return String(n)
}

function StorageBar({ pct, used, total }) {
  const color = pct > 90 ? '#f87171' : pct > 70 ? '#fbbf24' : '#34d399'
  return (
    <div className="storage-bar-wrap">
      <div className="storage-bar-track">
        <div className="storage-bar-fill" style={{ width: `${Math.min(pct, 100)}%`, background: color }} />
      </div>
      <span className="storage-bar-label">
        {used?.toFixed(1)} GB / {total?.toFixed(1)} GB ({pct?.toFixed(1)}%)
      </span>
    </div>
  )
}

function StatCard({ label, total, unread, accent, onClick }) {
  return (
    <div className="stat-card stat-card-clickable" style={accent ? { borderColor: accent + '66' } : {}} onClick={onClick} title="Click for an aggregated overview">
      <div className="stat-card-label">{label}</div>
      <div className="stat-card-value" style={accent ? { color: accent } : {}}>{fmtNum(total)}</div>
      {unread > 0 && <div className="stat-card-unread">{fmtNum(unread)} unread</div>}
    </div>
  )
}

// ─── category summary modal ──────────────────────────────────────────────────

function SummaryList({ title, items, suffix }) {
  if (!items || !items.length) return null
  return (
    <div className="summary-block">
      <h4 className="summary-block-title">{title}</h4>
      <div className="summary-rows">
        {items.map((it, i) => (
          <div className="summary-row" key={i}>
            <span className="summary-row-value truncate" title={it.value}>{it.value}</span>
            <span className="summary-row-count">{it.count}{suffix || ''}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

function SummaryModal({ category, year, onClose }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)
  const [sample, setSample] = useState(400)         // committed sample size driving the fetch
  const [sampleInput, setSampleInput] = useState(400) // live slider value

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    const url = `${API}/api/summary/${encodeURIComponent(category)}?sample=${sample}${year ? `&year=${year}` : ''}`
    fetch(url)
      .then(r => r.json())
      .then(d => { if (!cancelled) { d.detail ? setError(d.detail) : setData(d); setLoading(false) } })
      .catch(e => { if (!cancelled) { setError(String(e)); setLoading(false) } })
    return () => { cancelled = true }
  }, [category, year, sample])

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal modal-wide" onClick={e => e.stopPropagation()}>
        <div className="summary-header">
          <h3 className="modal-title" style={{ textAlign: 'left', margin: 0 }}>
            {category}{year ? ` · ${year}` : ''} — overview
          </h3>
          <button className="toast-close" onClick={onClose}><X size={18} /></button>
        </div>

        <div className="sample-control">
          <label className="sample-label">
            Sample size: <strong>{sampleInput}</strong>
            {data?.total != null && sampleInput >= data.total && <span className="text-dim"> (all {fmtNum(data.total)})</span>}
          </label>
          <input
            type="range" min={100} max={2000} step={100}
            value={sampleInput}
            onChange={e => setSampleInput(Number(e.target.value))}
            className="sample-slider"
          />
          <button
            className="btn btn-accent"
            disabled={loading || sampleInput === sample}
            onClick={() => setSample(sampleInput)}
          >
            {loading ? <Loader size={14} className="spin" /> : 'Rescan'}
          </button>
        </div>
        <p className="sample-hint text-dim">Larger sample = more accurate, slower. ~2s per 200 messages.</p>

        {loading && (
          <div className="loading-msg"><Loader size={16} className="spin" /> Scanning {sample} messages…</div>
        )}
        {error && <div className="error-banner"><AlertTriangle size={14} /> {error}</div>}

        {data && !loading && (
          <>
            <p className="summary-meta">
              {data.total != null && <><strong style={{ color: 'var(--text-bright)', fontSize: 15 }}>{fmtNum(data.total)}</strong> total messages in {data.category}{data.year ? ` (${data.year})` : ''}. </>}
              Stats below are from a <strong>sample of {data.scanned}</strong> — {data.unique_senders} unique senders, {data.unique_subjects} unique subjects in that sample (not the full {data.total != null ? fmtNum(data.total) : 'set'}).
            </p>

            {(data.human_count != null) && (
              <div className="hm-split">
                <div className="hm-bar">
                  <div className="hm-bar-human" style={{ flex: data.human_count || 0.001 }} />
                  <div className="hm-bar-machine" style={{ flex: data.machine_count || 0.001 }} />
                </div>
                <div className="hm-legend">
                  <span><span className="hm-dot hm-dot-human" /> {data.human_count} human</span>
                  <span><span className="hm-dot hm-dot-machine" /> {data.machine_count} machine / bulk</span>
                  <span className="text-dim">(of {data.scanned} sampled)</span>
                </div>
              </div>
            )}

            <div className="summary-grid">
              <SummaryList title="👤 Human senders" items={data.top_human_senders} />
              <SummaryList title="🤖 Machine / bulk senders" items={data.top_machine_senders} />
              <SummaryList title="Top senders" items={data.top_senders} />
              <SummaryList title="Top sender domains" items={data.top_domains} />
              <SummaryList title="Top recipients" items={data.top_recipients} />
              <SummaryList title="Top subjects" items={data.top_subjects} />
              {data.attachment_types.length > 0 &&
                <SummaryList title="Attachment types" items={data.attachment_types} />}
            </div>
          </>
        )}
      </div>
    </div>
  )
}

// ─── action WebSocket helper ─────────────────────────────────────────────────

function runAction(params, onProgress, onDone, onError) {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const host = window.location.hostname
  const port = import.meta.env.DEV ? '8765' : window.location.port
  const ws = new WebSocket(`${proto}://${host}:${port}/ws/action`)
  ws.onopen = () => ws.send(JSON.stringify(params))
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data)
    if (msg.type === 'progress') onProgress(msg.count, msg.total)
    else if (msg.type === 'done') { onDone(msg.count); ws.close() }
    else if (msg.type === 'error') { onError(msg.message); ws.close() }
  }
  ws.onerror = () => onError('Connection error')
  return ws
}

// ─── confirm dialog ──────────────────────────────────────────────────────────

function ConfirmDialog({ title, body, onConfirm, onCancel, danger }) {
  return (
    <div className="modal-overlay">
      <div className="modal">
        <div className="modal-icon">{danger ? <AlertTriangle size={28} color="#f87171" /> : <AlertTriangle size={28} color="#fbbf24" />}</div>
        <h3 className="modal-title">{title}</h3>
        <p className="modal-body">{body}</p>
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onCancel}>Cancel</button>
          <button className={`btn ${danger ? 'btn-danger' : 'btn-accent'}`} onClick={onConfirm}>Confirm</button>
        </div>
      </div>
    </div>
  )
}

// ─── input dialog ────────────────────────────────────────────────────────────

function InputDialog({ title, label, defaultVal, onConfirm, onCancel }) {
  const [val, setVal] = useState(String(defaultVal || ''))
  return (
    <div className="modal-overlay">
      <div className="modal">
        <h3 className="modal-title">{title}</h3>
        <label className="modal-input-label">{label}</label>
        <input className="modal-input" type="number" min={1} value={val} onChange={e => setVal(e.target.value)} autoFocus />
        <div className="modal-actions">
          <button className="btn btn-ghost" onClick={onCancel}>Cancel</button>
          <button className="btn btn-accent" onClick={() => onConfirm(Number(val))}>OK</button>
        </div>
      </div>
    </div>
  )
}

// ─── progress toast ──────────────────────────────────────────────────────────

function Toast({ message, count, total, type, onClose }) {
  const icons = { running: <Loader size={16} className="spin" />, done: <CheckCircle size={16} color="#34d399" />, error: <X size={16} color="#f87171" /> }
  const pct = total > 0 ? Math.min(100, Math.round((count / total) * 100)) : null
  const remaining = total > 0 ? Math.max(0, total - count) : null
  return (
    <div className={`toast toast-${type}`}>
      <div className="toast-row">
        {icons[type]}
        <span className="toast-msg">{message}</span>
        {type !== 'running' && <button className="toast-close" onClick={onClose}><X size={12} /></button>}
      </div>
      {type === 'running' && total > 0 && (
        <>
          <div className="toast-bar"><div className="toast-bar-fill" style={{ width: `${pct}%` }} /></div>
          <div className="toast-stats">
            <span>{fmtNum(count)} / {fmtNum(total)} ({pct}%)</span>
            <span className="text-dim">{fmtNum(remaining)} left</span>
          </div>
        </>
      )}
      {type === 'running' && !total && count > 0 && (
        <div className="toast-stats"><span>{fmtNum(count)} processed…</span></div>
      )}
      {type === 'done' && <div className="toast-stats"><span className="text-success">{fmtNum(count)} done</span></div>}
    </div>
  )
}

// ─── preview-then-confirm dialog (for Trash Non-Human Mail) ──────────────────

function PreviewConfirmDialog({ year, onConfirm, onCancel }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    fetch(`${API}/api/machine-preview${year ? `?year=${year}` : ''}`)
      .then(r => r.json())
      .then(d => { if (!cancelled) (d.detail ? setError(d.detail) : setData(d)) })
      .catch(e => { if (!cancelled) setError(String(e)) })
    return () => { cancelled = true }
  }, [year])

  return (
    <div className="modal-overlay" onClick={onCancel}>
      <div className="modal modal-wide" onClick={e => e.stopPropagation()}>
        <div className="summary-header">
          <h3 className="modal-title" style={{ textAlign: 'left', margin: 0 }}>
            Trash Non-Human Mail{year ? ` · ${year}` : ''}
          </h3>
          <button className="toast-close" onClick={onCancel}><X size={18} /></button>
        </div>

        {!data && !error && (
          <div className="loading-msg"><Loader size={16} className="spin" /> Finding bulk / automated mail…</div>
        )}
        {error && <div className="error-banner"><AlertTriangle size={14} /> {error}</div>}

        {data && (
          <>
            <p className="modal-body" style={{ textAlign: 'left' }}>
              <strong style={{ color: 'var(--warning)', fontSize: 18 }}>{fmtNum(data.count)}</strong> messages
              match (newsletters, promotions, notifications — anything with an unsubscribe link or in an
              automated category{year ? `, from ${year}` : ''}). <strong>Mail you sent is never touched.</strong>
            </p>
            <p className="summary-meta">
              Below is a representative <strong>sample of {data.sampled}</strong> of those {fmtNum(data.count)} messages,
              grouped by sender and subject so you can see what they are. The counts below add up to ~{data.sampled}, not {fmtNum(data.count)}.
            </p>
            <div className="summary-grid">
              <SummaryList title="Senders" items={data.top_senders} />
              <SummaryList title="Sender domains" items={data.top_domains} />
              <SummaryList title="Subjects" items={data.top_subjects} />
            </div>
            <div className="modal-actions" style={{ marginTop: 16 }}>
              <button className="btn btn-ghost" onClick={onCancel}>Cancel</button>
              <button className="btn btn-danger" onClick={onConfirm} disabled={!data.count}>
                <Trash2 size={14} /> Trash {fmtNum(data.count)} messages
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

// ─── Gmail Stats tab ─────────────────────────────────────────────────────────

const STAT_ORDER = ['All Mail','Inbox','Sent','Unread','Promotions','Social','Updates','Forums','Spam','Trash']
const STAT_ACCENTS = { 'Promotions': '#6c8ef5', 'Social': '#a78bfa', 'Updates': '#34d399', 'Forums': '#fbbf24', 'Spam': '#f87171', 'Trash': '#6b7099', 'Unread': '#fb923c' }

function GmailTab({ stats, quota, selectedYear, onRefresh, loading }) {
  const [toast, setToast] = useState(null)
  const [confirm, setConfirm] = useState(null)
  const [input, setInput] = useState(null)
  const [summary, setSummary] = useState(null)
  const [preview, setPreview] = useState(null)

  function showToast(msg, type = 'running', count = 0, total = null) {
    setToast({ message: msg, type, count, total })
  }

  function execAction(params, label) {
    showToast(`${label}…`, 'running', 0, null)
    runAction(
      { ...params, year: selectedYear || undefined },
      (c, t) => showToast(`${label}…`, 'running', c, t),
      (c) => { showToast(`${label} — done`, 'done', c); onRefresh() },
      (e) => showToast(e, 'error'),
    )
  }

  const actions = [
    { id: 'trash_machine', label: 'Trash Non-Human Mail', icon: <Trash2 size={14} />, body: 'Move all bulk/automated mail (newsletters, promotions, notifications — anything with an unsubscribe link or in an automated category) to trash? Mail you sent is never touched.' },
    { id: 'delete_spam', label: 'Delete Spam', icon: <Trash2 size={14} />, danger: true, body: 'Permanently delete all spam emails? This cannot be undone.' },
    { id: 'trash_promotions', label: 'Trash Promotions', icon: <Trash2 size={14} /> },
    { id: 'trash_social', label: 'Trash Social', icon: <Trash2 size={14} /> },
    { id: 'trash_unread', label: 'Trash Unread', icon: <Trash2 size={14} /> },
    { id: 'trash_inbox', label: 'Trash Inbox', icon: <Trash2 size={14} /> },
    { id: 'trash_sent', label: 'Trash Sent', icon: <Trash2 size={14} /> },
    { id: 'trash_large', label: 'Trash Large (>10 MB)', icon: <Trash2 size={14} /> },
    { id: 'trash_older_than', label: 'Trash Older Than…', icon: <Trash2 size={14} />, needsDays: true },
    { id: 'empty_trash', label: 'Empty Trash', icon: <Trash2 size={14} />, danger: true, body: 'Permanently delete all trashed emails? This cannot be undone.' },
  ]

  function handleAction(a) {
    if (a.id === 'trash_machine') {
      setPreview({ action: a })
    } else if (a.needsDays) {
      setInput({ action: a, label: 'Number of days', defaultVal: 365 })
    } else {
      setConfirm({
        title: a.label + (selectedYear ? ` (${selectedYear})` : ''),
        body: a.body || `Move matching emails to trash${selectedYear ? ` from ${selectedYear}` : ''}?`,
        danger: a.danger,
        onConfirm: () => { setConfirm(null); execAction({ action: a.id }, a.label) },
      })
    }
  }

  return (
    <div className="tab-content">
      {quota && <StorageBar pct={quota.used_pct} used={quota.used_gb} total={quota.total_gb} />}

      {selectedYear && <div className="year-badge">Showing year: <strong>{selectedYear}</strong></div>}

      <div className="stats-grid">
        {STAT_ORDER.map(name => {
          const s = stats?.[name]
          return <StatCard key={name} label={name} total={s?.total} unread={s?.unread} accent={STAT_ACCENTS[name]} onClick={() => setSummary(name)} />
        })}
      </div>

      <div className="actions-section">
        <h3 className="section-title">Cleanup Actions</h3>
        <div className="action-grid">
          {actions.map(a => (
            <button key={a.id} className={`action-btn ${a.danger ? 'action-btn-danger' : ''}`} onClick={() => handleAction(a)}>
              {a.icon} {a.label}
            </button>
          ))}
        </div>
      </div>

      {confirm && (
        <ConfirmDialog
          title={confirm.title}
          body={confirm.body}
          danger={confirm.danger}
          onConfirm={confirm.onConfirm}
          onCancel={() => setConfirm(null)}
        />
      )}

      {input && (
        <InputDialog
          title={input.action.label + (selectedYear ? ` (${selectedYear})` : '')}
          label={input.label}
          defaultVal={input.defaultVal}
          onConfirm={(days) => {
            setInput(null)
            execAction({ action: input.action.id, days }, input.action.label)
          }}
          onCancel={() => setInput(null)}
        />
      )}

      {preview && (
        <PreviewConfirmDialog
          year={selectedYear}
          onCancel={() => setPreview(null)}
          onConfirm={() => { setPreview(null); execAction({ action: 'trash_machine' }, 'Trash Non-Human Mail') }}
        />
      )}

      {summary && (
        <SummaryModal category={summary} year={selectedYear} onClose={() => setSummary(null)} />
      )}

      {toast && (
        <Toast {...toast} onClose={() => setToast(null)} />
      )}
    </div>
  )
}

// ─── Yearly breakdown tab ────────────────────────────────────────────────────

function YearlyTab({ yearly, onSelectYear }) {
  if (!yearly) return <div className="loading-msg"><Loader size={20} className="spin" /> Loading yearly data…</div>

  const years = Object.keys(yearly).sort((a, b) => b - a)
  const data = years.map(y => ({ year: y, count: yearly[y] }))
  const max = Math.max(...data.map(d => d.count))

  return (
    <div className="tab-content">
      <h3 className="section-title">Email Volume by Year</h3>
      <div className="yearly-chart">
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
            <XAxis dataKey="year" tick={{ fill: '#6b7099', fontSize: 12 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: '#6b7099', fontSize: 12 }} axisLine={false} tickLine={false} tickFormatter={v => fmtNum(v)} />
            <Tooltip
              contentStyle={{ background: '#1a1d27', border: '1px solid #2e3148', borderRadius: 8, color: '#c8cde8' }}
              cursor={{ fill: 'rgba(108,142,245,0.1)' }}
              formatter={(v) => [fmtNum(v), 'Emails']}
            />
            <Bar dataKey="count" radius={[4, 4, 0, 0]}>
              {data.map((d, i) => (
                <Cell key={i} fill={d.count === max ? '#6c8ef5' : '#2e3148'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div className="yearly-table">
        <table>
          <thead>
            <tr><th>Year</th><th>Emails</th><th></th></tr>
          </thead>
          <tbody>
            {data.map(d => (
              <tr key={d.year}>
                <td className="text-bright">{d.year}</td>
                <td className="font-mono text-accent">{fmtNum(d.count)}</td>
                <td>
                  <button className="btn-row" onClick={() => onSelectYear(Number(d.year))}>
                    View <ChevronRight size={14} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ─── Drive tab ───────────────────────────────────────────────────────────────

function DriveTab({ onRefresh }) {
  const [items, setItems] = useState(null)
  const [stack, setStack] = useState([]) // [{id, name}]
  const [quota, setQuota] = useState(null)
  const [loading, setLoading] = useState(false)
  const [toast, setToast] = useState(null)
  const [confirm, setConfirm] = useState(null)

  const currentId = stack.length > 0 ? stack[stack.length - 1].id : null

  function showToast(msg, type = 'running', count = 0) {
    setToast({ message: msg, type, count })
  }

  async function loadDrive(folderId) {
    setLoading(true)
    try {
      const url = folderId ? `/api/drive?folder_id=${folderId}` : '/api/drive'
      const res = await fetch(API + url)
      const data = await res.json()
      setItems(data.items)
      setQuota(data.quota)
    } catch (e) {
      showToast('Failed to load Drive: ' + e.message, 'error')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { loadDrive(currentId) }, [currentId])

  function driveAction(action, item) {
    const label = action === 'drive_trash' ? 'Trash' : 'Archive'
    setConfirm({
      title: `${label} "${item.name}"`,
      body: `${label} this ${item.is_file ? 'file' : 'folder'} (${item.size_formatted})?`,
      danger: action === 'drive_trash',
      onConfirm: () => {
        setConfirm(null)
        showToast(`${label} "${item.name}"…`, 'running')
        runAction(
          { action, folder_id: item.id },
          () => {},
          () => { showToast(`Done — "${item.name}" ${label.toLowerCase()}d`, 'done', 1); loadDrive(currentId) },
          (e) => showToast(e, 'error'),
        )
      },
    })
  }

  const totalSize = items ? items.reduce((s, i) => s + (i.size || 0), 0) : 0

  return (
    <div className="tab-content">
      {quota && <StorageBar pct={quota.used_pct} used={quota.used_gb} total={quota.total_gb} />}

      <div className="drive-breadcrumb">
        <button className="btn-crumb" onClick={() => { setStack([]); loadDrive(null) }} disabled={stack.length === 0}>
          My Drive
        </button>
        {stack.map((s, i) => (
          <span key={s.id} className="flex items-center gap-2">
            <ChevronRight size={14} className="text-dim" />
            <button className="btn-crumb" onClick={() => { setStack(prev => prev.slice(0, i + 1)); loadDrive(s.id) }}>
              {s.name}
            </button>
          </span>
        ))}
        {stack.length > 0 && (
          <button className="btn btn-ghost ml-auto" onClick={() => { setStack(prev => prev.slice(0, -1)); loadDrive(stack[stack.length - 2]?.id || null) }}>
            <ChevronLeft size={14} /> Up
          </button>
        )}
      </div>

      {loading && <div className="loading-msg"><Loader size={16} className="spin" /> Loading…</div>}

      {items && !loading && (
        <div className="drive-list">
          {items.length === 0 && <div className="text-dim" style={{ padding: '24px', textAlign: 'center' }}>Empty folder</div>}
          {items.map(item => {
            const pct = totalSize > 0 ? (item.size / totalSize * 100) : 0
            return (
              <div key={item.id} className="drive-item">
                <div className="drive-item-left">
                  <span className="drive-item-icon">{item.is_file ? '📄' : '📁'}</span>
                  <div className="drive-item-info">
                    <div
                      className="drive-item-name text-bright truncate"
                      onClick={() => !item.is_file && (setStack(prev => [...prev, { id: item.id, name: item.name }]))}
                      style={!item.is_file ? { cursor: 'pointer' } : {}}
                    >
                      {item.name}
                    </div>
                    <div className="drive-item-bar-row">
                      <div className="drive-mini-bar">
                        <div className="drive-mini-fill" style={{ width: `${Math.min(pct, 100)}%` }} />
                      </div>
                      <span className="text-dim" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                        {item.size_formatted} · {pct.toFixed(1)}%
                      </span>
                    </div>
                  </div>
                </div>
                <div className="drive-item-actions">
                  {!item.is_file && (
                    <button className="icon-btn" title="Open" onClick={() => setStack(prev => [...prev, { id: item.id, name: item.name }])}>
                      <ChevronRight size={14} />
                    </button>
                  )}
                  <button className="icon-btn icon-btn-archive" title="Archive" onClick={() => driveAction('drive_archive', item)}>
                    <Archive size={14} />
                  </button>
                  <button className="icon-btn icon-btn-danger" title="Trash" onClick={() => driveAction('drive_trash', item)}>
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {confirm && (
        <ConfirmDialog
          title={confirm.title}
          body={confirm.body}
          danger={confirm.danger}
          onConfirm={confirm.onConfirm}
          onCancel={() => setConfirm(null)}
        />
      )}

      {toast && <Toast {...toast} onClose={() => setToast(null)} />}
    </div>
  )
}

// ─── Main App ────────────────────────────────────────────────────────────────

export default function App() {
  const [tab, setTab] = useState('gmail')
  const [stats, setStats] = useState(null)
  const [quota, setQuota] = useState(null)
  const [yearly, setYearly] = useState(null)
  const [selectedYear, setSelectedYear] = useState(null)
  const [loading, setLoading] = useState(false)
  const [authOk, setAuthOk] = useState(null)
  const [error, setError] = useState(null)

  async function checkAuth() {
    try {
      const r = await fetch(API + '/api/auth/status')
      const d = await r.json()
      setAuthOk(d.authenticated)
    } catch {
      setAuthOk(false)
    }
  }

  async function loadStats(year) {
    setLoading(true)
    setError(null)
    try {
      const url = year ? `/api/year/${year}` : '/api/stats'
      const r = await fetch(API + url)
      if (!r.ok) throw new Error(await r.text())
      const d = await r.json()
      setStats(d.stats)
      setQuota(d.quota)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  async function loadYearly() {
    try {
      const r = await fetch(API + '/api/yearly')
      const d = await r.json()
      setYearly(d.yearly)
    } catch { }
  }

  useEffect(() => { checkAuth() }, [])

  useEffect(() => {
    if (authOk) {
      loadStats(selectedYear)
      if (!yearly) loadYearly()
    }
  }, [authOk, selectedYear])

  function selectYear(y) {
    setSelectedYear(y)
    setTab('gmail')
    loadStats(y)
  }

  function clearYear() {
    setSelectedYear(null)
    loadStats(null)
  }

  return (
    <div className="app">
      {/* ── Header ── */}
      <header className="app-header">
        <div className="header-logo">
          <span className="logo-icon">✉️</span>
          <span className="logo-text">Gmail Manager</span>
        </div>
        <div className="header-actions">
          {selectedYear && (
            <button className="btn btn-ghost" onClick={clearYear}>
              <X size={14} /> Clear year {selectedYear}
            </button>
          )}
          <button className="btn btn-ghost" onClick={() => { loadStats(selectedYear); loadYearly() }} disabled={loading}>
            <RefreshCw size={14} className={loading ? 'spin' : ''} /> Refresh
          </button>
        </div>
      </header>

      {/* ── Auth warning ── */}
      {authOk === false && (
        <div className="auth-warning">
          <AlertTriangle size={16} />
          Not authenticated. Run <code>python gmail_manager.py</code> to authorise first, then reload this page.
        </div>
      )}

      {/* ── Tabs ── */}
      <nav className="tab-bar">
        <button className={`tab-btn ${tab === 'gmail' ? 'active' : ''}`} onClick={() => setTab('gmail')}>
          <Mail size={15} /> Gmail
        </button>
        <button className={`tab-btn ${tab === 'yearly' ? 'active' : ''}`} onClick={() => setTab('yearly')}>
          <BarChart2 size={15} /> Yearly
        </button>
        <button className={`tab-btn ${tab === 'drive' ? 'active' : ''}`} onClick={() => setTab('drive')}>
          <HardDrive size={15} /> Drive
        </button>
      </nav>

      {/* ── Content ── */}
      {error && <div className="error-banner"><AlertTriangle size={14} /> {error}</div>}

      {tab === 'gmail' && (
        <GmailTab stats={stats} quota={quota} selectedYear={selectedYear} onRefresh={() => loadStats(selectedYear)} loading={loading} />
      )}
      {tab === 'yearly' && (
        <YearlyTab yearly={yearly} onSelectYear={selectYear} />
      )}
      {tab === 'drive' && (
        <DriveTab onRefresh={() => loadStats(selectedYear)} />
      )}
    </div>
  )
}
