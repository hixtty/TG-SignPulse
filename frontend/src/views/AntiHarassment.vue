<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Shield, Plus, Trash2, RefreshCw } from 'lucide-vue-next'
import {
  listAccounts,
  getDmAutoBlockConfig,
  updateDmAutoBlockConfig,
  listDmAutoBlockRecords,
  unblockDmUser,
  type DmWhitelistItem,
} from '../lib/api'
import { useAuthStore } from '../stores/auth'
import { useToast } from '../composables/useToast'
import { useI18n } from '../composables/useI18n'
import { getLocalizedErrorMessage } from '../lib/types'
import PageRetry from '../components/PageRetry.vue'

const authStore = useAuthStore()
const toast = useToast()
const { t } = useI18n()

const pageLoading = ref(true)
const loadError = ref(false)
const accountNames = ref<string[]>([])
const accountName = ref('')
const tab = ref<'records' | 'whitelist'>('records')

const pageSize = 10
const records = ref<Record<string, unknown>[]>([])
const recordsTotal = ref(0)
const recordsPage = ref(1)
const recordsLoading = ref(false)

const whitelistAll = ref<DmWhitelistItem[]>([])
const whitelistPage = ref(1)
const wlUserId = ref('')
const wlUsername = ref('')
const savingWl = ref(false)
const enabled = ref(false)

const whitelistTotal = computed(() => whitelistAll.value.length)
const whitelistPageItems = computed(() => {
  const start = (whitelistPage.value - 1) * pageSize
  return whitelistAll.value.slice(start, start + pageSize)
})
const recordsTotalPages = computed(() => Math.max(1, Math.ceil(recordsTotal.value / pageSize)))
const whitelistTotalPages = computed(() => Math.max(1, Math.ceil(whitelistTotal.value / pageSize)))

const loadAccounts = async () => {
  const token = authStore.token || ''
  if (!token) return
  try {
    loadError.value = false
    const res = await listAccounts(token)
    accountNames.value = (res.accounts || []).map((a) => a.name).filter(Boolean)
    if (!accountName.value && accountNames.value.length) {
      accountName.value = accountNames.value[0]
    }
  } catch (e) {
    loadError.value = true
    toast.error(getLocalizedErrorMessage(e, t, t('antiHarassment.loadAccountsFailed')))
  } finally {
    pageLoading.value = false
  }
}

const loadConfig = async () => {
  const token = authStore.token || ''
  if (!token || !accountName.value) return
  try {
    const cfg = await getDmAutoBlockConfig(token, accountName.value)
    enabled.value = !!cfg.enabled
    whitelistAll.value = Array.isArray(cfg.whitelist) ? cfg.whitelist : []
    if ((whitelistPage.value - 1) * pageSize >= whitelistAll.value.length) {
      whitelistPage.value = 1
    }
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, t('antiHarassment.loadConfigFailed')))
  }
}

const loadRecords = async () => {
  const token = authStore.token || ''
  if (!token || !accountName.value) return
  recordsLoading.value = true
  try {
    const offset = (recordsPage.value - 1) * pageSize
    const res = await listDmAutoBlockRecords(token, accountName.value, pageSize, offset)
    records.value = res.records || []
    recordsTotal.value = res.total || 0
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, t('antiHarassment.loadRecordsFailed')))
  } finally {
    recordsLoading.value = false
  }
}

const refreshCurrent = async () => {
  await loadConfig()
  if (tab.value === 'records') await loadRecords()
}

watch(accountName, async () => {
  recordsPage.value = 1
  whitelistPage.value = 1
  await refreshCurrent()
})

watch(tab, async (v) => {
  if (v === 'records') await loadRecords()
  else await loadConfig()
})

watch(recordsPage, () => {
  if (tab.value === 'records') void loadRecords()
})

