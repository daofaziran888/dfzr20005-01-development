/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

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
  metrics: string[]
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
  entry?: EntryRow | null
}

export type WaitlistWindow = {
  window_id: number
  status: string
  apiary_id: number
  apiary_name: string
  蜜源植物: string
  计划日期: string
  班次: string
  floral_id: number
  开花始日: string
  盛花日期: string
  车次容量: number
  occupied: number
  remaining: number
  bookable: boolean
  reason: string
  pending_plans: EntryRow[]
  departed_plans: EntryRow[]
  waitlist: EntryRow[]
}

export type WaitlistBoard = {
  date: string
  total_windows: number
  bookable_windows: number
  groups: { apiary_id: number; apiary_name: string; windows: WaitlistWindow[] }[]
  waitlist_receipts: EntryRow[]
}

export type SchedulePayload = {
  receipt_id?: number | null
  window_id: number
  colony_id: number
  plan_date: string
  shift?: string
  transport?: string
  operator?: string
  remark?: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
