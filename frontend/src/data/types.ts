/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  extraEntry?: { path: string; label: string }
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type RainMaterialRow = EntryRow & {
  物资编号: string
  物资名称: string
  规格尺寸: string
  可承受雨量: string
  物资状态: string
  库存状态: string
  占用队伍: string
  关联领用单: string
  库位: string
  可立即领用?: boolean
  不可领用原因?: string
}

export type MaterialNeed = {
  物资名称: string
  规格尺寸: string
  可承受雨量: string
  需求数量: number
}

export type MaterialOut = {
  物资编号?: string
  物资名称: string
  规格尺寸: string
  数量: number
  结果: string
}

export type FulfillableRow = EntryRow & {
  登记编号: string
  预案编号: string
  领用队伍: string
  使用时段: string
  需求明细: MaterialNeed[]
  出库明细: MaterialOut[]
  待补明细: MaterialNeed[]
  缺少配件: string[]
  可兑现: boolean
  可立即出库: MaterialOut[]
  可部分领用: boolean
  缺口: string[]
  判定说明: string
  办理备注: string
}

export type RainSearchResult = {
  items: RainMaterialRow[]
  total: number
  filters: Record<string, string | boolean>
}

export type RainSummaryGroup = {
  物资名称: string
  规格尺寸: string
  可承受雨量: string
  库存总数: number
  可立即领用: number
  残损或无效: number
  在途待补: number
  被占用: number
}