const addWhitelist = async () => {
  const token = authStore.token || ''
  if (!token || !accountName.value) return
  const entry: DmWhitelistItem = {}
  const idText = wlUserId.value.trim()
  const name = wlUsername.value.trim().replace(/^@/, '')
  if (idText) {
    const n = Number(idText)
    if (!Number.isFinite(n)) {
      toast.error(t('antiHarassment.invalidUserId'))
      return
    }
    entry.user_id = n
  }
  if (name) entry.username = name
  if (entry.user_id == null && !entry.username) {
    toast.error(t('antiHarassment.needIdOrUsername'))
    return
  }
  savingWl.value = true
  try {
    const next = [...whitelistAll.value, entry]
    const cfg = await updateDmAutoBlockConfig(token, accountName.value, {
      enabled: enabled.value,
      whitelist: next,
    })
    whitelistAll.value = cfg.whitelist || next
    wlUserId.value = ''
    wlUsername.value = ''
    toast.success(t('antiHarassment.added'))
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, t('antiHarassment.saveFailed')))
  } finally {
    savingWl.value = false
  }
}

const removeWhitelist = async (globalIndex: number) => {
  const token = authStore.token || ''
  if (!token || !accountName.value) return
  const start = (whitelistPage.value - 1) * pageSize
  const idx = start + globalIndex
  const next = whitelistAll.value.filter((_, i) => i !== idx)
  savingWl.value = true
  try {
    const cfg = await updateDmAutoBlockConfig(token, accountName.value, {
      enabled: enabled.value,
      whitelist: next,
    })
    whitelistAll.value = cfg.whitelist || next
    if ((whitelistPage.value - 1) * pageSize >= whitelistAll.value.length && whitelistPage.value > 1) {
      whitelistPage.value -= 1
    }
    toast.success(t('antiHarassment.removed'))
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, t('antiHarassment.saveFailed')))
  } finally {
    savingWl.value = false
  }
}

const doUnblock = async (userId: number, addWhite: boolean) => {
  const token = authStore.token || ''
  if (!token || !accountName.value) return
  try {
    const res = await unblockDmUser(token, accountName.value, {
      user_id: userId,
      add_whitelist: addWhite,
    })
    if (res.config) {
      enabled.value = !!res.config.enabled
      whitelistAll.value = res.config.whitelist || []
    }
    toast.success(addWhite ? t('antiHarassment.unblockedAndWhitelisted') : t('antiHarassment.unblocked'))
    await loadRecords()
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, t('antiHarassment.unblockFailed')))
  }
}

onMounted(async () => {
  await loadAccounts()
  if (accountName.value) await refreshCurrent()
})
</script>

