<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.subtitle') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budget') }}</h3>
          <span class="budget-value">{{ money(budget) }}</span>
        </div>
        <input
          v-model.number="budget"
          type="range"
          class="budget-slider"
          min="0"
          :max="maxBudget"
          :step="BUDGET_STEP"
          :disabled="candidates.length === 0"
          :aria-label="t('restocking.budget')"
        />
        <div class="slider-scale">
          <span>{{ money(0) }}</span>
          <span>{{ money(maxBudget) }}</span>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.candidates') }} ({{ candidates.length }})</h3>
        </div>

        <div v-if="candidates.length === 0" class="empty-state">{{ t('restocking.noCandidates') }}</div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th class="col-check"></th>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.itemName') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th class="num">{{ t('restocking.table.recommendedQty') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in recommendation" :key="row.item_sku" :class="{ 'row-muted': row.qty === 0 }">
                <td class="col-check">
                  <input
                    type="checkbox"
                    :checked="isChecked(row.item_sku)"
                    :aria-label="row.item_name"
                    @change="toggleItem(row.item_sku)"
                  />
                </td>
                <td><strong>{{ row.item_sku }}</strong></td>
                <td>{{ translateProductName(row.item_name) }}</td>
                <td>
                  <span :class="['badge', row.trend]">{{ t(`trends.${row.trend}`) }}</span>
                </td>
                <td class="num">
                  <span v-if="row.qty === 0" class="muted">0</span>
                  <span v-else-if="row.qty < row.gap">
                    {{ t('restocking.partialFill', { qty: row.qty, gap: row.gap }) }}
                    <span class="badge warning partial-badge">{{ t('restocking.partial') }}</span>
                  </span>
                  <strong v-else>{{ row.qty }}</strong>
                </td>
                <td class="num">{{ money(row.unit_cost, 2) }}</td>
                <td class="num">
                  <span v-if="row.qty === 0" class="muted">{{ money(0) }}</span>
                  <strong v-else>{{ money(row.qty * row.unit_cost, 2) }}</strong>
                </td>
                <td class="num">{{ t('restocking.days', { count: row.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.summary.title') }}</h3>
        </div>
        <div class="summary-grid">
          <div class="summary-item">
            <div class="summary-label">{{ t('restocking.summary.orderTotal') }}</div>
            <div class="summary-value">{{ money(orderTotal, 2) }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('restocking.summary.remainingBudget') }}</div>
            <div class="summary-value">{{ money(remainingBudget, 2) }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('restocking.summary.leadTime') }}</div>
            <div class="summary-value">{{ t('restocking.days', { count: orderLeadTime }) }}</div>
          </div>
          <div class="summary-item">
            <div class="summary-label">{{ t('restocking.summary.itemCount') }}</div>
            <div class="summary-value">{{ includedItems.length }}</div>
          </div>
        </div>
        <p class="lead-note">{{ t('restocking.leadTimeNote') }}</p>

        <div class="actions">
          <button
            type="button"
            class="place-order-btn"
            :disabled="includedItems.length === 0 || submitting"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.submitting') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="submitError" class="error" role="alert">{{ submitError }}</div>
        <div v-if="submittedOrder" class="success-message" role="status">
          <strong>{{ t('restocking.orderPlaced', { orderNumber: submittedOrder.order_number }) }}</strong>
          <span>
            {{ t('restocking.expectedDelivery') }}: {{ formatDate(submittedOrder.expected_delivery) }}
          </span>
          <router-link to="/orders">{{ t('restocking.viewOrders') }}</router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'

const { t, currentLocale, currentCurrency, translateProductName } = useI18n()

const BUDGET_STEP = 500

const loading = ref(true)
const error = ref(null)
const forecasts = ref([])
const budget = ref(0)
// Map of sku -> boolean. A missing key means "checked" (all checked by default).
const checkedMap = ref({})
const submitting = ref(false)
const submitError = ref(null)
const submittedOrder = ref(null)

// Budget is always held in USD; formatting converts to JPY when the locale is ja.
const money = (amount, decimals = 0) =>
  formatCurrencyWithDecimals(amount, currentCurrency.value, decimals)

const formatDate = (dateString) => {
  const date = new Date(dateString)
  if (isNaN(date.getTime())) return '-'
  return date.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric'
  })
}

