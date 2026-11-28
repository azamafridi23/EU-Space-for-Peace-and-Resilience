import { useState } from 'react'
import { CheckCircle2, WifiOff, X } from 'lucide-react'
import {
  formatEwssAlert,
  formatReplySentLabel,
  KINEIS_TOOLTIP,
} from '../format'
import type {
  CitizenStatusRequest,
  CitizenStatusUpdateSummary,
  DispatchResponse,
  Person,
  ReplyChannel,
  SectorInfo,
} from '../types'

interface MobileDrawerProps {
  person: Person
  sector: SectorInfo | null
  busy: boolean
  hasBottomStatusBar: boolean
  dispatchResult: DispatchResponse | undefined
  lastUpdate: CitizenStatusUpdateSummary | null
  onSubmitStatus: (req: CitizenStatusRequest) => void
  onClose: () => void
}

function currentStatusLine(person: Person): {
  text: string
  toneClass: string
  isKineis: boolean
} {
  if (person.checkin_status === 'SAFE') {
    return {
      text: `Replied SAFE · ${formatReplySentLabel(person.checkin_channel)}`,
      toneClass: 'border-emerald-500/35 bg-emerald-950/35 text-emerald-200',
      isKineis: person.checkin_channel === 'kineis',
    }
  }
  if (person.checkin_status === 'NEED_HELP') {
    return {
      text: `Asked for help · ${formatReplySentLabel(person.checkin_channel)}`,
      toneClass: 'border-rose-500/40 bg-rose-950/40 text-rose-200',
      isKineis: person.checkin_channel === 'kineis',
    }
  }
  if (person.signal_lost) {
    return {
      text: 'Signal lost: device no longer reachable, status unknown',
      toneClass: 'border-slate-600 bg-slate-900 text-slate-200',
      isKineis: false,
    }
  }
  return {
    text: 'No reply yet (status unknown)',
    toneClass: 'border-amber-500/30 bg-slate-900/90 text-slate-300',
    isKineis: false,
  }
}

function formatResultLine(
  person: Person,
  lastUpdate: CitizenStatusUpdateSummary,
): string {
  if (lastUpdate.newRank !== null) {
    if (lastUpdate.previousRank !== null) {
      return `Now #${lastUpdate.newRank} in the rescue queue (was #${lastUpdate.previousRank})`
    }
    return `Now #${lastUpdate.newRank} in the rescue queue (was not in queue)`
  }
  if (!person.in_zone) {
    return 'Not in the rescue queue (outside the hazard area)'
  }
  if (lastUpdate.previousRank !== null) {
    return `Not in the rescue queue (confirmed safe · was #${lastUpdate.previousRank})`
  }
  return 'Not in the rescue queue (confirmed safe)'
}

