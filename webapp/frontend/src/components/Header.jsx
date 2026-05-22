import { useEffect, useState } from 'react'
import { Shield, Circle } from 'lucide-react'

export default function Header() {
  const [health, setHealth] = useState({ ollama: null, chromadb: null })
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchHealth = async () => {
      try {
        const res = await fetch('/api/health')
        if (res.ok) {
          const data = await res.json()
          setHealth({ ollama: data.ollama, chromadb: data.chromadb })
        } else {
          setHealth({ ollama: false, chromadb: false })
        }
      } catch {
        setHealth({ ollama: false, chromadb: false })
      } finally {
        setLoading(false)
      }
    }

    fetchHealth()
    // Re-check every 30 seconds
    const interval = setInterval(fetchHealth, 30000)
    return () => clearInterval(interval)
  }, [])

  const StatusDot = ({ label, ok }) => {
    const color = loading
      ? 'text-gray-500'
      : ok
      ? 'text-emerald-400'
      : 'text-red-400'
    const bg = loading
      ? 'bg-gray-500'
      : ok
      ? 'bg-emerald-400'
      : 'bg-red-400'

    return (
      <div className="flex items-center gap-1.5">
        <div className="relative flex items-center justify-center w-2.5 h-2.5">
          {!loading && ok && (
            <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-40 animate-ping" />
          )}
          <span className={`relative inline-flex rounded-full h-2 w-2 ${bg}`} />
        </div>
        <span className={`text-xs font-medium ${color}`}>{label}</span>
      </div>
    )
  }

  return (
    <header className="sticky top-0 z-50 border-b border-gray-800 bg-[#080b14]/95 backdrop-blur-sm">
      <div className="max-w-screen-2xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between">
        {/* Logo + title */}
        <div className="flex items-center gap-3">
          <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-blue-600/20 border border-blue-500/30">
            <Shield className="w-5 h-5 text-blue-400" />
          </div>
          <div>
            <h1 className="text-base font-bold text-white tracking-tight leading-none">
              CyberIR RAG
            </h1>
            <p className="text-[10px] text-gray-500 leading-none mt-0.5 tracking-wide">
              Incident Response Knowledge Assistant
            </p>
          </div>
        </div>

        {/* Health status */}
        <div className="flex items-center gap-4">
          <StatusDot label="Ollama" ok={health.ollama} />
          <div className="w-px h-3 bg-gray-700" />
          <StatusDot label="ChromaDB" ok={health.chromadb} />
        </div>
      </div>
    </header>
  )
}
