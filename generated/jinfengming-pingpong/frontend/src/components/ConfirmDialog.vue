<script setup lang="ts">
import Modal from './Modal.vue'
const props = defineProps<{ modelValue: boolean; title?: string; message: string; confirmText?: string; danger?: boolean; busy?: boolean }>()
const emit = defineEmits<{ (e: 'update:modelValue', v: boolean): void; (e: 'confirm'): void }>()
</script>

<template>
  <Modal :model-value="modelValue" :title="title || '请确认'" @update:model-value="emit('update:modelValue', $event)">
    <p style="color: var(--muted); line-height: 1.8">{{ message }}</p>
    <div class="modal-foot">
      <button class="btn" :disabled="busy" @click="emit('update:modelValue', false)">取消</button>
      <button class="btn" :class="danger ? 'danger' : 'accent'" :disabled="busy" @click="emit('confirm')">
        {{ busy ? '处理中…' : (confirmText || '确认') }}
      </button>
    </div>
  </Modal>
</template>