// Only items whose forecast exceeds current demand need restocking.
// Sorted: increasing trend first, then by full-restock cost (descending).
const candidates = computed(() => {
  return forecasts.value
    .map(f => {
      const gap = f.forecasted_demand - f.current_demand
      return { ...f, gap, gapCost: gap * f.unit_cost }
    })
    .filter(f => f.gap > 0)
    .sort((a, b) => {
      const aInc = a.trend === 'increasing' ? 0 : 1
      const bInc = b.trend === 'increasing' ? 0 : 1
      if (aInc !== bInc) return aInc - bInc
      return b.gapCost - a.gapCost
    })
})

// Slider max: total cost of every candidate, rounded up to the next step.
const maxBudget = computed(() => {
  const total = candidates.value.reduce((sum, c) => sum + c.gapCost, 0)
  return Math.ceil(total / BUDGET_STEP) * BUDGET_STEP
})

const isChecked = (sku) => checkedMap.value[sku] !== false
const toggleItem = (sku) => {
  checkedMap.value = { ...checkedMap.value, [sku]: !isChecked(sku) }
  submittedOrder.value = null
}

// Greedy allocation in priority order:
// - unchecked items get 0
// - if the full gap fits in the remaining budget, take it fully
// - otherwise take as many whole units as still fit (partial fill), if any
// - keep walking either way so later, cheaper items can use leftover budget
const recommendation = computed(() => {
  let remaining = budget.value
  return candidates.value.map(c => {
    let qty = 0
    if (isChecked(c.item_sku)) {
      // Small epsilon guards against floating point error in cost sums.
      if (c.gapCost <= remaining + 1e-9) {
        qty = c.gap
      } else {
        qty = Math.max(0, Math.floor(remaining / c.unit_cost + 1e-9))
      }
      remaining -= qty * c.unit_cost
    }
    return { ...c, qty }
  })
})

const includedItems = computed(() => recommendation.value.filter(r => r.qty > 0))
const orderTotal = computed(() => includedItems.value.reduce((sum, r) => sum + r.qty * r.unit_cost, 0))
const remainingBudget = computed(() => Math.max(0, budget.value - orderTotal.value))
// Items ship in parallel, so the order is ready when the slowest item arrives.
const orderLeadTime = computed(() => includedItems.value.reduce((max, r) => Math.max(max, r.lead_time_days), 0))

const loadForecasts = async () => {
  try {
    loading.value = true
    error.value = null
    forecasts.value = await api.getDemandForecasts()
    // Default to ~50% of max, snapped to a step.
    budget.value = Math.round(maxBudget.value * 0.5 / BUDGET_STEP) * BUDGET_STEP
  } catch (err) {
    error.value = t('restocking.loadError') + ': ' + err.message
    console.error('Failed to load forecasts:', err)
  } finally {
    loading.value = false
  }
}

const placeOrder = async () => {
  if (includedItems.value.length === 0 || submitting.value) return
  submitting.value = true
  submitError.value = null
  submittedOrder.value = null
  try {
    submittedOrder.value = await api.createRestockOrder({
      items: includedItems.value.map(r => ({ sku: r.item_sku, quantity: r.qty })),
      budget: budget.value
    })
  } catch (err) {
    // FastAPI returns detail as a string (400/404) or an array of objects (422).
    const detail = err.response?.data?.detail
    if (typeof detail === 'string') {
      submitError.value = detail
    } else if (Array.isArray(detail)) {
      submitError.value = detail.map(d => d.msg).join('; ')
    } else {
      submitError.value = t('restocking.submitError')
    }
  } finally {
    submitting.value = false
  }
}

onMounted(loadForecasts)
</script>

<style scoped>
.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.budget-slider {
  width: 100%;
  accent-color: #0f172a;
}

.slider-scale {
  display: flex;
  justify-content: space-between;
  font-size: 0.75rem;
  color: #64748b;
  margin-top: 0.25rem;
}

.col-check {
  width: 40px;
}

.num {
  text-align: right;
  white-space: nowrap;
}

.muted {
  color: #94a3b8;
}

.row-muted td {
  color: #94a3b8;
}

.partial-badge {
  margin-left: 0.375rem;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 1rem;
}

.summary-item {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 0.875rem 1rem;
}

.summary-label {
  font-size: 0.75rem;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.summary-value {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
  margin-top: 0.25rem;
}

.lead-note {
  font-size: 0.813rem;
  color: #64748b;
  margin-top: 0.75rem;
}

.actions {
  margin-top: 1rem;
}

.place-order-btn {
  background: #0f172a;
  color: white;
  border: none;
  border-radius: 8px;
  padding: 0.625rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.success-message {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
  align-items: center;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #166534;
  padding: 1rem;
  border-radius: 8px;
  margin-top: 1rem;
  font-size: 0.938rem;
}

.success-message a {
  color: #1e40af;
  font-weight: 600;
}
</style>
