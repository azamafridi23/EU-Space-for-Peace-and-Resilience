import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Layer,
  Map,
  Marker,
  NavigationControl,
  Popup,
  Source,
} from 'react-map-gl/maplibre'
import type { MapLayerMouseEvent, MapRef } from 'react-map-gl/maplibre'
import { setWorkerUrl } from 'maplibre-gl'
import type {
  GeoJSONSourceSpecification,
  Map as MapLibreMap,
  StyleSpecification,
} from 'maplibre-gl'
// MapLibre finds its worker relative to its own module URL. Vite pre-bundles MapLibre
// into node_modules/.vite/deps/ (no worker file there), and any JS that Vite serves from
// node_modules gets `/@vite/client` injected, which crashes inside a Web Worker. Without
// a worker, the basemap and every GeoJSON layer stay blank. vite.config.ts copies the
// self-contained worker into public/ unmodified; point MapLibre at that copy.
setWorkerUrl(`${import.meta.env.BASE_URL}maplibre-gl-worker.mjs`)
import {
  AlertTriangle,
  Ambulance,
  Eye,
  Flame,
  ShieldAlert,
  ShieldCheck,
  Ship,
  UserRound,
  Users,
} from 'lucide-react'
import {
  formatAlertSourceLabel,
  formatAlertVerdictLabel,
  formatApproxMinutes,
  formatChannelLabel,
  formatEvidenceLabel,
  formatFacilityType,
  formatResponderTypeLabel,
  formatSceneDate,
  formatSharePercent,
  formatTriageStatusLabel,
  KINEIS_TOOLTIP,
  T_IMPACT_TOOLTIP,
} from '../format'
import type {
  CheckinChannel,
  CheckinStatus,
  DispatchResponse,
  FacilityFeatureProperties,
  FacilityType,
  GeoJsonFeatureCollection,
  HazardEvidence,
  Metrics,
  PersonRecord,
  Responder,
  ResponderType,
  ScanResponse,
  SectorInfo,
  TriageStatus,
  VerifiedAlertItem,
} from '../types'
import { isUnlockedPerson } from '../types'
import { MapLegend } from './MapLegend'

const CARTO_DARK_STYLE =
  'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json'

const OFFLINE_FALLBACK_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [
    {
      id: 'offline-background',
      type: 'background',
      paint: {
        'background-color': '#090d16',
      },
    },
  ],
}

interface TacticalMapProps {
  sector: SectorInfo | null
  people: PersonRecord[]
  responders: Responder[]
  facilities: GeoJsonFeatureCollection<FacilityFeatureProperties> | null
  scanData: ScanResponse | null
  metrics: Metrics | null
  selectedPersonId: string | null
  selectedDispatch: DispatchResponse | undefined
  alerts: VerifiedAlertItem[]
  selectedAlertId: string | null
  s1Mode: 'after' | 'before'
  s1Opacity: number
  flyToSeq: number
  flyToAlertSeq: number
  /** True while the Supervisor is building a plan: approved incidents pulse on the map. */
  planningPulse?: boolean
  fitRoutesSeq: number
  resetSeq: number
  canOpenPhone: boolean
  onS1ModeChange: (mode: 'after' | 'before') => void
  onS1OpacityChange: (opacity: number) => void
  onSelectPerson: (personId: string) => void
  onSelectAlert: (alertId: string) => void
  onOpenPhone: (personId: string) => void
}

type MapPopupState =
  | {
      kind: 'person'
      lon: number
      lat: number
      personId: string
      unlocked: boolean
      name: string
      triageStatus: TriageStatus | 'NOT_ASKED'
      checkinStatus: CheckinStatus
      checkinChannel: CheckinChannel
      signalLost: boolean
      accuracyM: number
    }
  | {
      kind: 'facility'
      lon: number
      lat: number
      name: string
      facilityType: FacilityType
    }
  | {
      kind: 'hazard'
      lon: number
      lat: number
      evidence: HazardEvidence
      tImpactMin: number
    }
  | {
      kind: 'responder'
      responder: Responder
    }
  | {
      kind: 'alert'
      alert: VerifiedAlertItem
    }

function ensureHatchPattern(map: MapLibreMap): void {
  if (map.hasImage('hatch')) return
  const size = 16
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  ctx.fillStyle = 'rgba(245, 158, 11, 0.14)'
  ctx.fillRect(0, 0, size, size)

  ctx.strokeStyle = 'rgba(251, 146, 60, 0.85)'
  ctx.lineWidth = 2
  ctx.beginPath()
  for (let offset = -size; offset <= size * 2; offset += 8) {
    ctx.moveTo(offset, size)
    ctx.lineTo(offset + size, 0)
  }
  ctx.stroke()

  const imageData = ctx.getImageData(0, 0, size, size)
  map.addImage('hatch', {
    width: size,
    height: size,
    data: imageData.data,
  })
}

