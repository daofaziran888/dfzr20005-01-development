import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, SchedulePayload, WaitlistBoard } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

export async function loadWaitlistBoard(date: string): Promise<WaitlistBoard> {
  const query = new URLSearchParams({ date }).toString()
  const response = await request(`/api/migration_waitlist/board?${query}`)
  if (!response.ok) throw new Error('转场候补视图读取失败')
  return await response.json()
}

export async function scheduleWithWaitlist(payload: SchedulePayload): Promise<ActionResult> {
  const response = await request('/api/migration_waitlist/schedule', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function createWaitlistReceipt(
  values: Record<string, string | number>,
): Promise<ActionResult> {
  const response = await request('/api/migration_waitlist', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}
