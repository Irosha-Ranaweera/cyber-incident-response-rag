import { useRef } from 'react'
import { Loader2, Send, Sliders } from 'lucide-react'

const EXAMPLE_QUERIES = [
  'How do I contain a ransomware infection?',
  'What are the first steps after detecting a data breach?',
  'How should I respond to a phishing attack?',
  'What logs should I collect during a security incident?',
  'How do I isolate a compromised host from the network?',
  'What is the process for malware analysis and eradication?',
  'How do I handle credential theft incidents?',
  'What should be in an incident response runbook?',
  'How to detect lateral movement in Active Directory?',
  'What are indicators of compromise for APT attacks?',
]

const MODE_BUTTONS = [
  {
    key: 'rag',
    label: 'RAG',
    description: 'Context-augmented',
    active: 'bg-emerald-600 text-white border-emerald-500',
    inactive: 'text-gray-400 border-gray-700 hover:border-emerald-700 hover:text-emerald-300',
  },
  {
    key: 'baseline',
    label: 'Baseline',
    description: 'Model only',
    active: 'bg-amber-600 text-white border-amber-500',
    inactive: 'text-gray-400 border-gray-700 hover:border-amber-700 hover:text-amber-300',
  },
  {
    key: 'compare',
    label: 'Compare',
    description: 'Side by side',
    active: 'bg-blue-600 text-white border-blue-500',
    inactive: 'text-gray-400 border-gray-700 hover:border-blue-700 hover:text-blue-300',
  },
]

export default function QueryPanel({
  query,
  setQuery,
  mode,
  setMode,
  topK,
  setTopK,
  onSubmit,
  status,
}) {
  const textareaRef = useRef(null)
  const isLoading = status === 'retrieving' || status === 'generating'

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
      e.preventDefault()
      if (!isLoading && query.trim()) onSubmit()
    }
  }

  const handleChipClick = (q) => {
    setQuery(q)
    textareaRef.current?.focus()
  }

  return (
    <div className="rounded-lg border border-gray-800 bg-[#111827] overflow-hidden">
      {/* Query textarea */}
      <div className="p-4">
        <label className="block text-xs font-medium text-gray-500 mb-2 uppercase tracking-wider">
          Security Query
        </label>
        <textarea
          ref={textareaRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Describe your cybersecurity incident or ask a question…"
          rows={4}
          className="w-full bg-[#0a0e1a] border border-gray-700 rounded-lg px-4 py-3 text-sm text-gray-100 placeholder-gray-600 resize-none focus:outline-none focus:ring-2 focus:ring-blue-500/50 focus:border-blue-500/50"
          disabled={isLoading}
        />
        <p className="mt-1 text-[10px] text-gray-600">
          Press <kbd className="px-1 py-0.5 rounded bg-gray-800 text-gray-500 font-mono text-[10px]">Ctrl</kbd>+
          <kbd className="px-1 py-0.5 rounded bg-gray-800 text-gray-500 font-mono text-[10px]">Enter</kbd> to submit
        </p>
      </div>

      {/* Controls */}
      <div className="px-4 pb-4 space-y-4">
        {/* Mode toggle */}
        <div>
          <label className="block text-xs font-medium text-gray-500 mb-2 uppercase tracking-wider">
            Mode
          </label>
          <div className="flex gap-2">
            {MODE_BUTTONS.map((btn) => (
              <button
                key={btn.key}
                onClick={() => setMode(btn.key)}
                disabled={isLoading}
                className={`flex-1 py-2 px-3 rounded-lg border text-xs font-medium transition-all ${
                  mode === btn.key ? btn.active : btn.inactive
                } disabled:opacity-50 disabled:cursor-not-allowed`}
              >
                <div className="font-semibold">{btn.label}</div>
                <div className={`text-[10px] mt-0.5 ${mode === btn.key ? 'text-white/70' : 'text-gray-600'}`}>
                  {btn.description}
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Top-K slider — only relevant for RAG/compare */}
        {mode !== 'baseline' && (
          <div>
            <div className="flex items-center justify-between mb-2">
              <label className="flex items-center gap-1.5 text-xs font-medium text-gray-500 uppercase tracking-wider">
                <Sliders className="w-3 h-3" />
                Top-K Chunks
              </label>
              <span className="text-xs font-mono font-bold text-blue-400 bg-blue-900/30 px-2 py-0.5 rounded">
                {topK}
              </span>
            </div>
            <input
              type="range"
              min={1}
              max={5}
              step={1}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              disabled={isLoading}
              className="w-full h-1.5 rounded-full appearance-none cursor-pointer accent-blue-500 bg-gray-700 disabled:opacity-50"
            />
            <div className="flex justify-between mt-1">
              {[1, 2, 3, 4, 5].map((n) => (
                <span key={n} className="text-[10px] text-gray-700 font-mono">
                  {n}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Submit button */}
        <button
          onClick={onSubmit}
          disabled={isLoading || !query.trim()}
          className="w-full flex items-center justify-center gap-2 py-2.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:bg-blue-600"
        >
          {isLoading ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              {status === 'retrieving' ? 'Retrieving context…' : 'Generating answer…'}
            </>
          ) : (
            <>
              <Send className="w-4 h-4" />
              Generate
            </>
          )}
        </button>
      </div>

      {/* Example query chips */}
      <div className="border-t border-gray-800 px-4 py-3">
        <p className="text-[10px] text-gray-600 uppercase tracking-wider mb-2 font-medium">
          Example queries
        </p>
        <div className="flex gap-2 overflow-x-auto pb-1 scrollbar-thin">
          {EXAMPLE_QUERIES.map((q, i) => (
            <button
              key={i}
              onClick={() => handleChipClick(q)}
              disabled={isLoading}
              className="flex-shrink-0 px-3 py-1.5 rounded-full text-xs text-gray-400 border border-gray-700 hover:border-blue-500/50 hover:text-blue-300 hover:bg-blue-900/20 disabled:opacity-40 disabled:cursor-not-allowed whitespace-nowrap"
            >
              {q.length > 40 ? q.slice(0, 38) + '…' : q}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
