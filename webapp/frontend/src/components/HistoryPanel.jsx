import { useState, useEffect } from 'react'
import { Clock, ChevronRight, Trash2, X } from 'lucide-react'

const STORAGE_KEY = 'cyberir_query_history'
const MAX_HISTORY = 10

export function useHistory() {
  const [history, setHistory] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
    } catch {
      return []
    }
  })

  const addEntry = (entry) => {
    setHistory((prev) => {
      const next = [
        { ...entry, id: Date.now(), timestamp: new Date().toISOString() },
        ...prev.filter((h) => h.question !== entry.question),
      ].slice(0, MAX_HISTORY)
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
      return next
    })
  }

  const clearHistory = () => {
    setHistory([])
    localStorage.removeItem(STORAGE_KEY)
  }

  return { history, addEntry, clearHistory }
}

function formatTime(iso) {
  try {
    const d = new Date(iso)
    const now = new Date()
    const diffMs = now - d
    const diffMin = Math.floor(diffMs / 60000)
    if (diffMin < 1) return 'just now'
    if (diffMin < 60) return `${diffMin}m ago`
    const diffHr = Math.floor(diffMin / 60)
    if (diffHr < 24) return `${diffHr}h ago`
    return d.toLocaleDateString()
  } catch {
    return ''
  }
}

const MODE_BADGE = {
  rag: 'bg-emerald-500/20 text-emerald-400',
  baseline: 'bg-amber-500/20 text-amber-400',
  compare: 'bg-blue-500/20 text-blue-400',
}

export default function HistoryPanel({ history, onSelect, onClear, isOpen, onClose }) {
  if (!isOpen) return null

  return (
    <div className="flex flex-col h-full bg-[#111827] border-l border-gray-800 w-72 flex-shrink-0 animate-slide-in">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-gray-800">
        <div className="flex items-center gap-2">
          <Clock className="w-4 h-4 text-blue-400" />
          <span className="text-sm font-semibold text-gray-200">History</span>
          <span className="text-xs text-gray-500">({history.length})</span>
        </div>
        <div className="flex items-center gap-1">
          {history.length > 0 && (
            <button
              onClick={onClear}
              className="p-1.5 rounded hover:bg-red-900/30 text-gray-500 hover:text-red-400"
              title="Clear history"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            onClick={onClose}
            className="p-1.5 rounded hover:bg-gray-700 text-gray-500 hover:text-gray-300"
            title="Close"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* List */}
      <div className="flex-1 overflow-y-auto">
        {history.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-40 text-center px-4">
            <Clock className="w-8 h-8 text-gray-700 mb-2" />
            <p className="text-xs text-gray-600">No queries yet.</p>
            <p className="text-xs text-gray-700 mt-1">Your recent queries will appear here.</p>
          </div>
        ) : (
          <ul className="divide-y divide-gray-800">
            {history.map((item) => (
              <li key={item.id}>
                <button
                  onClick={() => onSelect(item)}
                  className="w-full text-left px-4 py-3 hover:bg-gray-800/60 group"
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-xs text-gray-300 line-clamp-2 flex-1 leading-relaxed group-hover:text-white">
                      {item.question}
                    </p>
                    <ChevronRight className="w-3.5 h-3.5 text-gray-600 group-hover:text-blue-400 flex-shrink-0 mt-0.5" />
                  </div>
                  <div className="flex items-center gap-2 mt-1.5">
                    <span
                      className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-medium ${
                        MODE_BADGE[item.mode] || MODE_BADGE.rag
                      }`}
                    >
                      {item.mode?.toUpperCase()}
                    </span>
                    <span className="text-[10px] text-gray-600">{formatTime(item.timestamp)}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
