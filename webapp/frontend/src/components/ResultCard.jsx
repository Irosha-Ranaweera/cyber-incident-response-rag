import { useState, useCallback } from 'react'
import { CheckCircle, Copy, AlertTriangle, Loader2 } from 'lucide-react'

export default function ResultCard({ title, answer, isStreaming, variant, error }) {
  const [copied, setCopied] = useState(false)

  const accentConfig =
    variant === 'rag'
      ? {
          border: 'border-emerald-500/30',
          headerBg: 'bg-emerald-900/20',
          headerBorder: 'border-emerald-500/30',
          titleColor: 'text-emerald-400',
          pillColor: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30',
          dot: 'bg-emerald-400',
        }
      : {
          border: 'border-amber-500/30',
          headerBg: 'bg-amber-900/20',
          headerBorder: 'border-amber-500/30',
          titleColor: 'text-amber-400',
          pillColor: 'bg-amber-500/20 text-amber-300 border-amber-500/30',
          dot: 'bg-amber-400',
        }

  const handleCopy = useCallback(async () => {
    if (!answer) return
    try {
      await navigator.clipboard.writeText(answer)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard not available — silently fail
    }
  }, [answer])

  return (
    <div className={`rounded-lg border ${accentConfig.border} bg-[#111827] overflow-hidden flex flex-col`}>
      {/* Header */}
      <div
        className={`flex items-center justify-between px-4 py-2.5 border-b ${accentConfig.headerBg} ${accentConfig.headerBorder}`}
      >
        <div className="flex items-center gap-2">
          <span className={`inline-block w-2 h-2 rounded-full ${accentConfig.dot}`} />
          <span className={`text-sm font-semibold ${accentConfig.titleColor}`}>{title}</span>
          {isStreaming && (
            <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-xs border ${accentConfig.pillColor}`}>
              <Loader2 className="w-2.5 h-2.5 animate-spin" />
              Generating…
            </span>
          )}
        </div>

        {/* Copy button — only show when there's complete content */}
        {answer && !isStreaming && !error && (
          <button
            onClick={handleCopy}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded text-xs text-gray-400 hover:text-white border border-gray-700 hover:border-gray-500 bg-gray-800/50 hover:bg-gray-700/50"
            title="Copy to clipboard"
          >
            {copied ? (
              <>
                <CheckCircle className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-emerald-400">Copied</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" />
                <span>Copy</span>
              </>
            )}
          </button>
        )}
      </div>

      {/* Body */}
      <div className="flex-1 px-4 py-3 min-h-[120px]">
        {error ? (
          <div className="flex items-start gap-2 text-red-400">
            <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
            <span className="text-sm">{error}</span>
          </div>
        ) : !answer && !isStreaming ? (
          <p className="text-sm text-gray-600 italic">Answer will appear here…</p>
        ) : (
          <p
            className={`answer-text text-sm text-gray-100 ${isStreaming ? 'typing-cursor' : ''}`}
          >
            {answer}
          </p>
        )}
      </div>
    </div>
  )
}
