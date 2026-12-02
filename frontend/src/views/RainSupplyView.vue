<template>
  <section class="page rain-supply" data-testid="rain-supply">
    <header class="page-head">
      <div>
        <h2>雨天防护物资 · 可兑现领用检索</h2>
        <p class="page-desc">
          应急预案按可承受雨量与可立即领用状态检索防雨布、固定件；布置工程据预案物资领用确认实际出库，
          尺寸、耐雨与配件数量同时满足才算现成可交。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create-requisition" type="button" @click="openCreate">
          登记领用请求
        </button>
        <button class="btn" type="button" @click="reloadAll">刷新库存</button>
      </div>
    </header>

    <p class="rule-banner" data-testid="rule-banner">
      残损或验收无效、仍被其他组实际占用、仓库在途的部件均不算现成可交；同一件物资只允许一个有效领用安排，
      接待与布置同一时段各办理也不能同时占用。备件损坏补报后已借出记录可回查，尚未拿到的组合可重新办理。
    </p>

    <div class="stat-row">
      <article v-for="group in summary" :key="`${group.物资名称}-${group.规格尺寸}`" class="stat-card">
        <span class="stat-label">{{ group.物资名称 }} · {{ group.规格尺寸 }}（耐雨 {{ group.可承受雨量 }}）</span>
        <strong class="stat-value">可立即领用 {{ group.可立即领用 }} / {{ group.库存总数 }}</strong>
        <span class="stat-sub">
          残损无效 {{ group.残损或无效 }} · 在途 {{ group.在途待补 }} · 被占用 {{ group.被占用 }}
        </span>
      </article>
    </div>

    <form class="filter-bar" @submit.prevent="runSearch">
      <label class="filter-item">
        <span>物资名称</span>
        <input v-model="filters.material_name" data-testid="filter-material-name" placeholder="防雨布 / 固定件" />
      </label>
      <label class="filter-item">
        <span>可承受雨量</span>
        <select v-model="filters.rainfall" data-testid="filter-rainfall">
          <option value="">不限</option>
          <option v-for="level in rainLevels" :key="level" :value="level">{{ level }}</option>
        </select>
      </label>
      <label class="filter-item">
        <span>尺寸 / 规格</span>
        <input v-model="filters.spec" data-testid="filter-spec" placeholder="4m×6m / G-12" />
      </label>
      <label class="filter-item check">
        <input v-model="immediateOnly" data-testid="filter-immediate" type="checkbox" />
        <span>仅看可立即领用</span>
      </label>
      <button class="btn primary" data-testid="rain-query" type="submit">可兑现检索</button>
      <button class="btn ghost" type="button" @click="resetSearch">重置条件</button>
    </form>

    <div class="table-scroll">
      <table class="data-table" data-testid="material-table">
        <thead>
          <tr>
            <th>物资编号</th><th>名称</th><th>尺寸/规格</th><th>可承受雨量</th>
            <th>质量状态</th><th>库存状态</th><th>占用队伍</th><th>关联领用单</th><th>可立即领用</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in materials" :key="row.物资编号" :data-status="String(row.库存状态)">
            <td>{{ row.物资编号 }}</td>
            <td>{{ row.物资名称 }}</td>
            <td>{{ row.规格尺寸 }}</td>
            <td>{{ row.可承受雨量 }}</td>
            <td :class="{ 'cell-bad': row.物资状态 !== '合格' }">{{ row.物资状态 }}</td>
            <td>{{ row.库存状态 }}</td>
            <td>{{ row.占用队伍 || '—' }}</td>
            <td>{{ row.关联领用单 || '—' }}</td>
            <td>
              <span v-if="row.可立即领用" class="tag tag-ok">可交</span>
              <span v-else class="tag tag-blocked" :title="row.不可领用原因">{{ row.不可领用原因 }}</span>
            </td>
          </tr>
          <tr v-if="!materials.length">
            <td colspan="9" class="empty-state">没有满足尺寸、耐雨与可立即领用条件的物资</td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3 class="section-title">预案物资领用确认（布置工程受理）</h3>
    <div class="table-scroll">
      <table class="data-table" data-testid="requisition-table">
        <thead>
          <tr>
            <th>领用单</th><th>预案</th><th>队伍</th><th>时段</th><th>需求组合</th>
            <th>可兑现判定</th><th>实际出库</th><th>缺少配件 / 待补</th><th>状态</th><th>办理</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="req in requisitions" :key="req.id" :data-testid="`req-row-${req.id}`">
            <td>{{ req.登记编号 }}</td>
            <td>{{ req.预案编号 }}</td>
            <td>{{ req.领用队伍 }}</td>
            <td>{{ req.使用时段 }}</td>
            <td>
              <p v-for="need in req.需求明细" :key="`${need.物资名称}-${need.规格尺寸}`" class="cell-line">
                {{ need.物资名称 }} {{ need.规格尺寸 }} / {{ need.可承受雨量 }} ×{{ need.需求数量 }}
              </p>
            </td>
            <td>
              <span :class="['tag', req.可兑现 ? 'tag-ok' : 'tag-warn']">
                {{ req.可兑现 ? '可全额兑现' : (req.可部分领用 ? '可部分领用' : '暂不可交') }}
              </span>
              <span class="cell-note">{{ req.判定说明 }}</span>
            </td>
            <td>
              <p v-for="out in req.出库明细" :key="`${out.物资编号}-${out.结果}`" class="cell-line">
                {{ out.物资编号 || '—' }} {{ out.物资名称 }} ×{{ out.数量 }}（{{ out.结果 }}）
              </p>
              <span v-if="!req.出库明细.length" class="cell-note">尚未出库</span>
            </td>
            <td>
              <p v-for="gap in req.缺少配件" :key="gap" class="cell-line cell-bad">{{ gap }}</p>
              <p v-for="back in req.待补明细" :key="`${back.物资名称}-${back.规格尺寸}`" class="cell-line">
                待补：{{ back.物资名称 }} {{ back.规格尺寸 }} ×{{ back.需求数量 }}
              </p>
              <span v-if="!req.缺少配件.length && !req.待补明细.length" class="cell-note">无缺口</span>
            </td>
            <td>{{ req.status }}</td>
            <td class="row-actions cell-actions">
              <template v-if="req.status === '待办理' || req.status === '部分领用'">
                <button class="link" type="button" @click="onIssue(req)">全额领用确认</button>
                <button class="link" type="button" @click="onPartial(req)">部分领用登记待补</button>
                <button class="link danger" type="button" @click="openCodeModal(req, 'damage')">补报损坏</button>
                <button class="link danger" type="button" @click="openCodeModal(req, 'reject')">验收驳回</button>
                <button class="link" type="button" @click="openCodeModal(req, 'receive')">仓库送达</button>
              </template>
              <template v-else-if="req.status === '部分领用待补'">
                <button class="link" type="button" @click="openCodeModal(req, 'receive')">仓库送达续办</button>
                <button class="link danger" type="button" @click="openCodeModal(req, 'damage')">补报损坏</button>
              </template>
              <span v-else class="cell-note">已办结</span>
            </td>
          </tr>
          <tr v-if="!requisitions.length">
            <td colspan="10" class="empty-state">暂无待办理的预案物资领用单</td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer class="page-foot">
      <span>{{ message }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <div v-if="codeModal.show" class="modal-backdrop" data-testid="code-modal">
      <form class="modal" @submit.prevent="submitCodeModal">
        <h3>{{ codeModalTitle }} — {{ codeModal.reqNo }}</h3>
        <p class="cell-note">填写物资编号，多个用英文逗号分隔，例如 WP-FIX-04, WP-FIX-05</p>
        <label class="create-field">
          <span>物资编号</span>
          <input v-model="codeModal.codes" data-testid="code-input" placeholder="WP-FIX-03" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="codeModal.show = false">取消</button>
          <button class="btn primary" data-testid="code-submit" type="submit" :disabled="busy">{{ busy ? '提交中…' : '确认办理' }}</button>
        </div>
      </form>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-requisition-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记预案物资领用请求</h3>
        <label class="create-field"><span>预案编号</span><input v-model="createForm.预案编号" required /></label>
        <label class="create-field"><span>领用队伍</span><input v-model="createForm.领用队伍" required /></label>
        <label class="create-field"><span>使用时段</span><input v-model="createForm.使用时段" required /></label>
        <label class="create-field"><span>用途说明</span><input v-model="createForm.用途说明" /></label>
        <div class="need-head">
          <span>需求明细（尺寸 / 耐雨 / 数量同时校验）</span>
          <button class="btn" type="button" @click="addNeed">增加一项</button>
        </div>
        <div v-for="(need, index) in createForm.需求明细" :key="index" class="need-row">
          <input v-model="need.物资名称" placeholder="物资名称" required />
          <input v-model="need.规格尺寸" placeholder="规格尺寸" required />
          <input v-model="need.可承受雨量" placeholder="可承受雨量" />
          <input v-model.number="need.需求数量" type="number" min="1" placeholder="数量" required />
          <button class="btn ghost" type="button" @click="createForm.需求明细.splice(index, 1)">删除</button>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-requisition" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  createRequisition,
  issueRequisition,
  loadFulfillable,
  loadRainSummary,
  partialRequisition,
  receiveBackorder,
  rejectInspection,
  reportDamage,
  searchRainMaterials,
} from '@/api/rain-supply'
import type {
  FulfillableRow,
  MaterialNeed,
  RainMaterialRow,
  RainSummaryGroup,
} from '@/data/types'

