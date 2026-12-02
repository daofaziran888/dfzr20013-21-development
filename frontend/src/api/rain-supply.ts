import { request } from './client'
import type {
  ActionResult,
  FulfillableRow,
  MaterialNeed,
  RainMaterialRow,
  RainSearchResult,
  RainSummaryGroup,
} from '@/data/types'

async function readJson<T>(response: Response): Promise<T> {
  return (await response.json()) as T
}

// ---- 应急预案：雨天防护物资检索入口 --------------------------------------

export async function searchRainMaterials(filters: {
  material_name?: string
  rainfall?: string
  spec?: string
  immediate_only?: boolean
}): Promise<RainSearchResult> {
  const query = new URLSearchParams()
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined && value !== '' && value !== null) query.set(key, String(value))
  })
  if (filters.immediate_only === false) query.set('immediate_only', 'false')
  const response = await request(`/api/emergency/rain-materials/search?${query}`)
  if (!response.ok) throw new Error('雨天防护物资检索失败')
  return readJson<RainSearchResult>(response)
}

export async function loadRainSummary(): Promise<{ items: RainSummaryGroup[] }> {
  const response = await request('/api/emergency/rain-materials/summary')
  if (!response.ok) throw new Error('雨天物资库存汇总读取失败')
  return readJson(response)
}

export async function loadFulfillable(team?: string): Promise<{ items: FulfillableRow[] }> {
  const query = new URLSearchParams()
  if (team) query.set('team', team)
  const response = await request(`/api/emergency/requisitions/fulfillable?${query}`)
  if (!response.ok) throw new Error('可兑现领用检索失败')
  return readJson(response)
}

// ---- 布置工程：领用确认与实际出库 ----------------------------------------

export async function createRequisition(values: {
  预案编号: string
  领用队伍: string
  使用时段: string
  用途说明?: string
  需求明细: MaterialNeed[]
}): Promise<ActionResult> {
  const response = await request('/api/decoration/requisitions', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return readJson(response)
}

async function postRequisitionAction(
  id: number,
  path: string,
  payload: Record<string, unknown> = {},
): Promise<ActionResult> {
  const response = await request(`/api/decoration/requisitions/${id}/${path}`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return readJson(response)
}

export const issueRequisition = (id: number) => postRequisitionAction(id, 'issue')
export const partialRequisition = (id: number) => postRequisitionAction(id, 'partial')
export const reportDamage = (id: number, materialCodes: string[]) =>
  postRequisitionAction(id, 'damage', { material_codes: materialCodes })
export const rejectInspection = (id: number, materialCodes: string[]) =>
  postRequisitionAction(id, 'reject', { material_codes: materialCodes })
export const receiveBackorder = (id: number, materialCodes: string[]) =>
  postRequisitionAction(id, 'receive', { material_codes: materialCodes })
