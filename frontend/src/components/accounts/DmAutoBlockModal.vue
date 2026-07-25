<script setup lang="ts">
import { ref, watch } from 'vue'
import { Shield, X, RefreshCw } from 'lucide-vue-next'
import {
  getDmAutoBlockConfig,
  updateDmAutoBlockConfig,
  listDmAutoBlockRecords,
  listTgBlockedUsers,
  unblockDmUser,
  type DmWhitelistItem,
} from '../../lib/api'
import { useAuthStore } from '../../stores/auth'
import { useToast } from '../../composables/useToast'
import { getLocalizedErrorMessage } from '../../lib/types'
import { useI18n } from '../../composables/useI18n'

const props = defineProps<{ accountName: string; open: boolean }>()
const emit = defineEmits<{ (e: 'close'): void }>()

const authStore = useAuthStore()
const toast = useToast()
const { t } = useI18n()

const loading = ref(false)
const saving = ref(false)
const enabled = ref(false)
const whitelist = ref<DmWhitelistItem[]>([])
const wlUserId = ref('')
const wlUsername = ref('')
const tab = ref<'records' | 'tg'>('records')
const records = ref<Record<string, unknown>[]>([])
const tgBlocked = ref<Record<string, unknown>[]>([])
const listLoading = ref(false)

const loadAll = async () => {
  const token = authStore.token || ''
  if (!token || !props.accountName) return
  loading.value = true
  try {
    const cfg = await getDmAutoBlockConfig(token, props.accountName)
    enabled.value = !!cfg.enabled
    whitelist.value = Array.isArray(cfg.whitelist) ? cfg.whitelist : []
    await loadLists()
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, '加载防骚扰配置失败'))
  } finally {
    loading.value = false
  }
}

const loadLists = async () => {
  const token = authStore.token || ''
  if (!token) return
  listLoading.value = true
  try {
    if (tab.value === 'records') {
      const res = await listDmAutoBlockRecords(token, props.accountName)
      records.value = res.records || []
    } else {
      const res = await listTgBlockedUsers(token, props.accountName)
      tgBlocked.value = res.users || []
    }
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, '加载列表失败'))
  } finally {
    listLoading.value = false
  }
}

const saveConfig = async () => {
  const token = authStore.token || ''
  if (!token) return
  saving.value = true
  try {
    const cfg = await updateDmAutoBlockConfig(token, props.accountName, {
      enabled: enabled.value,
      whitelist: whitelist.value,
    })
    enabled.value = !!cfg.enabled
    whitelist.value = cfg.whitelist || []
    toast.success('已保存')
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, '保存失败'))
  } finally {
    saving.value = false
  }
}

const addWhitelist = () => {
  const entry: DmWhitelistItem = {}
  const idText = wlUserId.value.trim()
  const name = wlUsername.value.trim().replace(/^@/, '')
  if (idText) {
    const n = Number(idText)
    if (!Number.isFinite(n)) {
      toast.error('user_id 无效')
      return
    }
    entry.user_id = n
  }
  if (name) entry.username = name
  if (entry.user_id == null && !entry.username) {
    toast.error('请填写 user_id 或 username')
    return
  }
  whitelist.value = [...whitelist.value, entry]
  wlUserId.value = ''
  wlUsername.value = ''
}

const removeWhitelist = (idx: number) => {
  whitelist.value = whitelist.value.filter((_, i) => i !== idx)
}

const doUnblock = async (userId: number, addWhite: boolean) => {
  const token = authStore.token || ''
  if (!token) return
  try {
    const res = await unblockDmUser(token, props.accountName, {
      user_id: userId,
      add_whitelist: addWhite,
    })
    if (res.config) {
      enabled.value = !!res.config.enabled
      whitelist.value = res.config.whitelist || []
    }
    toast.success(addWhite ? '已解除并加白' : '已解除拉黑')
    await loadLists()
  } catch (e) {
    toast.error(getLocalizedErrorMessage(e, t, '解除失败'))
  }
}

watch(
  () => [props.open, props.accountName] as const,
  ([open]) => {
    if (open) loadAll()
  }
)

watch(tab, () => {
  if (props.open) loadLists()
})
</script>

