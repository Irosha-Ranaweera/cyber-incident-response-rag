import { useState } from 'react'
import { ExternalLink, ChevronDown, ChevronUp } from 'lucide-react'

const SOURCE_CONFIG = {
  'NIST SP 800-61r2': {
    key: 'nist',
    short: 'NIST',
    badgeClass: 'badge-nist',
    barColor: 'bg-blue-500',
    barBg: 'bg-blue-900/30',
  },
  'CISA Advisory': {
    key: 'cisa',
    short: 'CISA',
    badgeClass: 'badge-cisa',
    barColor: 'bg-orange-500',
    barBg: 'bg-orange-900/30',
  },
  'Stack Exchange Security': {
    key: 'stackexchange',
    short: 'Stack Exchange',
    badgeClass: 'badge-stackexchange',
    barColor: 'bg-emerald-500',
    barBg: 'bg-emerald-900/30',
  },
  'MITRE ATT&CK': {
    key: 'mitre',
    short: 'MITRE',
    badgeClass: 'badge-mitre',
    barColor: 'bg-purple-500',
    barBg: 'bg-purple-900/30',
  },
}

function getSourceConfig(source) {
  return SOURCE_CONFIG[source] || {
    key: 'unknown',
    short: source || 'Unknown',
    badgeClass: 'badge-unknown',
    barColor: 'bg-gray-500',
    barBg: 'bg-gray-900/30',
  }
}

export default function ChunkCard({ chunk, index }) {
  const [expanded, setExpanded] = useState(false)
  const cfg = getSourceConfig(chunk.source)
  const scorePercent = Math.round((chunk.score || 0) * 100)

  const TRUNCATE_CHARS = 280
  const needsTruncation = chunk.text.length > TRUNCATE_CHARS
  const displayText =
    !expanded && needsTruncation
      ? chunk.text.slice(0, TRUNCATE_CHARS) + '…'
      : chunk.text

  return (
    <div className="rounded-lg border border-gray-800 bg-[#111827] overflow-hidden animate-fade-in">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-gray-800 bg-[#0f1623]">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-xs font-mono text-gray-600">#{index + 1}</span>
          <span className={`px-2 py-0.5 rounded text-xs font-semibold ${cfg.badgeClass}`}>
            {cfg.short}
          </span>
          {chunk.section && (
            <span className="text-xs text-gray-500 truncate hidden sm:block" title={chunk.section}>
              {chunk.section}
            </span>
          )}
        </div>
        {/* Relevance score */}
        <div className="flex items-center gap-2 flex-shrink-0 ml-2">
          <span className="text-xs text-gray-500">Relevance</span>
          <div className={`relative w-16 h-1.5 rounded-full ${cfg.barBg}`}>
            <div
              className={`absolute inset-y-0 left-0 rounded-full ${cfg.barColor}`}
              style={{ width: `${scorePercent}%` }}
            />
          </div>
          <span className="text-xs font-mono font-bold text-gray-300 w-8 text-right">
            {chunk.score.toFixed(2)}
          </span>
        </div>
      </div>

      {/* Body */}
      <div className="px-3 py-2.5">
        <p className="text-xs text-gray-300 leading-relaxed font-mono">{displayText}</p>
        {needsTruncation && (
          <button
            onClick={() => setExpanded((e) => !e)}
            className="mt-1.5 flex items-center gap-1 text-xs text-blue-400 hover:text-blue-300"
          >
            {expanded ? (
              <>
                <ChevronUp className="w-3 h-3" /> Show less
              </>
            ) : (
              <>
                <ChevronDown className="w-3 h-3" /> Show more
              </>
            )}
          </button>
        )}
      </div>

      {/* Footer */}
      {chunk.url && (
        <div className="px-3 py-1.5 border-t border-gray-800 bg-[#0f1623]">
          <a
            href={chunk.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-xs text-blue-400 hover:text-blue-300 truncate max-w-full"
          >
            <ExternalLink className="w-3 h-3 flex-shrink-0" />
            <span className="truncate">{chunk.url}</span>
          </a>
        </div>
      )}
    </div>
  )
}