<template>
  <div class="space-y-4 pb-16">
    <div v-if="pageLoading" class="ui-card p-4 space-y-3" aria-busy="true">
      <div class="ui-skeleton h-4 w-32" />
      <div class="ui-skeleton h-10 w-full" />
    </div>

    <PageRetry
      v-else-if="loadError"
      :message="t('antiHarassment.loadAccountsFailed')"
      @retry="pageLoading = true; loadAccounts()"
    />

    <div v-else-if="!accountNames.length" class="ui-empty">
      <p class="ui-empty-title">{{ t('antiHarassment.noAccounts') }}</p>
      <p class="ui-empty-desc">{{ t('antiHarassment.noAccountsHint') }}</p>
    </div>

    <template v-else>
      <div class="ui-card p-3 flex flex-col sm:flex-row sm:items-center gap-3">
        <div class="flex items-center gap-2 text-sm font-medium shrink-0">
          <Shield class="w-4 h-4" />
          {{ t('antiHarassment.title') }}
        </div>
        <label class="flex items-center gap-2 text-xs text-gray-500 flex-1 min-w-0">
          <span class="shrink-0">{{ t('antiHarassment.account') }}</span>
          <select v-model="accountName" class="ui-input !h-9 !text-xs max-w-xs">
            <option v-for="name in accountNames" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
        <button type="button" class="ui-btn-secondary !text-xs !px-3 !py-1.5 shrink-0" @click="refreshCurrent">
          <RefreshCw class="w-3.5 h-3.5" />
          {{ t('common.refresh') }}
        </button>
      </div>

      <div class="flex gap-1 border-b border-gray-200 dark:border-gray-800">
        <button
          type="button"
          class="px-3 py-2 text-xs transition-colors"
          :class="tab === 'records' ? 'text-gray-900 dark:text-gray-100 border-b-2 border-blue-500 font-medium' : 'text-gray-500'"
          @click="tab = 'records'"
        >
          {{ t('antiHarassment.tabRecords') }}
        </button>
        <button
          type="button"
          class="px-3 py-2 text-xs transition-colors"
          :class="tab === 'whitelist' ? 'text-gray-900 dark:text-gray-100 border-b-2 border-blue-500 font-medium' : 'text-gray-500'"
          @click="tab = 'whitelist'"
        >
          {{ t('antiHarassment.tabWhitelist') }}
        </button>
      </div>

      <!-- 防护记录 -->
      <div v-if="tab === 'records'" class="ui-card overflow-hidden">
        <div v-if="recordsLoading" class="p-4 text-xs text-gray-500">{{ t('common.loading') }}</div>
        <div v-else class="overflow-x-auto">
          <table class="w-full text-xs text-left">
            <thead class="bg-gray-50 dark:bg-gray-950/50 text-gray-500">
              <tr>
                <th class="px-3 py-2 font-medium">{{ t('antiHarassment.colTime') }}</th>
                <th class="px-3 py-2 font-medium">{{ t('antiHarassment.colUser') }}</th>
                <th class="px-3 py-2 font-medium">{{ t('antiHarassment.colStatus') }}</th>
                <th class="px-3 py-2 font-medium">{{ t('antiHarassment.colReason') }}</th>
                <th class="px-3 py-2 font-medium">{{ t('antiHarassment.colState') }}</th>
                <th class="px-3 py-2 font-medium">{{ t('antiHarassment.colActions') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="r in records"
                :key="String(r.id)"
                class="border-t border-gray-100 dark:border-gray-800/60"
              >
                <td class="px-3 py-2 font-mono whitespace-nowrap">{{ r.created_at || '-' }}</td>
                <td class="px-3 py-2 font-mono">
                  {{ r.user_id }}
                  <span v-if="r.username" class="text-gray-500"> @{{ r.username }}</span>
                </td>
                <td class="px-3 py-2">{{ r.status_text || r.status || '-' }}</td>
                <td class="px-3 py-2">{{ r.reason_text || r.reason || '-' }}</td>
                <td class="px-3 py-2">{{ r.unblocked_text || '-' }}</td>
                <td class="px-3 py-2">
                  <div v-if="!r.unblocked && r.user_id" class="flex flex-wrap gap-1">
                    <button
                      type="button"
                      class="ui-btn-secondary !text-[11px] !px-2 !py-0.5"
                      @click="doUnblock(Number(r.user_id), false)"
                    >
                      {{ t('antiHarassment.unblock') }}
                    </button>
                    <button
                      type="button"
                      class="ui-btn-secondary !text-[11px] !px-2 !py-0.5"
                      @click="doUnblock(Number(r.user_id), true)"
                    >
                      {{ t('antiHarassment.unblockAndWhite') }}
                    </button>
                  </div>
                  <span v-else class="text-gray-400">-</span>
                </td>
              </tr>
              <tr v-if="!records.length">
                <td colspan="6" class="px-3 py-8 text-center text-gray-400">{{ t('common.noData') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="flex items-center justify-between gap-2 px-3 py-2 border-t border-gray-100 dark:border-gray-800 text-xs text-gray-500">
          <span>{{ t('antiHarassment.total', { n: recordsTotal }) }}</span>
          <div class="flex items-center gap-2">
            <button
              type="button"
              class="ui-btn-ghost !text-xs !px-2 !py-1"
              :disabled="recordsPage <= 1"
              @click="recordsPage -= 1"
            >
              {{ t('common.prevPage') }}
            </button>
            <span>{{ recordsPage }} / {{ recordsTotalPages }}</span>
            <button
              type="button"
              class="ui-btn-ghost !text-xs !px-2 !py-1"
              :disabled="recordsPage >= recordsTotalPages"
              @click="recordsPage += 1"
            >
              {{ t('common.nextPage') }}
            </button>
          </div>
        </div>
      </div>

      <!-- 白名单 -->
      <div v-else class="space-y-3">
        <div class="ui-card p-3 space-y-2">
          <div class="text-xs font-medium text-gray-600 dark:text-gray-300">{{ t('antiHarassment.addWhitelist') }}</div>
          <div class="flex flex-wrap gap-2">
            <input v-model="wlUserId" class="ui-input !h-9 !text-xs w-36" :placeholder="t('antiHarassment.userId')" />
            <input v-model="wlUsername" class="ui-input !h-9 !text-xs w-40" :placeholder="t('antiHarassment.username')" />
            <button
              type="button"
              class="ui-btn-primary !text-xs !px-3 !py-1.5"
              :disabled="savingWl"
              @click="addWhitelist"
            >
              <Plus class="w-3.5 h-3.5" />
              {{ t('antiHarassment.add') }}
            </button>
          </div>
          <p class="text-[11px] text-gray-400">{{ t('antiHarassment.whitelistHint') }}</p>
        </div>

        <div class="ui-card overflow-hidden">
          <table class="w-full text-xs text-left">
            <thead class="bg-gray-50 dark:bg-gray-950/50 text-gray-500">
              <tr>
                <th class="px-3 py-2 font-medium">user_id</th>
                <th class="px-3 py-2 font-medium">username</th>
                <th class="px-3 py-2 font-medium">{{ t('antiHarassment.colActions') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(w, idx) in whitelistPageItems"
                :key="`${w.user_id}-${w.username}-${idx}`"
                class="border-t border-gray-100 dark:border-gray-800/60"
              >
                <td class="px-3 py-2 font-mono">{{ w.user_id ?? '-' }}</td>
                <td class="px-3 py-2 font-mono">{{ w.username ? `@${w.username}` : '-' }}</td>
                <td class="px-3 py-2">
                  <button
                    type="button"
                    class="inline-flex items-center gap-1 text-rose-600 dark:text-rose-400"
                    :disabled="savingWl"
                    @click="removeWhitelist(idx)"
                  >
                    <Trash2 class="w-3.5 h-3.5" />
                    {{ t('antiHarassment.remove') }}
                  </button>
                </td>
              </tr>
              <tr v-if="!whitelistPageItems.length">
                <td colspan="3" class="px-3 py-8 text-center text-gray-400">{{ t('common.noData') }}</td>
              </tr>
            </tbody>
          </table>
          <div class="flex items-center justify-between gap-2 px-3 py-2 border-t border-gray-100 dark:border-gray-800 text-xs text-gray-500">
            <span>{{ t('antiHarassment.total', { n: whitelistTotal }) }}</span>
            <div class="flex items-center gap-2">
              <button
                type="button"
                class="ui-btn-ghost !text-xs !px-2 !py-1"
                :disabled="whitelistPage <= 1"
                @click="whitelistPage -= 1"
              >
                {{ t('common.prevPage') }}
              </button>
              <span>{{ whitelistPage }} / {{ whitelistTotalPages }}</span>
              <button
                type="button"
                class="ui-btn-ghost !text-xs !px-2 !py-1"
                :disabled="whitelistPage >= whitelistTotalPages"
                @click="whitelistPage += 1"
              >
                {{ t('common.nextPage') }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