const rainLevels = ['小雨', '中雨', '大雨', '暴雨', '大暴雨', '通用']

const materials = ref<RainMaterialRow[]>([])
const summary = ref<RainSummaryGroup[]>([])
const requisitions = ref<FulfillableRow[]>([])
const errorMessage = ref('')
const message = ref('')
const busy = ref(false)
const immediateOnly = ref(true)
const filters = reactive({ material_name: '', rainfall: '', spec: '' })

const showCreate = ref(false)
const createForm = reactive({
  预案编号: 'EMER-0004',
  领用队伍: '',
  使用时段: '雨天防护同时段',
  用途说明: '',
  需求明细: [
    { 物资名称: '防雨布', 规格尺寸: '4m×6m', 可承受雨量: '暴雨', 需求数量: 1 },
    { 物资名称: '固定件', 规格尺寸: 'G-12', 可承受雨量: '通用', 需求数量: 2 },
  ] as MaterialNeed[],
})

const codeModal = reactive({ show: false, kind: 'damage', reqId: 0, reqNo: '', codes: '' })

const codeModalTitle = computed(() => {
  if (codeModal.kind === 'damage') return '备件损坏补报'
  if (codeModal.kind === 'reject') return '验收驳回（不合格件不再发）'
  return '仓库送达确认'
})

