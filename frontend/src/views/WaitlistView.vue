<template>
  <section class="page" data-module="migration_waitlist">
    <header class="page-head">
      <div>
        <h2>转场候补</h2>
        <p class="page-desc">
          汇总当天可预约花窗，按具体蜂场展示余下的车次；只把指定蜂场已确认、且花期覆盖计划转运日期的花窗算进候补。
          带着候补回执办理排定转场，最后一个车次最多被一张待发计划占用。
        </p>
      </div>
      <div class="page-actions">
        <label class="filter-item">
          <span>计划转运日期</span>
          <input v-model="queryDate" data-testid="board-date" type="date" @change="reload" />
        </label>
        <button class="btn" data-testid="board-refresh" type="button" @click="reload">刷新候补</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">花窗总数</span>
        <strong class="stat-value">{{ board?.total_windows ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">当天可预约花窗</span>
        <strong class="stat-value">{{ board?.bookable_windows ?? 0 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">有效候补回执</span>
        <strong class="stat-value">{{ board?.waitlist_receipts.length ?? 0 }}</strong>
      </article>
    </div>

    <p v-if="errorMessage" class="error-text" data-testid="board-error">{{ errorMessage }}</p>

    <div v-for="group in board?.groups ?? []" :key="group.apiary_id" class="apiary-group" data-testid="apiary-group">
      <h3 class="group-title">
        蜂场 {{ group.apiary_id }} · {{ group.apiary_name }}
      </h3>
      <table class="data-table">
        <thead>
          <tr>
            <th>花窗</th>
            <th>蜜源植物</th>
            <th>班次</th>
            <th>花期（开花始日 ~ 盛花日期）</th>
            <th>车次容量</th>
            <th>已占用</th>
            <th>余下车次</th>
            <th>候补回执</th>
            <th>可预约</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="window in group.windows"
            :key="window.window_id"
            :data-testid="`window-${window.window_id}`"
            :data-bookable="String(window.bookable)"
          >
            <td>#{{ window.window_id }}（{{ window.status }}）</td>
            <td>{{ window.蜜源植物 }}</td>
            <td>{{ window.班次 }}</td>
            <td>{{ window.开花始日 }} ~ {{ window.盛花日期 }}</td>
            <td>{{ window.车次容量 }}</td>
            <td>
              待发 {{ window.pending_plans.length }} / 已发车 {{ window.departed_plans.length }}
            </td>
            <td>
              <strong :class="window.remaining === 0 ? 'slot-full' : 'slot-free'" data-testid="remaining">
                {{ window.remaining }}
              </strong>
            </td>
            <td>{{ window.waitlist.length }} 张</td>
            <td>
              <span v-if="window.bookable" class="tag tag-ok">可预约</span>
              <span v-else class="tag tag-no" :title="window.reason">不可预约</span>
              <p v-if="!window.bookable" class="cell-note">{{ window.reason }}</p>
            </td>
            <td class="row-actions">
              <button
                class="link"
                type="button"
                :disabled="!window.bookable || window.remaining === 0"
                :data-testid="`schedule-${window.window_id}`"
                @click="openSchedule(window)"
              >
                带候补排定转场
              </button>
              <button
                class="link"
                type="button"
                :disabled="!window.bookable"
                :data-testid="`receipt-${window.window_id}`"
                @click="openReceipt(window)"
              >
                登记候补回执
              </button>
            </td>
          </tr>
        </tbody>
      </table>

      <div v-if="windowWaitlist(group).length" class="receipt-list">
        <h4>本场候补回执与排车工单</h4>
        <table class="data-table">
          <thead>
            <tr>
              <th>回执</th>
              <th>花窗</th>
              <th>蜂群</th>
              <th>计划转运日期</th>
              <th>负责人</th>
              <th>回执状态</th>
              <th>占用车次的转场工单</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in windowWaitlist(group)" :key="String(row.id)" :data-testid="`receipt-row-${row.id}`">
              <td>#{{ row.id }}（{{ row.登记编号 }}）</td>
              <td>#{{ row.关联花窗 }}</td>
              <td>{{ row.关联蜂群 }}</td>
              <td>{{ row.计划转运日期 }}</td>
              <td>{{ row.负责人 }}</td>
              <td>{{ row.status }}</td>
              <td>{{ row.关联转场计划 ? `#${row.关联转场计划}` : '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 带候补排定转场 -->
    <div v-if="scheduleTarget" class="modal-backdrop" data-testid="schedule-modal">
      <form class="modal" @submit.prevent="submitSchedule">
        <h3>带候补排定转场 · 花窗 #{{ scheduleTarget.window_id }}</h3>
        <p class="cell-note">
          {{ scheduleTarget.apiary_name }} · {{ scheduleTarget.蜜源植物 }} · {{ scheduleTarget.班次 }}
          ｜余下车次 {{ scheduleTarget.remaining }} / {{ scheduleTarget.车次容量 }}
        </p>
        <label class="create-field">
          <span>候补回执 ID（可留空，表示直接选窗排定）</span>
          <input v-model="scheduleForm.receipt_id" data-testid="schedule-receipt" placeholder="例如 1" />
        </label>
        <label class="create-field">
          <span>蜂群 ID</span>
          <input v-model="scheduleForm.colony_id" data-testid="schedule-colony" required />
        </label>
        <label class="create-field">
          <span>计划转运日期</span>
          <input v-model="scheduleForm.plan_date" data-testid="schedule-date" type="date" required />
        </label>
        <label class="create-field">
          <span>班次</span>
          <input v-model="scheduleForm.shift" data-testid="schedule-shift" />
        </label>
        <label class="create-field">
          <span>运输车辆</span>
          <input v-model="scheduleForm.transport" data-testid="schedule-transport" />
        </label>
        <label class="create-field">
          <span>负责人</span>
          <input v-model="scheduleForm.operator" data-testid="schedule-operator" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="scheduleTarget = null">取消</button>
          <button class="btn primary" data-testid="schedule-submit" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认排定转场' }}
          </button>
        </div>
        <p v-if="formMessage" class="error-text" data-testid="schedule-message">{{ formMessage }}</p>
      </form>
    </div>

    <!-- 登记候补回执 -->
    <div v-if="receiptTarget" class="modal-backdrop" data-testid="receipt-modal">
      <form class="modal" @submit.prevent="submitReceipt">
        <h3>登记候补回执 · 花窗 #{{ receiptTarget.window_id }}</h3>
        <label class="create-field">
          <span>蜂群 ID</span>
          <input v-model="receiptForm.关联蜂群" data-testid="receipt-colony" required />
        </label>
        <label class="create-field">
          <span>计划转运日期</span>
          <input v-model="receiptForm.计划转运日期" data-testid="receipt-date" type="date" required />
        </label>
        <label class="create-field">
          <span>负责人</span>
          <input v-model="receiptForm.负责人" data-testid="receipt-operator" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="receiptTarget = null">取消</button>
          <button class="btn primary" data-testid="receipt-submit" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认登记回执' }}
          </button>
        </div>
        <p v-if="formMessage" class="error-text" data-testid="receipt-message">{{ formMessage }}</p>
      </form>
    </div>

    <footer class="page-foot">
      <span>数据日期 {{ board?.date ?? queryDate }}｜共 {{ board?.total_windows ?? 0 }} 个花窗</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  createWaitlistReceipt,
  loadWaitlistBoard,
  scheduleWithWaitlist,
} from '@/api/backend-service'
import type { ActionResult, WaitlistBoard, WaitlistWindow } from '@/data/types'

function isoToday(): string {
  return new Date().toISOString().slice(0, 10)
}

const queryDate = ref(isoToday())
const board = ref<WaitlistBoard | null>(null)
const errorMessage = ref('')
const submitting = ref(false)
const formMessage = ref('')

const scheduleTarget = ref<WaitlistWindow | null>(null)
const scheduleForm = ref({
  receipt_id: '',
  colony_id: '',
  plan_date: isoToday(),
  shift: '',
  transport: '',
  operator: '',
})
const receiptTarget = ref<WaitlistWindow | null>(null)
const receiptForm = ref<{ 关联蜂群: string; 计划转运日期: string; 负责人: string }>({
  关联蜂群: '',
  计划转运日期: isoToday(),
  负责人: '',
})

function windowWaitlist(group: { windows: WaitlistWindow[] }): WaitlistBoard['waitlist_receipts'] {
  const ids = new Set(group.windows.map((window) => window.window_id))
  return (board.value?.waitlist_receipts ?? []).filter((row) => ids.has(Number(row.关联花窗)))
}

async function reload() {
  errorMessage.value = ''
  try {
    board.value = await loadWaitlistBoard(queryDate.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '候补视图读取失败'
  }
}

function openSchedule(window: WaitlistWindow) {
  formMessage.value = ''
  scheduleTarget.value = window
  scheduleForm.value = {
    receipt_id: '',
    colony_id: '',
    plan_date: queryDate.value,
    shift: window.班次,
    transport: '',
    operator: '',
  }
}

function openReceipt(window: WaitlistWindow) {
  formMessage.value = ''
  receiptTarget.value = window
  receiptForm.value = { 关联蜂群: '', 计划转运日期: queryDate.value, 负责人: '' }
}

async function submitSchedule() {
  if (!scheduleTarget.value) return
  submitting.value = true
  formMessage.value = ''
  try {
    const receiptText = scheduleForm.value.receipt_id.trim()
    const payload = {
      receipt_id: receiptText ? Number(receiptText) : null,
      window_id: scheduleTarget.value.window_id,
      colony_id: Number(scheduleForm.value.colony_id),
      plan_date: scheduleForm.value.plan_date,
      shift: scheduleForm.value.shift,
      transport: scheduleForm.value.transport,
      operator: scheduleForm.value.operator,
    }
    const result: ActionResult = await scheduleWithWaitlist(payload)
    if (!result.ok) {
      formMessage.value = result.message
      return
    }
    scheduleTarget.value = null
    await reload()
  } catch (error) {
    formMessage.value = error instanceof Error ? error.message : '排定转场失败'
  } finally {
    submitting.value = false
  }
}

async function submitReceipt() {
  if (!receiptTarget.value) return
  submitting.value = true
  formMessage.value = ''
  try {
    const target = receiptTarget.value
    const result = await createWaitlistReceipt({
      关联花窗: target.window_id,
      关联蜂群: Number(receiptForm.value.关联蜂群),
      计划转运日期: receiptForm.value.计划转运日期,
      目标蜜源: target.蜜源植物,
      班次: target.班次,
      负责人: receiptForm.value.负责人,
    })
    if (!result.ok) {
      formMessage.value = result.message
      return
    }
    receiptTarget.value = null
    await reload()
  } catch (error) {
    formMessage.value = error instanceof Error ? error.message : '登记候补回执失败'
  } finally {
    submitting.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.apiary-group {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  margin-bottom: 16px;
}
.group-title {
  margin: 0 0 10px;
  font-size: 15px;
}
.receipt-list {
  margin-top: 12px;
}
.receipt-list h4 {
  margin: 8px 0;
  font-size: 13px;
  color: var(--muted);
}
.tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
}
.tag-ok {
  background: #e6f7ec;
  color: #157f3b;
}
.tag-no {
  background: #fdecec;
  color: #b42318;
}
.slot-free {
  color: #157f3b;
}
.slot-full {
  color: #b42318;
}
.cell-note {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--muted);
}
.link:disabled {
  color: #aab2bd;
  cursor: not-allowed;
}
</style>
