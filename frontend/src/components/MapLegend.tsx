import { useState } from 'react'
import { ShieldAlert, ShieldCheck } from 'lucide-react'

interface MapLegendProps {
  showAlerts?: boolean
}

export function MapLegend({ showAlerts = false }: MapLegendProps) {
  const [collapsed, setCollapsed] = useState(true) // collapsed by default so it doesn't cover the Ostriv flood area

  return (
    <div className="pointer-events-auto rounded-md border border-slate-800 bg-slate-950/90 backdrop-blur px-3 py-2 text-[11px] text-slate-300 shadow-lg max-w-[270px]">
      <div className="flex items-center justify-between gap-4">
        <span className="font-semibold uppercase tracking-wider text-slate-200">
          Map Legend
        </span>
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          className="text-[10px] text-slate-400 hover:text-slate-200"
        >
          {collapsed ? 'Show' : 'Hide'}
        </button>
      </div>

      {!collapsed && (
        <div className="mt-2 space-y-1.5">
          <div className="flex items-center gap-2">
            <span className="h-3 w-4 rounded-xs bg-red-500/65 border border-red-400 shrink-0" />
            <span>Confirmed (Sentinel-1 radar)</span>
          </div>
          <div className="flex items-center gap-2">
            <span
              className="h-3 w-4 rounded-xs border border-amber-400 shrink-0"
              style={{
                backgroundImage:
                  'repeating-linear-gradient(135deg, rgba(251,146,60,0.85) 0 2px, rgba(245,158,11,0.12) 2px 5px)',
              }}
            />
            <span>Predicted (elevation model)</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="h-1 w-4 rounded-full bg-red-500 ring-1 ring-red-950 shrink-0" />
            <span>Blocked road (flooded now)</span>
          </div>

          <div className="border-t border-slate-800/80 pt-1.5 space-y-1">
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-slate-400 shrink-0" />
              <span>Resident — not asked</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-red-500 shrink-0" />
              <span>Unreachable · high priority</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-400 shrink-0" />
              <span>At risk · reachable</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-500 shrink-0" />
              <span>Safe confirmed</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-400 ring-2 ring-white shrink-0" />
              <span>White ring = replied NEED HELP (circle = ±3–10 m fix)</span>
            </div>
          </div>

          <div className="border-t border-slate-800/80 pt-1.5 space-y-1">
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-blue-500 shrink-0" />
              <span>Hospital / clinic (status not verified)</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-teal-500 shrink-0" />
              <span>school (assumed shelter, not verified)</span>
            </div>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
              <span>Responder · OSNMA Authenticated</span>
            </div>
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-3.5 w-3.5 text-amber-400 shrink-0" />
              <span>Responder · OSNMA Unverified</span>
            </div>
          </div>

          <div className="border-t border-slate-800/80 pt-1.5 space-y-1">
            <div className="flex items-center gap-2">
              <span className="w-4 border-t-2 border-dashed border-rose-400 shrink-0" />
              <span>Normal GPS route (crosses flooded road)</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="h-1 w-4 rounded-full bg-emerald-400 shrink-0" />
              <span>Safe rescue route (to facility)</span>
            </div>
          </div>

          {showAlerts && (
            <div className="border-t border-slate-800/80 pt-1.5 space-y-1">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500 shrink-0" />
                <span>Simulated alert · Corroborated</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-sm bg-amber-400 shrink-0" />
                <span>Simulated alert · Unconfirmed</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-sm bg-rose-500 shrink-0" />
                <span>Simulated alert · Contradicted</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-sm bg-slate-400 shrink-0" />
                <span>Simulated alert · Out of scope</span>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