function ResponderIcon({ type }: { type: ResponderType }) {
  switch (type) {
    case 'ambulance':
      return <Ambulance className="h-3.5 w-3.5" />
    case 'boat':
      return <Ship className="h-3.5 w-3.5" />
    case 'warden':
      return <UserRound className="h-3.5 w-3.5" />
    case 'ngo_team':
      return <Users className="h-3.5 w-3.5" />
  }
}

export function TacticalMap({
  sector,
  people,
  responders,
  facilities,
  scanData,
  metrics,
  selectedPersonId,
  selectedDispatch,
  alerts,
  selectedAlertId,
  s1Mode,
  s1Opacity,
  flyToSeq,
  flyToAlertSeq,
  planningPulse = false,
  fitRoutesSeq,
  resetSeq,
  canOpenPhone,
  onS1ModeChange,
  onS1OpacityChange,
  onSelectPerson,
  onSelectAlert,
  onOpenPhone,
}: TacticalMapProps) {
  const mapRef = useRef<MapRef | null>(null)
  const styleLoadedRef = useRef(false)
  const fittedInitialBboxRef = useRef(false)

  const [basemapOffline, setBasemapOffline] = useState(false)
  const [popupEntry, setPopupEntry] = useState<{
    resetSeq: number
    popup: MapPopupState
  } | null>(null)

  const popup =
    popupEntry && popupEntry.resetSeq === resetSeq ? popupEntry.popup : null

  const setPopup = useCallback(
    (next: MapPopupState | null) => {
      if (next === null) {
        setPopupEntry(null)
      } else {
        setPopupEntry({ resetSeq, popup: next })
      }
    },
    [resetSeq],
  )

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (!styleLoadedRef.current) {
        setBasemapOffline(true)
      }
    }, 5000)
    return () => window.clearTimeout(timer)
  }, [])

  const fitSectorBbox = useCallback(
    (duration: number) => {
      if (!sector || !mapRef.current) return
      const [west, south, east, north] = sector.bbox
      mapRef.current.fitBounds(
        [
          [west, south],
          [east, north],
        ],
        { padding: 32, duration },
      )
    },
    [sector],
  )

  useEffect(() => {
    if (sector && mapRef.current && !fittedInitialBboxRef.current) {
      fittedInitialBboxRef.current = true
      fitSectorBbox(0)
    }
  }, [sector, fitSectorBbox])

  useEffect(() => {
    if (resetSeq === 0) return
    fitSectorBbox(600)
  }, [resetSeq, fitSectorBbox])

  useEffect(() => {
    if (flyToSeq === 0 || !selectedPersonId || !mapRef.current) return
    const target = people.find((p) => p.person_id === selectedPersonId)
    if (!target) return
    mapRef.current.flyTo({
      center: [target.lon, target.lat],
      zoom: 15,
      duration: 900,
    })
  }, [flyToSeq, selectedPersonId, people])

  useEffect(() => {
    if (flyToAlertSeq === 0 || !selectedAlertId || !mapRef.current) return
    const targetAlert = alerts.find((a) => a.alert_id === selectedAlertId)
    if (!targetAlert) return
    mapRef.current.flyTo({
      center: [targetAlert.lon, targetAlert.lat],
      zoom: 14.4,
      duration: 850,
    })
  }, [flyToAlertSeq, selectedAlertId, alerts])

  useEffect(() => {
    if (fitRoutesSeq === 0 || !selectedDispatch || !mapRef.current) return
    const coords: Array<[number, number]> = []
    if (selectedDispatch.red_route) {
      coords.push(...selectedDispatch.red_route.geometry.coordinates)
    }
    if (selectedDispatch.green_route) {
      coords.push(...selectedDispatch.green_route.geometry.coordinates)
    }
    if (coords.length < 2) return

    let minLon = coords[0][0]
    let minLat = coords[0][1]
    let maxLon = coords[0][0]
    let maxLat = coords[0][1]
    for (const [lon, lat] of coords) {
      if (lon < minLon) minLon = lon
      if (lat < minLat) minLat = lat
      if (lon > maxLon) maxLon = lon
      if (lat > maxLat) maxLat = lat
    }

    mapRef.current.fitBounds(
      [
        [minLon, minLat],
        [maxLon, maxLat],
      ],
      { padding: 68, duration: 900, maxZoom: 15.5 },
    )
  }, [fitRoutesSeq, selectedDispatch])

  const handleMapLoad = useCallback(() => {
    styleLoadedRef.current = true
    const mapInstance = mapRef.current?.getMap()
    if (!mapInstance) return

    ensureHatchPattern(mapInstance)
    mapInstance.on('styleimagemissing', (ev: { id: string }) => {
      if (ev.id === 'hatch') {
        ensureHatchPattern(mapInstance)
      }
    })
    mapInstance.on('styledata', () => {
      ensureHatchPattern(mapInstance)
    })

    if (sector && !fittedInitialBboxRef.current) {
      fittedInitialBboxRef.current = true
      fitSectorBbox(0)
    }
  }, [sector, fitSectorBbox])

  const handleMapError = useCallback(() => {
    if (!styleLoadedRef.current) {
      setBasemapOffline(true)
    }
  }, [])

  const centerLat = useMemo(() => {
    if (!sector) return 46.63
    return (sector.bbox[1] + sector.bbox[3]) / 2
  }, [sector])

  const accuracyRadiusExpr = useMemo(() => {
    const pxPerMeterZ0 =
      1 / (156543.03 * Math.cos((centerLat * Math.PI) / 180))
    const pxPerMeterZ20 = Math.pow(2, 20) * pxPerMeterZ0
    return [
      'interpolate',
      ['exponential', 2],
      ['zoom'],
      0,
      ['*', ['get', 'position_accuracy_m'], pxPerMeterZ0],
      20,
      ['*', ['get', 'position_accuracy_m'], pxPerMeterZ20],
    ] as unknown as number
  }, [centerLat])

  const alertRadiusExpr = useMemo(() => {
    const pxPerMeterZ0 =
      1 / (156543.03 * Math.cos((centerLat * Math.PI) / 180))
    const pxPerMeterZ20 = Math.pow(2, 20) * pxPerMeterZ0
    return [
      'interpolate',
      ['exponential', 2],
      ['zoom'],
      0,
      ['*', ['get', 'radius_m'], pxPerMeterZ0],
      20,
      ['*', ['get', 'radius_m'], pxPerMeterZ20],
    ] as unknown as number
  }, [centerLat])

  const alertsGeoJson = useMemo<GeoJSONSourceSpecification['data']>(
    () => ({
      type: 'FeatureCollection',
      features: alerts.map((a) => ({
        type: 'Feature',
        geometry: {
          type: 'Point',
          coordinates: [a.lon, a.lat],
        },
        properties: {
          alert_id: a.alert_id,
          radius_m: a.radius_m,
          verdict: a.verdict,
          dismissed: a.decision === 'dismissed',
        },
      })),
    }),
    [alerts],
  )

  const peopleGeoJson = useMemo<GeoJSONSourceSpecification['data']>(
    () => ({
      type: 'FeatureCollection',
      features: people.map((p) => {
        const unlocked = isUnlockedPerson(p)
        return {
          type: 'Feature',
          geometry: {
            type: 'Point',
            coordinates: [p.lon, p.lat],
          },
          properties: {
            person_id: p.person_id,
            position_accuracy_m: p.position_accuracy_m,
            checkin_status: p.checkin_status,
            selected: p.person_id === selectedPersonId,
            unlocked,
            triage_status: unlocked ? p.triage_status : 'NOT_ASKED',
            name: unlocked ? p.name : '',
            checkin_channel: unlocked ? p.checkin_channel : 'none',
            signal_lost: unlocked ? p.signal_lost : false,
          },
        }
      }),
    }),
    [people, selectedPersonId],
  )

  const interactiveLayerIds = useMemo(() => {
    const ids: string[] = []
    if (scanData) {
      ids.push('hazard-radar-fill', 'hazard-terrain-fill')
    }
    if (facilities) {
      ids.push('facilities-circle')
    }
    if (people.length > 0) {
      ids.push('people-pins')
    }
    return ids
  }, [scanData, facilities, people.length])

  const handleMapClick = useCallback(
    (event: MapLayerMouseEvent) => {
      const features = event.features
      if (!features || features.length === 0) {
        setPopup(null)
        return
      }

      const personFeat = features.find((f) => f.layer.id === 'people-pins')
      if (personFeat && personFeat.properties) {
        const props = personFeat.properties as Record<string, unknown>
        const personId = String(props.person_id ?? '')
        const unlocked = Boolean(props.unlocked)
        const triageStatus = String(props.triage_status ?? 'NOT_ASKED') as
          | TriageStatus
          | 'NOT_ASKED'
        if (unlocked && triageStatus !== 'SAFE_CONFIRMED') {
          onSelectPerson(personId)
        }
        setPopup({
          kind: 'person',
          lon: event.lngLat.lng,
          lat: event.lngLat.lat,
          personId,
          unlocked,
          name: String(props.name ?? ''),
          triageStatus,
          checkinStatus: String(
            props.checkin_status ?? 'NOT_ASKED',
          ) as CheckinStatus,
          checkinChannel: String(
            props.checkin_channel ?? 'none',
          ) as CheckinChannel,
          signalLost: Boolean(props.signal_lost),
          accuracyM: Number(props.position_accuracy_m ?? 0),
        })
        return
      }

      const facilityFeat = features.find(
        (f) => f.layer.id === 'facilities-circle',
      )
      if (facilityFeat && facilityFeat.properties) {
        const props = facilityFeat.properties as Record<string, unknown>
        setPopup({
          kind: 'facility',
          lon: event.lngLat.lng,
          lat: event.lngLat.lat,
          name: String(props.name ?? 'Facility'),
          facilityType: String(props.type ?? 'hospital') as FacilityType,
        })
        return
      }

      const hazardFeat = features.find(
        (f) =>
          f.layer.id === 'hazard-radar-fill' ||
          f.layer.id === 'hazard-terrain-fill',
      )
      if (hazardFeat && hazardFeat.properties) {
        const props = hazardFeat.properties as Record<string, unknown>
        setPopup({
          kind: 'hazard',
          lon: event.lngLat.lng,
          lat: event.lngLat.lat,
          evidence: String(props.evidence ?? 'terrain') as HazardEvidence,
          tImpactMin: Number(props.t_impact_min ?? 0),
        })
      }
    },
    [onSelectPerson, setPopup],
  )

  return (
    <div className="relative flex-1 h-full min-w-0 bg-slate-950">
      <Map
        ref={mapRef}
        initialViewState={{
          longitude: 32.625,
          latitude: 46.63,
          zoom: 11.4,
        }}
        mapStyle={basemapOffline ? OFFLINE_FALLBACK_STYLE : CARTO_DARK_STYLE}
        interactiveLayerIds={interactiveLayerIds}
        onLoad={handleMapLoad}
        onError={handleMapError}
        onClick={handleMapClick}
        style={{ width: '100%', height: '100%' }}
      >
        <NavigationControl position="top-right" showCompass={false} />

        {/* 1. Sentinel-1 radar image overlay (bottom layer) */}
        {scanData && (
          <Source
            id="s1-overlay"
            type="image"
            url={
              s1Mode === 'after'
                ? scanData.overlays.after_url
                : scanData.overlays.before_url
            }
            coordinates={scanData.overlays.corners}
          >
            <Layer
              id="s1-overlay-layer"
              type="raster"
              paint={{
                'raster-opacity': s1Opacity,
                'raster-fade-duration': 0,
              }}
            />
          </Source>
        )}

        {/* 2. Hazard polygons: radar/both solid red, terrain hatched */}
        {scanData && (
          <Source
            id="hazard-source"
            type="geojson"
            data={
              scanData.hazard as unknown as GeoJSONSourceSpecification['data']
            }
          >
            <Layer
              id="hazard-radar-fill"
              type="fill"
              filter={[
                'in',
                ['get', 'evidence'],
                ['literal', ['radar', 'both']],
              ]}
              paint={{
                'fill-color': '#ef4444',
                'fill-opacity': 0.45,
              }}
            />
            <Layer
              id="hazard-terrain-fill"
              type="fill"
              filter={['==', ['get', 'evidence'], 'terrain']}
              paint={{
                'fill-pattern': 'hatch',
                'fill-opacity': 0.9,
              }}
            />
            <Layer
              id="hazard-outline"
              type="line"
              paint={{
                'line-color': [
                  'match',
                  ['get', 'evidence'],
                  'terrain',
                  '#fb923c',
                  '#f87171',
                ],
                'line-width': 1.15,
                'line-opacity': 0.85,
              }}
            />
          </Source>
        )}

        {/* 3. Blocked roads (casing + bright red line) */}
        {scanData && (
          <Source
            id="blocked-roads-source"
            type="geojson"
            data={
              scanData.blocked_roads as unknown as GeoJSONSourceSpecification['data']
            }
          >
            <Layer
              id="blocked-roads-casing"
              type="line"
              layout={{ 'line-cap': 'round', 'line-join': 'round' }}
              paint={{
                'line-color': '#450a0a',
                'line-width': 6,
                'line-opacity': 0.9,
              }}
            />
            <Layer
              id="blocked-roads-line"
              type="line"
              layout={{ 'line-cap': 'round', 'line-join': 'round' }}
              paint={{
                'line-color': '#ef4444',
                'line-width': 3,
              }}
            />
          </Source>
        )}

        {/* 4. Facilities */}
        {facilities && (
          <Source
            id="facilities-source"
            type="geojson"
            data={facilities as unknown as GeoJSONSourceSpecification['data']}
          >
            <Layer
              id="facilities-circle"
              type="circle"
              paint={{
                'circle-radius': 5,
                'circle-color': [
                  'match',
                  ['get', 'type'],
                  'school',
                  '#14b8a6',
                  '#3b82f6',
                ],
                'circle-stroke-color': '#0f172a',
                'circle-stroke-width': 1.5,
              }}
            />
          </Source>
        )}

        {/* 4b. Simulated alert radius circles (when verified alerts present) */}
        {alerts.length > 0 && (
          <Source id="alerts-radius-source" type="geojson" data={alertsGeoJson}>
            <Layer
              id="alerts-radius-circle"
              type="circle"
              paint={{
                'circle-radius': alertRadiusExpr,
                'circle-color': [
                  'match',
                  ['get', 'verdict'],
                  'CORROBORATED',
                  '#10b981',
                  'UNCONFIRMED',
                  '#f59e0b',
                  'CONTRADICTED',
                  '#ef4444',
                  '#94a3b8',
                ],
                'circle-opacity': [
                  'case',
                  ['==', ['get', 'dismissed'], true],
                  0.04,
                  0.12,
                ],
                'circle-stroke-color': [
                  'match',
                  ['get', 'verdict'],
                  'CORROBORATED',
                  '#34d399',
                  'UNCONFIRMED',
                  '#fbbf24',
                  'CONTRADICTED',
                  '#f87171',
                  '#94a3b8',
                ],
                'circle-stroke-width': 1.5,
                'circle-stroke-opacity': [
                  'case',
                  ['==', ['get', 'dismissed'], true],
                  0.25,
                  0.65,
                ],
              }}
            />
          </Source>
        )}

        {/* 5. Selected dispatch routes (red dashed + green solid) */}
        {selectedDispatch?.green_route && (
          <Source
            id="green-route-source"
            type="geojson"
            data={
              selectedDispatch.green_route as unknown as GeoJSONSourceSpecification['data']
            }
          >
            <Layer
              id="green-route-casing"
              type="line"
              layout={{ 'line-cap': 'round', 'line-join': 'round' }}
              paint={{
                'line-color': '#022c22',
                'line-width': 8,
                'line-opacity': 0.9,
              }}
            />
            <Layer
              id="green-route-line"
              type="line"
              layout={{ 'line-cap': 'round', 'line-join': 'round' }}
              paint={{
                'line-color': '#34d399',
                'line-width': 5,
              }}
            />
          </Source>
        )}

        {/* Red route drawn after green so the dashed line stays visible where they overlap */}
        {selectedDispatch?.red_route && (
          <Source
            id="red-route-source"
            type="geojson"
            data={
              selectedDispatch.red_route as unknown as GeoJSONSourceSpecification['data']
            }
          >
            <Layer
              id="red-route-casing"
              type="line"
              layout={{ 'line-cap': 'round', 'line-join': 'round' }}
              paint={{
                'line-color': '#4c0519',
                'line-width': 6.5,
                'line-opacity': 0.75,
              }}
            />
            <Layer
              id="red-route-line"
              type="line"
              layout={{ 'line-cap': 'round', 'line-join': 'round' }}
              paint={{
                'line-color': '#fb7185',
                'line-width': 4,
                'line-dasharray': [2, 2],
              }}
            />
          </Source>
        )}

        {/* 6. People: metric accuracy circle + selected halo + status pin */}
        {people.length > 0 && (
          <Source id="people-source" type="geojson" data={peopleGeoJson}>
            <Layer
              id="people-accuracy"
              type="circle"
              paint={{
                'circle-radius': accuracyRadiusExpr,
                'circle-color': '#38bdf8',
                'circle-opacity': 0.14,
                'circle-stroke-color': '#38bdf8',
                'circle-stroke-width': 1,
                'circle-stroke-opacity': 0.35,
              }}
            />
            <Layer
              id="people-selected-ring"
              type="circle"
              filter={['==', ['get', 'selected'], true]}
              paint={{
                'circle-radius': 11,
                'circle-color': 'rgba(255, 255, 255, 0.1)',
                'circle-stroke-color': '#ffffff',
                'circle-stroke-width': 2.5,
              }}
            />
            <Layer
              id="people-pins"
              type="circle"
              paint={{
                'circle-radius': [
                  'case',
                  ['==', ['get', 'triage_status'], 'UNREACHABLE_HIGH_PRIORITY'],
                  6.5,
                  5.5,
                ],
                'circle-color': [
                  'match',
                  ['get', 'triage_status'],
                  'UNREACHABLE_HIGH_PRIORITY',
                  '#ef4444',
                  'AT_RISK_REACHABLE',
                  '#f59e0b',
                  'SAFE_CONFIRMED',
                  '#10b981',
                  '#94a3b8',
                ],
                'circle-stroke-color': [
                  'case',
                  ['==', ['get', 'checkin_status'], 'NEED_HELP'],
                  '#ffffff',
                  '#0f172a',
                ],
                'circle-stroke-width': [
                  'case',
                  ['==', ['get', 'checkin_status'], 'NEED_HELP'],
                  2.5,
                  1.25,
                ],
              }}
            />
          </Source>
        )}

        {/* 7. Responder markers (top layer) */}
        {responders.map((r) => {
          const isAuth = r.osnma_status === 'AUTHENTICATED'
          const isDispatched = r.status === 'DISPATCHED'
          const authText = isAuth ? 'Authenticated' : 'Unverified'
          const kineisText = r.kineis_iot_online
            ? 'Kinéis IoT online'
            : 'Kinéis IoT offline'
          const tooltipText = `${r.unit_id} · ${formatResponderTypeLabel(r.type)} · OSNMA ${authText} · ${kineisText} · position ±${r.position_accuracy_m} m`

          return (
            <Marker
              key={r.unit_id}
              longitude={r.lon}
              latitude={r.lat}
              anchor="center"
              onClick={(e) => {
                e.originalEvent.stopPropagation()
                setPopup({ kind: 'responder', responder: r })
              }}
            >
              <button
                type="button"
                title={tooltipText}
                className={`relative flex items-center justify-center h-7 w-7 rounded-full border shadow-md transition-opacity cursor-pointer ${
                  isAuth
                    ? 'bg-slate-900 border-emerald-400 text-emerald-300'
                    : 'bg-slate-900 border-amber-400 text-amber-300'
                } ${isDispatched ? 'opacity-45' : 'opacity-100'}`}
              >
                <ResponderIcon type={r.type} />
                <span
                  className={`absolute -top-1.5 -right-1.5 rounded-full p-0.5 border ${
                    isAuth
                      ? 'bg-emerald-950 border-emerald-400 text-emerald-300'
                      : 'bg-amber-950 border-amber-400 text-amber-300'
                  }`}
                >
                  {isAuth ? (
                    <ShieldCheck className="h-2.5 w-2.5" />
                  ) : (
                    <ShieldAlert className="h-2.5 w-2.5" />
                  )}
                </span>
              </button>
            </Marker>
          )
        })}

        {/* 7b. Verified alert markers (coloured by verdict) */}
        {alerts.map((a) => {
          const isSel = selectedAlertId === a.alert_id
          const isDismissed = a.decision === 'dismissed'
          const toneCls =
            a.verdict === 'CORROBORATED'
              ? 'bg-emerald-950 border-emerald-400 text-emerald-200'
              : a.verdict === 'UNCONFIRMED'
                ? 'bg-amber-950 border-amber-400 text-amber-200'
                : a.verdict === 'CONTRADICTED'
                  ? 'bg-rose-950 border-rose-400 text-rose-200'
                  : 'bg-slate-900 border-slate-400 text-slate-200'

          return (
            <Marker
              key={a.alert_id}
              longitude={a.lon}
              latitude={a.lat}
              anchor="center"
              onClick={(e) => {
                e.originalEvent.stopPropagation()
                onSelectAlert(a.alert_id)
                setPopup({ kind: 'alert', alert: a })
              }}
            >
              {planningPulse && a.decision === 'approved' && (
                <span
                  aria-hidden="true"
                  className="pointer-events-none absolute -inset-3 rounded-full border-2 border-indigo-400 animate-ping"
                />
              )}
              <button
                type="button"
                title={`${a.alert_id} · ${formatAlertVerdictLabel(a.verdict)} (score ${a.credibility_score.toFixed(2)})`}
                className={`flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-bold shadow-md cursor-pointer transition-opacity ${toneCls} ${
                  isSel ? 'ring-2 ring-white' : ''
                } ${isDismissed ? 'opacity-45' : 'opacity-100'}`}
              >
                {a.hazard_type === 'fire' ? (
                  <Flame className="h-3 w-3 shrink-0" />
                ) : (
                  <AlertTriangle className="h-3 w-3 shrink-0" />
                )}
                <span>{a.alert_id}</span>
              </button>
            </Marker>
          )
        })}

        {/* Interactive Popup */}
        {popup && (
          <Popup
            longitude={
              popup.kind === 'responder'
                ? popup.responder.lon
                : popup.kind === 'alert'
                  ? popup.alert.lon
                  : popup.lon
            }
            latitude={
              popup.kind === 'responder'
                ? popup.responder.lat
                : popup.kind === 'alert'
                  ? popup.alert.lat
                  : popup.lat
            }
            anchor="bottom"
            offset={10}
            closeOnClick={false}
            onClose={() => setPopup(null)}
          >
            {popup.kind === 'person' && (
              <div className="text-xs space-y-1 pr-3">
                {!popup.unlocked ? (
                  <>
                    <div className="font-semibold text-slate-100">
                      Resident {popup.personId}
                    </div>
                    <div className="text-slate-400">
                      Identity locked (not asked) · position ±
                      {popup.accuracyM} m
                    </div>
                  </>
                ) : (
                  <>
                    <div className="font-semibold text-slate-100">
                      {popup.name}{' '}
                      <span className="text-slate-400 font-normal">
                        ({popup.personId})
                      </span>
                    </div>
                    {popup.triageStatus !== 'NOT_ASKED' && (
                      <div className="text-sky-300 font-medium">
                        {formatTriageStatusLabel(popup.triageStatus)}
                      </div>
                    )}
                    <div
                      className="text-slate-300"
                      title={
                        popup.checkinChannel === 'kineis'
                          ? KINEIS_TOOLTIP
                          : undefined
                      }
                    >
                      {popup.checkinStatus === 'NO_RESPONSE'
                        ? popup.signalLost
                          ? 'Signal lost: device no longer reachable, status unknown'
                          : 'No reply'
                        : `Replied ${formatChannelLabel(popup.checkinChannel)}`}
                    </div>
                    <div className="text-slate-400">
                      position ±{popup.accuracyM} m
                    </div>
                    {canOpenPhone && (
                      <button
                        type="button"
                        onClick={() => onOpenPhone(popup.personId)}
                        className="mt-1 inline-flex items-center gap-1 rounded border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300 hover:bg-sky-500/25 transition-colors"
                      >
                        📱 Open phone
                      </button>
                    )}
                  </>
                )}
              </div>
            )}

            {popup.kind === 'facility' && (
              <div className="text-xs space-y-0.5 pr-3">
                <div className="font-semibold text-slate-100">{popup.name}</div>
                <div className="text-sky-300">
                  {formatFacilityType(popup.facilityType)}
                </div>
                <div className="text-slate-400">status not verified</div>
              </div>
            )}

            {popup.kind === 'hazard' && (
              <div className="text-xs space-y-1 pr-3 max-w-[230px]">
                <div className="font-semibold text-slate-100">
                  {formatEvidenceLabel(popup.evidence)}
                </div>
                <div className="text-amber-300 font-medium">
                  {popup.tImpactMin <= 0
                    ? 'Flooded at scenario time'
                    : `Water arrives ${formatApproxMinutes(popup.tImpactMin, 'Flooded at scenario time')}`}
                </div>
                <div className="text-[11px] text-slate-400">
                  {T_IMPACT_TOOLTIP}
                </div>
              </div>
            )}

            {popup.kind === 'responder' && (
              <div className="text-xs space-y-1 pr-3">
                <div className="font-semibold text-slate-100">
                  {popup.responder.unit_id} ·{' '}
                  {formatResponderTypeLabel(popup.responder.type)}
                </div>
                <div
                  className={
                    popup.responder.osnma_status === 'AUTHENTICATED'
                      ? 'text-emerald-300 font-medium'
                      : 'text-amber-300 font-medium'
                  }
                >
                  OSNMA:{' '}
                  {popup.responder.osnma_status === 'AUTHENTICATED'
                    ? 'Authenticated'
                    : 'Unverified'}
                </div>
                <div className="text-slate-300">
                  {popup.responder.kineis_iot_online
                    ? 'Kinéis IoT online'
                    : 'Kinéis IoT offline'}
                </div>
                <div className="text-slate-400">
                  position ±{popup.responder.position_accuracy_m} m ·{' '}
                  {popup.responder.status}
                </div>
              </div>
            )}

            {popup.kind === 'alert' && (
              <div className="text-xs space-y-1 pr-3 max-w-[240px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-100">
                    {popup.alert.alert_id} ·{' '}
                    {formatAlertSourceLabel(popup.alert.source_type)}
                  </span>
                  <span className="font-semibold text-sky-300">
                    {formatAlertVerdictLabel(popup.alert.verdict)}
                  </span>
                </div>
                <div className="text-slate-200 leading-snug">
                  &ldquo;{popup.alert.text}&rdquo;
                </div>
                <div className="text-[11px] text-slate-400">
                  Credibility {popup.alert.credibility_score.toFixed(2)} ·
                  radius {popup.alert.radius_m} m · simulated alert
                </div>
              </div>
            )}
          </Popup>
        )}
      </Map>

      {/* Top-left floating overlays: basemap offline note + Sentinel-1 controls */}
      <div className="pointer-events-none absolute top-3 left-3 z-10 flex flex-col gap-2">
        {basemapOffline && (
          <div className="pointer-events-auto inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-slate-950/90 px-2.5 py-1 text-[11px] text-amber-300 shadow">
            Basemap offline · satellite &amp; vector layers active
          </div>
        )}

        {scanData && (
          <div className="pointer-events-auto rounded-md border border-slate-800 bg-slate-950/90 backdrop-blur p-2.5 text-xs text-slate-200 shadow-lg space-y-2 w-[275px]">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                <Eye className="h-3.5 w-3.5 text-sky-400" />
                Sentinel-1 radar (VV)
              </span>
              <span className="text-[11px] font-mono text-slate-400">
                {Math.round(s1Opacity * 100)}%
              </span>
            </div>

            <div className="grid grid-cols-2 gap-1">
              <button
                type="button"
                onClick={() => onS1ModeChange('before')}
                className={`rounded px-2 py-1 text-[11px] font-medium transition-colors ${
                  s1Mode === 'before'
                    ? 'bg-sky-500/25 text-sky-200 border border-sky-500/50'
                    : 'bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200'
                }`}
              >
                <div>Before</div>
                <div className="text-[10px] opacity-80">
                  {formatSceneDate(sector?.event.s1_before)}
                </div>
              </button>
              <button
                type="button"
                onClick={() => onS1ModeChange('after')}
                className={`rounded px-2 py-1 text-[11px] font-medium transition-colors ${
                  s1Mode === 'after'
                    ? 'bg-sky-500/25 text-sky-200 border border-sky-500/50'
                    : 'bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200'
                }`}
              >
                <div>After</div>
                <div className="text-[10px] opacity-80">
                  {formatSceneDate(sector?.event.s1_after)}
                </div>
              </button>
            </div>

            <label className="flex items-center gap-2 text-[11px] text-slate-400">
              <span>Opacity</span>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={s1Opacity}
                onChange={(e) => onS1OpacityChange(Number(e.target.value))}
                className="flex-1 accent-sky-400 cursor-pointer"
              />
            </label>
            <div className="text-[10px] italic text-slate-400">
              Replay note: 9 Jun radar pass was acquired after the 6 Jun 18:00
              scenario time.
            </div>
          </div>
        )}
      </div>

      {/* Bottom-left Map Legend */}
      <div
        className={`pointer-events-none absolute left-3 z-10 ${
          metrics ? 'bottom-11' : 'bottom-3'
        }`}
      >
        <MapLegend showAlerts={alerts.length > 0} />
      </div>

      {/* Bottom Status Bar (shown after scan) */}
      {metrics && (
        <div className="pointer-events-auto absolute bottom-0 inset-x-0 z-10 border-t border-slate-800 bg-slate-950/90 backdrop-blur px-4 py-1.5 flex flex-wrap items-center justify-between gap-4 text-xs text-slate-300">
          <div>
            Radar-confirmed{' '}
            <strong className="text-slate-100">
              {formatSharePercent(metrics.radar_confirmed_share)}%
            </strong>{' '}
            of hazard area
          </div>
          {metrics.reference_iou_city_bank !== null && (
            <div
              className="underline decoration-dotted cursor-help text-slate-300"
              title={`${metrics.reference_name} · 7 June ICEYE map; both-banks IoU ${metrics.reference_iou ?? '—'}`}
            >
              Agreement with UNOSAT (city bank, IoU){' '}
              <strong className="text-slate-100">
                {metrics.reference_iou_city_bank}
              </strong>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