async function runSearch() {
  errorMessage.value = ''
  try {
    const result = await searchRainMaterials({
      material_name: filters.material_name || undefined,
      rainfall: filters.rainfall || undefined,
      spec: filters.spec || undefined,
      immediate_only: immediateOnly.value,
    })
    materials.value = result.items
    message.value = `检索到 ${result.total} 件满足条件的雨天防护物资`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '物资检索失败'
  }
}

function resetSearch() {
  filters.material_name = ''
  filters.rainfall = ''
  filters.spec = ''
  immediateOnly.value = true
  void runSearch()
}

async function loadRequisitions() {
  const result = await loadFulfillable()
  requisitions.value = result.items
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    const [summaryResult] = await Promise.all([loadRainSummary()])
    summary.value = summaryResult.items
    await Promise.all([runSearch(), loadRequisitions()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '数据刷新失败'
  }
}

function openCreate() {
  errorMessage.value = ''
  showCreate.value = true
}

function addNeed() {
  createForm.需求明细.push({ 物资名称: '', 规格尺寸: '', 可承受雨量: '通用', 需求数量: 1 })
}

async function submitCreate() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await createRequisition({ ...createForm })
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    message.value = '领用请求已登记，可在下方继续办理'
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    busy.value = false
  }
}

async function onIssue(req: FulfillableRow) {
  busy.value = true
  try {
    const result = await issueRequisition(Number(req.id))
    message.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reloadAll()
  } finally {
    busy.value = false
  }
}

async function onPartial(req: FulfillableRow) {
  busy.value = true
  try {
    const result = await partialRequisition(Number(req.id))
    message.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reloadAll()
  } finally {
    busy.value = false
  }
}

function openCodeModal(req: FulfillableRow, kind: 'damage' | 'reject' | 'receive') {
  codeModal.show = true
  codeModal.kind = kind
  codeModal.reqId = Number(req.id)
  codeModal.reqNo = req.登记编号
  codeModal.codes = ''
  errorMessage.value = ''
}

async function submitCodeModal() {
  busy.value = true
  const codes = codeModal.codes.split(',').map((code) => code.trim()).filter(Boolean)
  try {
    const action = codeModal.kind === 'damage'
      ? reportDamage
      : codeModal.kind === 'reject'
        ? rejectInspection
        : receiveBackorder
    const result = await action(codeModal.reqId, codes)
    message.value = result.message
    if (!result.ok) errorMessage.value = result.message
    codeModal.show = result.ok
    await reloadAll()
  } finally {
    busy.value = false
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.rule-banner {
  background: #fff7ed;
  border: 1px solid #fed7aa;
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 13px;
  color: #9a3412;
  margin: 8px 0 14px;
}
.stat-sub { display: block; font-size: 12px; color: var(--muted); margin-top: 4px; }
.filter-item.check { flex-direction: row; align-items: center; gap: 6px; }
.filter-item.check input { width: auto; }
.section-title { margin: 22px 0 10px; font-size: 16px; }
.tag { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.tag-ok { background: #dcfce7; color: #166534; }
.tag-warn { background: #fef9c3; color: #854d0e; }
.tag-blocked { background: #fee2e2; color: #991b1b; }
.cell-bad { color: #b42318; }
.cell-line { margin: 0 0 4px; }
.cell-note { display: block; color: var(--muted); font-size: 12px; margin-top: 2px; }
.cell-actions { flex-direction: column; align-items: flex-start; gap: 4px; }
.link.danger { color: #b42318; }
.need-head { display: flex; justify-content: space-between; align-items: center; margin: 10px 0 6px; font-size: 13px; color: var(--muted); }
.need-row { display: grid; grid-template-columns: 1.2fr 1fr 1fr 0.6fr auto; gap: 8px; margin-bottom: 8px; }
.need-row input { border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
</style>