export function MobileDrawer({
  person,
  sector,
  busy,
  hasBottomStatusBar,
  dispatchResult,
  lastUpdate,
  onSubmitStatus,
  onClose,
}: MobileDrawerProps) {
  const initialChannel: ReplyChannel =
    person.checkin_channel !== 'none' ? person.checkin_channel : 'cell_sms'
  const [selectedChannel, setSelectedChannel] =
    useState<ReplyChannel>(initialChannel)

  const ewssAlert = formatEwssAlert(sector)
  const statusInfo = currentStatusLine(person)
  const showUpdateLine =
    lastUpdate !== null && lastUpdate.personId === person.person_id

  const channelOptions: ReadonlyArray<{
    id: ReplyChannel
    label: string
    tooltip: string
  }> = [
    {
      id: 'cell_sms',
      label: 'SMS',
      tooltip: formatReplySentLabel('cell_sms'),
    },
    {
      id: 'kineis',
      label: 'Kinéis tracker',
      tooltip: KINEIS_TOOLTIP,
    },
    {
      id: 'warden',
      label: 'Local warden',
      tooltip: formatReplySentLabel('warden'),
    },
  ]

  return (
    <section
      aria-label="Simulated resident phone"
      className={`pointer-events-auto absolute right-3 ${
        hasBottomStatusBar ? 'bottom-11' : 'bottom-3'
      } z-20 w-[272px] max-h-[430px] rounded-[24px] border-2 border-slate-700 bg-slate-950/95 shadow-2xl backdrop-blur flex flex-col overflow-hidden`}
    >
      {/* Phone notch */}
      <div className="pt-2 pb-1 flex items-center justify-center shrink-0">
        <div className="h-1 w-14 rounded-full bg-slate-700" />
      </div>

      {/* Header strip */}
      <div className="border-b border-slate-800 px-3 pb-2 flex items-start justify-between gap-2 shrink-0">
        <div className="min-w-0">
          <div className="text-[9px] font-semibold uppercase tracking-wider text-amber-300">
            SIMULATED PHONE · SYNTHETIC RESIDENT
          </div>
          <div className="mt-0.5 text-xs font-semibold text-slate-100 truncate">
            {person.name}{' '}
            <span className="font-normal text-slate-400">
              · {person.age} y · {person.person_id}
            </span>
          </div>
          {dispatchResult?.unit_id && (
            <div className="mt-1 inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300">
              <CheckCircle2 className="h-3 w-3" />
              Unit {dispatchResult.unit_id} en route
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close simulated phone"
          className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100 shrink-0"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Scrollable phone screen body */}
      <div className="flex-1 overflow-y-auto px-3 py-2 space-y-2 text-[11px]">
        {/* 2. One-way Galileo EWSS alert bubble (no reply buttons inside) */}
        <div className="space-y-1">
          <div className="rounded-xl border border-amber-500/40 bg-amber-950/30 px-2.5 py-2 space-y-1 text-[10.5px] leading-snug text-amber-100">
            <div className="font-semibold text-amber-300">
              {ewssAlert.headline}
            </div>
            {ewssAlert.bodyLines.map((line) => (
              <p key={line} className="text-slate-200">
                {line}
              </p>
            ))}
            <div className="text-[10px] text-amber-200/80 pt-0.5">
              {ewssAlert.issuedLine}
            </div>
          </div>
          <div className="text-[10px] text-slate-400 px-0.5">
            Received via Galileo EWSS (one-way broadcast) · simulated
          </div>
        </div>

        {/* 3. Current status */}
        <div
          className={`rounded-lg border px-2.5 py-1.5 text-[10.5px] font-medium ${statusInfo.toneClass}`}
          title={statusInfo.isKineis ? KINEIS_TOOLTIP : undefined}
        >
          {statusInfo.text}
        </div>

        {/* 4. Reply controls over a return channel */}
        <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-2 space-y-2">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Reply over a return channel
          </div>

          <div className="grid grid-cols-3 gap-1">
            {channelOptions.map((opt) => {
              const active = selectedChannel === opt.id
              return (
                <button
                  key={opt.id}
                  type="button"
                  disabled={busy}
                  title={opt.tooltip}
                  onClick={() => setSelectedChannel(opt.id)}
                  className={`rounded px-1.5 py-1 text-[10px] font-medium transition-colors truncate ${
                    active
                      ? 'bg-sky-500/25 text-sky-200 border border-sky-500/50'
                      : 'bg-slate-950 text-slate-400 border border-slate-800 hover:text-slate-200'
                  } disabled:opacity-50`}
                >
                  {opt.label}
                </button>
              )
            })}
          </div>

          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                onSubmitStatus({
                  person_id: person.person_id,
                  status: 'SAFE',
                  channel: selectedChannel,
                })
              }
              className="rounded-md bg-emerald-600 px-2 py-1.5 text-[11px] font-semibold text-white hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
            >
              I&apos;m safe
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                onSubmitStatus({
                  person_id: person.person_id,
                  status: 'NEED_HELP',
                  channel: selectedChannel,
                })
              }
              className="rounded-md bg-rose-600 px-2 py-1.5 text-[11px] font-semibold text-white hover:bg-rose-500 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
            >
              I need help
            </button>
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={() =>
              onSubmitStatus({
                person_id: person.person_id,
                status: 'SIGNAL_LOST',
              })
            }
            className="w-full inline-flex items-center justify-center gap-1.5 rounded-md border border-slate-600 bg-slate-950 px-2 py-1 text-[10.5px] font-medium text-slate-300 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50 transition-colors"
          >
            <WifiOff className="h-3 w-3 text-slate-400" />
            Simulate: signal lost
          </button>
        </div>

        {/* 5. Result line after live re-score */}
        {showUpdateLine && lastUpdate && (
          <div className="rounded-md border border-sky-500/35 bg-sky-950/40 px-2.5 py-1.5 text-[10.5px] font-medium text-sky-200">
            {formatResultLine(person, lastUpdate)}
          </div>
        )}
      </div>
    </section>
  )
}
