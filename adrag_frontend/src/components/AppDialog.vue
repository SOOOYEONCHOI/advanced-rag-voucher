<template>
  <div class="modal-overlay" @click.self="$emit('close')">
    <div v-dialog-focus class="modal-card" role="dialog" aria-modal="true" :aria-label="title" tabindex="-1">
      <div class="modal-icon" :class="{ warning }" aria-hidden="true"><i class="fa-solid" :class="icon"></i></div>
      <h3>{{ title }}</h3>
      <p class="modal-message"><slot /></p>
      <div class="modal-actions">
        <button v-if="!confirmOnly" class="modal-cancel-btn" type="button" @click="$emit('close')">취소</button>
        <button class="modal-confirm-btn" :class="{ danger }" type="button" @click="$emit('confirm')">확인</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { vDialogFocus } from '../utils/dialogKeydown';

defineProps({
  title: { type: String, required: true },
  icon: { type: String, required: true },
  warning: { type: Boolean, default: false },
  danger: { type: Boolean, default: false },
  confirmOnly: { type: Boolean, default: false },
});
defineEmits(['close', 'confirm']);
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 200;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.5);
}
.modal-card {
  display: flex;
  flex-direction: column;
  width: 90%;
  max-width: 360px;
  max-height: calc(100dvh - 32px);
  padding: 2rem 2.5rem;
  border-radius: 16px;
  background: #fff;
  text-align: center;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.25);
  outline: none;
}
.modal-icon,
.modal-card h3,
.modal-actions {
  flex-shrink: 0;
}
.modal-icon {
  margin-bottom: 1rem;
  color: #ef4444;
  font-size: 2rem;
}
.modal-icon.warning {
  color: #f59e0b;
}
.modal-card h3 {
  margin: 0.1rem 0 0.5rem;
  color: #1e293b;
  font-size: 1.1rem;
  font-weight: 700;
}
.modal-message {
  min-height: 0;
  margin: 0.4rem 0 1.5rem;
  overflow-y: auto;
  color: #64748b;
  font-size: 0.9rem;
  line-height: 1.6;
  word-break: keep-all;
  overflow-wrap: anywhere;
}
.integration-dialog .modal-card h3 {
  margin-top: 0;
}
.integration-dialog .modal-message {
  margin-top: 0;
  word-break: normal;
}
.integration-dialog :slotted(strong) {
  color: #334155;
}
.modal-actions {
  display: flex;
  justify-content: center;
  gap: 10px;
}
.modal-cancel-btn,
.modal-confirm-btn {
  padding: 0.65rem 1.4rem;
  border-radius: 8px;
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
}
.modal-cancel-btn {
  border: 1px solid #cbd5e1;
  background: #f8fafc;
  color: #475569;
}
.modal-cancel-btn:hover {
  background: #f1f5f9;
}
.modal-confirm-btn {
  padding-inline: 1.6rem;
  border: 0;
  background: #2563eb;
  color: #fff;
}
.integration-dialog .modal-confirm-btn {
  padding-inline: 1.4rem;
}
.modal-confirm-btn:hover {
  background: #1d4ed8;
}
.modal-confirm-btn.danger {
  background: #dc2626;
}
.modal-confirm-btn.danger:hover {
  background: #b91c1c;
}
@media (max-width: 768px) {
  .integration-dialog {
    padding: 16px;
  }
  .integration-dialog .modal-card {
    width: min(360px, calc(100vw - 32px));
    padding: 1.5rem 1.25rem;
  }
}
</style>