<template>
  <div
    v-if="open"
    class="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
    @click.self="emit('close')"
  >
    <div class="ui-card w-full max-w-2xl max-h-[90vh] overflow-hidden flex flex-col">
      <div class="flex items-center justify-between p-4 border-b border-gray-200 dark:border-gray-800">
        <div class="flex items-center gap-2 text-sm font-medium">
          <Shield class="w-4 h-4" />
          私聊防骚扰 · {{ accountName }}
        </div>
        <button type="button" class="ui-btn-ghost !p-1" @click="emit('close')">
          <X class="w-4 h-4" />
        </button>
      </div>

      <div class="p-4 space-y-4 overflow-y-auto flex-1">
        <div v-if="loading" class="text-xs text-gray-500">加载中…</div>
        <template v-else>
          <label class="flex items-center gap-2 text-sm">
            <input v-model="enabled" type="checkbox" class="rounded" />
            启用账号级自动防护（默认关闭；非联系人+非bot+首次私聊 → 己侧删对话+拉黑）
          </label>

          <div class="space-y-2">
            <div class="text-xs font-medium text-gray-600 dark:text-gray-300">白名单</div>
            <div class="flex flex-wrap gap-2">
              <input v-model="wlUserId" class="ui-input !h-8 !text-xs w-32" placeholder="user_id" />
              <input v-model="wlUsername" class="ui-input !h-8 !text-xs w-36" placeholder="username" />
              <button type="button" class="ui-btn-secondary !text-xs !px-2 !py-1" @click="addWhitelist">添加</button>
            </div>
            <ul class="text-xs space-y-1">
              <li
                v-for="(w, idx) in whitelist"
                :key="idx"
                class="flex items-center justify-between gap-2 border border-gray-100 dark:border-gray-800 px-2 py-1"
              >
                <span class="font-mono truncate">
                  <template v-if="w.user_id != null">id={{ w.user_id }}</template>
                  <template v-if="w.username"> @{{ w.username }}</template>
                </span>
                <button type="button" class="text-red-500" @click="removeWhitelist(idx)">移除</button>
              </li>
              <li v-if="!whitelist.length" class="text-gray-400">暂无白名单</li>
            </ul>
          </div>

          <div class="flex gap-2">
            <button
              type="button"
              class="ui-btn-primary !text-xs !px-3 !py-1.5"
              :disabled="saving"
              @click="saveConfig"
            >
              {{ saving ? '保存中…' : '保存配置' }}
            </button>
            <button type="button" class="ui-btn-secondary !text-xs !px-3 !py-1.5" @click="loadLists">
              <RefreshCw class="w-3.5 h-3.5" /> 刷新列表
            </button>
          </div>

          <div class="flex gap-2 text-xs">
            <button
              type="button"
              class="ui-btn-ghost !px-2 !py-1"
              :class="tab === 'records' ? 'ring-1 ring-blue-400' : ''"
              @click="tab = 'records'"
            >
              自动防护记录
            </button>
            <button
              type="button"
              class="ui-btn-ghost !px-2 !py-1"
              :class="tab === 'tg' ? 'ring-1 ring-blue-400' : ''"
              @click="tab = 'tg'"
            >
              TG 全量已拉黑
            </button>
          </div>

          <div v-if="listLoading" class="text-xs text-gray-500">列表加载中…</div>
          <ul v-else-if="tab === 'records'" class="space-y-2 text-xs max-h-64 overflow-y-auto">
            <li
              v-for="r in records"
              :key="String(r.id)"
              class="border border-gray-100 dark:border-gray-800 p-2 space-y-1"
            >
              <div class="font-mono">
                {{ r.user_id }} <span v-if="r.username">@{{ r.username }}</span>
              </div>
              <div class="text-gray-500">
                {{ r.created_at }} · {{ r.status }} · {{ r.reason }}
                <span v-if="r.unblocked"> · 已解除</span>
              </div>
              <div v-if="!r.unblocked && r.user_id" class="flex gap-2">
                <button type="button" class="ui-btn-secondary !text-[11px] !px-2 !py-0.5" @click="doUnblock(Number(r.user_id), false)">
                  解除
                </button>
                <button type="button" class="ui-btn-secondary !text-[11px] !px-2 !py-0.5" @click="doUnblock(Number(r.user_id), true)">
                  解除并加白
                </button>
              </div>
            </li>
            <li v-if="!records.length" class="text-gray-400">暂无自动防护记录</li>
          </ul>
          <ul v-else class="space-y-2 text-xs max-h-64 overflow-y-auto">
            <li
              v-for="u in tgBlocked"
              :key="String(u.user_id)"
              class="border border-gray-100 dark:border-gray-800 p-2 space-y-1"
            >
              <div class="font-mono">
                {{ u.user_id }} <span v-if="u.username">@{{ u.username }}</span>
                <span v-if="u.first_name"> · {{ u.first_name }}</span>
              </div>
              <div v-if="u.user_id" class="flex gap-2">
                <button type="button" class="ui-btn-secondary !text-[11px] !px-2 !py-0.5" @click="doUnblock(Number(u.user_id), false)">
                  解除
                </button>
                <button type="button" class="ui-btn-secondary !text-[11px] !px-2 !py-0.5" @click="doUnblock(Number(u.user_id), true)">
                  解除并加白
                </button>
              </div>
            </li>
            <li v-if="!tgBlocked.length" class="text-gray-400">暂无 TG 已拉黑用户（或同步为空）</li>
          </ul>
        </template>
      </div>
    </div>
  </div>
</template>
