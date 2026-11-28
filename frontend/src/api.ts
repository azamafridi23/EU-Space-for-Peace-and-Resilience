import type {
  AgentStatusResponse,
  CheckinResponse,
  CitizenStatusRequest,
  CitizenStatusResponse,
  DispatchRequest,
  DispatchResponse,
  ExecutePlanResponse,
  HealthResponse,
  IncidentDecisionResponse,
  PlanResponse,
  ResetResponse,
  ScanResponse,
  SectorResponse,
  StepDecisionRequest,
  StepDecisionResponse,
  VerifyResponse,
} from './types'

export class ApiError extends Error {
  readonly status: number
  readonly detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch (err) {
    const msg = err instanceof Error ? err.message : 'Network request failed'
    throw new ApiError(0, `Backend unreachable: ${msg}`)
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status} ${response.statusText}`
    try {
      const body = (await response.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') {
        detail = body.detail
      } else if (body.detail != null) {
        detail = JSON.stringify(body.detail)
      }
    } catch {
      // Keep status fallback when error body is not JSON
    }
    throw new ApiError(response.status, detail)
  }

  return (await response.json()) as T
}

export function getHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health')
}

export function getKhersonSector(): Promise<SectorResponse> {
  return requestJson<SectorResponse>('/api/sector/kherson')
}

export function postScan(): Promise<ScanResponse> {
  return requestJson<ScanResponse>('/api/scan', { method: 'POST' })
}

export function postCheckin(): Promise<CheckinResponse> {
  return requestJson<CheckinResponse>('/api/checkin', { method: 'POST' })
}

export function postCitizenStatus(
  req: CitizenStatusRequest,
): Promise<CitizenStatusResponse> {
  return requestJson<CitizenStatusResponse>('/api/citizen-status', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(req),
  })
}

export function postDispatch(personId: string): Promise<DispatchResponse> {
  const payload: DispatchRequest = { person_id: personId }
  return requestJson<DispatchResponse>('/api/dispatch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function postReset(): Promise<ResetResponse> {
  return requestJson<ResetResponse>('/api/reset', { method: 'POST' })
}

export function getAgentsStatus(): Promise<AgentStatusResponse> {
  return requestJson<AgentStatusResponse>('/api/agents/status')
}

export function postAgentsVerify(): Promise<VerifyResponse> {
  return requestJson<VerifyResponse>('/api/agents/verify', { method: 'POST' })
}

export function postIncidentDecision(
  alertId: string,
  decision: 'approve' | 'dismiss',
): Promise<IncidentDecisionResponse> {
  return requestJson<IncidentDecisionResponse>(
    `/api/agents/incidents/${encodeURIComponent(alertId)}/decision`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision }),
    },
  )
}

export function postAgentsPlan(): Promise<PlanResponse> {
  return requestJson<PlanResponse>('/api/agents/plan', { method: 'POST' })
}

export function postPlanStepDecision(
  stepId: string,
  payload: StepDecisionRequest,
): Promise<StepDecisionResponse> {
  return requestJson<StepDecisionResponse>(
    `/api/agents/plan/steps/${encodeURIComponent(stepId)}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    },
  )
}

export function postPlanExecute(): Promise<ExecutePlanResponse> {
  return requestJson<ExecutePlanResponse>('/api/agents/plan/execute', {
    method: 'POST',
  })
}
