import { useState, useCallback, useRef } from 'react'
import { History } from 'lucide-react'

import Header from './components/Header.jsx'
import StatsBar from './components/StatsBar.jsx'
import QueryPanel from './components/QueryPanel.jsx'
import ChunkCard from './components/ChunkCard.jsx'
import ResultCard from './components/ResultCard.jsx'
import HistoryPanel, { useHistory } from './components/HistoryPanel.jsx'

// ---------------------------------------------------------------------------
// SSE parser
// ---------------------------------------------------------------------------
// SSE frames are separated by '\n\n'.  Each frame has:
//   event: <name>\n
//   data: <json>\n
function parseSSEChunk(text) {
  const events = []
  const frames = text.split('\n\n')
  for (const frame of frames) {
    if (!frame.trim()) continue
    const lines = frame.split('\n')
    let eventName = 'message'
    let dataStr = ''
    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice('event:'.length).trim()
      } else if (line.startsWith('data:')) {
        dataStr = line.slice('data:'.length).trim()
      }
    }
    if (dataStr) {
      try {
        events.push({ event: eventName, data: JSON.parse(dataStr) })
      } catch {
        // Malformed JSON — skip frame
      }
    }
  }
  return events
}

// ---------------------------------------------------------------------------
// App
// ---------------------------------------------------------------------------
export default function App() {
  // Query form state
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState('rag')
  const [topK, setTopK] = useState(3)

  // Result state
  const [chunks, setChunks] = useState([])
  const [ragAnswer, setRagAnswer] = useState('')
  const [baselineAnswer, setBaselineAnswer] = useState('')
  const [status, setStatus] = useState('idle') // idle | retrieving | generating | done | error
  const [errorMsg, setErrorMsg] = useState(null)
  const [ragStreaming, setRagStreaming] = useState(false)
  const [baselineStreaming, setBaselineStreaming] = useState(false)
  const [activeMode, setActiveMode] = useState('rag') // the mode that was submitted

  // History
  const { history, addEntry, clearHistory } = useHistory()
  const [historyOpen, setHistoryOpen] = useState(false)

  // Abort controller ref so we can cancel in-flight requests
  const abortRef = useRef(null)

  // ---------------------------------------------------------------------------
  // Submit handler
  // ---------------------------------------------------------------------------
  const handleSubmit = useCallback(async () => {
    if (!query.trim() || status === 'retrieving' || status === 'generating') return

    // Cancel any in-flight request
    if (abortRef.current) abortRef.current.abort()
    const controller = new AbortController()
    abortRef.current = controller

    // Reset state
    setChunks([])
    setRagAnswer('')
    setBaselineAnswer('')
    setErrorMsg(null)
    setRagStreaming(false)
    setBaselineStreaming(false)
    setActiveMode(mode)
    setStatus('retrieving')

    try {
      const response = await fetch('/api/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: query.trim(), mode, top_k: topK }),
        signal: controller.signal,
      })

      if (!response.ok) {
        const text = await response.text()
        throw new Error(`Backend error ${response.status}: ${text}`)
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      // Accumulators for full answers (used in done events for reconciliation)
      let fullRag = ''
      let fullBaseline = ''

      // eslint-disable-next-line no-constant-condition
      while (true) {
        const { value, done } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })

        // Frames are separated by '\n\n' — process only complete frames
        const lastDoubleLF = buffer.lastIndexOf('\n\n')
        if (lastDoubleLF === -1) continue

        const toProcess = buffer.slice(0, lastDoubleLF + 2)
        buffer = buffer.slice(lastDoubleLF + 2)

        const events = parseSSEChunk(toProcess)

        for (const { event, data } of events) {
          switch (event) {
            case 'status':
              // Status message — update UI label
              if (data.message?.includes('RAG') || data.message?.includes('Generating')) {
                setStatus('generating')
              }
              break

            case 'chunks':
              setChunks(data.chunks || [])
              break

            case 'rag_token':
              setRagStreaming(true)
              setRagAnswer((prev) => {
                const next = prev + (data.token || '')
                fullRag = next
                return next
              })
              break

            case 'rag_done':
              setRagStreaming(false)
              if (data.answer) {
                setRagAnswer(data.answer)
                fullRag = data.answer
              }
              break

            case 'baseline_token':
              setBaselineStreaming(true)
              setBaselineAnswer((prev) => {
                const next = prev + (data.token || '')
                fullBaseline = next
                return next
              })
              break

            case 'baseline_done':
              setBaselineStreaming(false)
              if (data.answer) {
                setBaselineAnswer(data.answer)
                fullBaseline = data.answer
              }
              break

            case 'error':
              setErrorMsg(data.message || 'Unknown error')
              setStatus('error')
              setRagStreaming(false)
              setBaselineStreaming(false)
              break

            case 'done':
              setStatus('done')
              setRagStreaming(false)
              setBaselineStreaming(false)
              // Persist to history
              addEntry({ question: query.trim(), mode })
              break

            default:
              break
          }
        }
      }
    } catch (err) {
      if (err.name === 'AbortError') return
      setErrorMsg(err.message || 'Request failed')
      setStatus('error')
      setRagStreaming(false)
      setBaselineStreaming(false)
    }
  }, [query, mode, topK, status, addEntry])

  // Re-run a history item
  const handleHistorySelect = useCallback(
    (item) => {
      setQuery(item.question)
      setMode(item.mode || 'rag')
      setHistoryOpen(false)
      // Delay slightly so state flushes before submission
      setTimeout(() => {
        setQuery(item.question)
      }, 0)
    },
    []
  )

  // Determine if we should show baseline panel
  const showRag = activeMode === 'rag' || activeMode === 'compare'
  const showBaseline = activeMode === 'baseline' || activeMode === 'compare'
  const hasResults =
    chunks.length > 0 ||
    ragAnswer ||
    baselineAnswer ||
    ragStreaming ||
    baselineStreaming ||
    status === 'error'

  return (
    <div className="min-h-screen flex flex-col bg-[#0a0e1a]">
      <Header />
      <StatsBar />

      {/* Main content */}
      <div className="flex flex-1 overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <div className="max-w-screen-2xl mx-auto px-4 sm:px-6 py-6">
            <div className="grid grid-cols-1 xl:grid-cols-[400px_1fr] gap-6 items-start">

              {/* LEFT: Query panel + retrieved chunks */}
              <div className="space-y-4">
                <QueryPanel
                  query={query}
                  setQuery={setQuery}
                  mode={mode}
                  setMode={setMode}
                  topK={topK}
                  setTopK={setTopK}
                  onSubmit={handleSubmit}
                  status={status}
                />

                {/* Retrieved chunks */}
                {chunks.length > 0 && (
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <h2 className="text-xs font-semibold text-gray-400 uppercase tracking-wider">
                        Retrieved Context
                      </h2>
                      <span className="text-xs text-gray-600">{chunks.length} chunks</span>
                    </div>
                    <div className="space-y-2">
                      {chunks.map((chunk, i) => (
                        <ChunkCard key={i} chunk={chunk} index={i} />
                      ))}
                    </div>
                  </div>
                )}

                {/* Skeleton while retrieving */}
                {status === 'retrieving' && chunks.length === 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">
                      Retrieving context…
                    </div>
                    {[...Array(topK)].map((_, i) => (
                      <div key={i} className="rounded-lg border border-gray-800 bg-[#111827] p-3 space-y-2 animate-pulse">
                        <div className="flex gap-2">
                          <div className="h-4 w-12 rounded bg-gray-800" />
                          <div className="h-4 w-24 rounded bg-gray-800" />
                        </div>
                        <div className="h-3 w-full rounded bg-gray-800" />
                        <div className="h-3 w-4/5 rounded bg-gray-800" />
                        <div className="h-3 w-3/5 rounded bg-gray-800" />
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* RIGHT: Result cards + history toggle */}
              <div className="space-y-4">
                {/* History toggle button */}
                <div className="flex justify-end">
                  <button
                    onClick={() => setHistoryOpen((o) => !o)}
                    className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                      historyOpen
                        ? 'bg-blue-600/20 border-blue-500/50 text-blue-300'
                        : 'border-gray-700 text-gray-400 hover:border-gray-600 hover:text-gray-300'
                    }`}
                  >
                    <History className="w-3.5 h-3.5" />
                    History {history.length > 0 && `(${history.length})`}
                  </button>
                </div>

                {/* Error state */}
                {status === 'error' && errorMsg && (
                  <div className="rounded-lg border border-red-500/30 bg-red-900/10 px-4 py-3">
                    <p className="text-sm text-red-400 font-medium">Error</p>
                    <p className="text-xs text-red-300 mt-1">{errorMsg}</p>
                    {errorMsg.toLowerCase().includes('ollama') && (
                      <p className="text-xs text-gray-500 mt-2">
                        Make sure Ollama is running:{' '}
                        <code className="font-mono bg-gray-800 px-1 rounded">ollama serve</code>
                      </p>
                    )}
                  </div>
                )}

                {/* Idle / empty state */}
                {!hasResults && status === 'idle' && (
                  <div className="flex flex-col items-center justify-center py-20 text-center">
                    <div className="w-16 h-16 rounded-2xl bg-blue-600/10 border border-blue-500/20 flex items-center justify-center mb-4">
                      <svg
                        className="w-8 h-8 text-blue-500/50"
                        fill="none"
                        viewBox="0 0 24 24"
                        stroke="currentColor"
                        strokeWidth={1.5}
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          d="M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4z"
                        />
                      </svg>
                    </div>
                    <p className="text-gray-500 text-sm font-medium">Ready to assist</p>
                    <p className="text-gray-700 text-xs mt-1 max-w-xs">
                      Enter a cybersecurity incident question on the left and click Generate to get
                      AI-powered incident response guidance.
                    </p>
                  </div>
                )}

                {/* RAG result */}
                {(showRag && (ragAnswer || ragStreaming || (status !== 'idle' && activeMode !== 'baseline'))) && (
                  <ResultCard
                    title="RAG Guidelines"
                    answer={ragAnswer}
                    isStreaming={ragStreaming}
                    variant="rag"
                    error={status === 'error' && !ragAnswer ? errorMsg : null}
                  />
                )}

                {/* Baseline result */}
                {(showBaseline && (baselineAnswer || baselineStreaming || (status !== 'idle' && activeMode !== 'rag'))) && (
                  <ResultCard
                    title="Baseline Guidelines"
                    answer={baselineAnswer}
                    isStreaming={baselineStreaming}
                    variant="baseline"
                    error={status === 'error' && !baselineAnswer ? errorMsg : null}
                  />
                )}
              </div>
            </div>
          </div>
        </main>

        {/* History side panel */}
        {historyOpen && (
          <HistoryPanel
            history={history}
            onSelect={handleHistorySelect}
            onClear={clearHistory}
            isOpen={historyOpen}
            onClose={() => setHistoryOpen(false)}
          />
        )}
      </div>
    </div>
  )
}
