import { useEffect, useState } from 'react'
import { Database, Cpu, BookOpen } from 'lucide-react'

const SOURCE_CONFIG = {
  nist: { label: 'NIST', color: 'bg-blue-500/20 text-blue-400 border-blue-500/30' },
  cisa: { label: 'CISA', color: 'bg-orange-500/20 text-orange-400 border-orange-500/30' },
  stackexchange: { label: 'Stack Exchange', color: 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30' },
  mitre: { label: 'MITRE', color: 'bg-purple-500/20 text-purple-400 border-purple-500/30' },
}

function SourcePill({ sourceKey, count }) {
  const cfg = SOURCE_CONFIG[sourceKey] || {
    label: sourceKey,
    color: 'bg-gray-500/20 text-gray-400 border-gray-500/30',
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${cfg.color}`}
    >
      <span>{cfg.label}</span>
      <span className="font-bold">{count.toLocaleString()}</span>
    </span>
  )
}

export default function StatsBar() {
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const res = await fetch('/api/stats')
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        const data = await res.json()
        setStats(data)
      } catch (err) {
        setError(err.message)
      } finally {
        setLoading(false)
      }
    }
    fetchStats()
  }, [])

  if (loading) {
    return (
      <div className="border-b border-gray-800 bg-[#0d1120]">
        <div className="max-w-screen-2xl mx-auto px-4 sm:px-6 py-2.5">
          <div className="flex items-center gap-3">
            <div className="h-4 w-32 rounded bg-gray-800 animate-pulse" />
            <div className="h-6 w-20 rounded-full bg-gray-800 animate-pulse" />
            <div className="h-6 w-20 rounded-full bg-gray-800 animate-pulse" />
          </div>
        </div>
      </div>
    )
  }

  if (error || !stats) {
    return (
      <div className="border-b border-gray-800 bg-[#0d1120]">
        <div className="max-w-screen-2xl mx-auto px-4 sm:px-6 py-2.5">
          <span className="text-xs text-red-400">Stats unavailable — backend may be starting</span>
        </div>
      </div>
    )
  }

  return (
    <div className="border-b border-gray-800 bg-[#0d1120]">
      <div className="max-w-screen-2xl mx-auto px-4 sm:px-6 py-2.5">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          {/* Total chunks */}
          <div className="flex items-center gap-1.5 text-xs text-gray-400">
            <Database className="w-3.5 h-3.5 text-blue-400 flex-shrink-0" />
            <span className="font-semibold text-white">{stats.total_chunks.toLocaleString()}</span>
            <span>chunks indexed</span>
          </div>

          {/* Divider */}
          <div className="hidden sm:block w-px h-3 bg-gray-700" />

          {/* Source breakdown */}
          <div className="flex items-center gap-2 flex-wrap">
            {Object.entries(stats.sources).map(([key, count]) => (
              <SourcePill key={key} sourceKey={key} count={count} />
            ))}
          </div>

          {/* Divider */}
          <div className="hidden sm:block w-px h-3 bg-gray-700 ml-auto" />

          {/* Models */}
          <div className="flex items-center gap-3 ml-auto sm:ml-0">
            <div className="flex items-center gap-1.5 text-xs text-gray-400">
              <Cpu className="w-3.5 h-3.5 text-emerald-400 flex-shrink-0" />
              <span className="font-medium text-emerald-400">{stats.model}</span>
            </div>
            <div className="flex items-center gap-1.5 text-xs text-gray-400">
              <BookOpen className="w-3.5 h-3.5 text-blue-400 flex-shrink-0" />
              <span className="font-medium text-blue-400">{stats.embed_model}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
