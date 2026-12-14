<template>
  <div class="confirm-overlay" @pointerdown.self.prevent="!pending && $emit('close')">
    <div
      v-dialog-focus
      class="confirm-modal"
      tabindex="-1"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
    >
      <div class="confirm-icon" aria-hidden="true"><i class="fa-solid fa-triangle-exclamation"></i></div>
      <h3>{{ title }}</h3>
      <p><slot /></p>
      <div class="confirm-actions">
        <button class="btn-cancel" type="button" :disabled="pending" @click="$emit('close')">취소</button>
        <button class="btn-danger" type="button" :disabled="pending" @click="$emit('confirm')">
          <i class="fa-solid fa-trash" aria-hidden="true"></i> {{ pending ? '삭제 중…' : '삭제' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { vDialogFocus } from '../utils/dialogKeydown';

defineProps({
  title: { type: String, required: true },
  pending: { type: Boolean, default: false },
});
defineEmits(['close', 'confirm']);
</script>

<style scoped src="../styles/evalDialogActions.css"></style>
<style scoped>
.confirm-overlay {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: safe center;
  justify-content: center;
  padding: 1rem;
  overflow-y: auto;
  box-sizing: border-box;
  background: rgba(0, 0, 0, 0.4);
}
.confirm-modal {
  width: min(440px, 100%);
  padding: 1.5rem;
  border-radius: 14px;
  background: #fff;
  text-align: center;
  box-shadow: 0 18px 48px rgba(15, 23, 42, 0.22);
}
.confirm-modal:focus {
  outline: none;
}
.confirm-icon {
  width: 48px;
  height: 48px;
  margin: 0 auto 0.9rem;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: #fee2e2;
  color: #dc2626;
  font-size: 1.2rem;
}
.confirm-modal h3 {
  font-size: 1.05rem;
  font-weight: 700;
  color: #0f172a;
}
.confirm-modal p {
  margin: 0.75rem 0 1.25rem;
  color: #64748b;
  font-size: 0.88rem;
  line-height: 1.65;
  overflow-wrap: anywhere;
}
.confirm-modal :slotted(strong) {
  color: #0f172a;
}
@media (max-height: 500px) {
  .confirm-overlay {
    padding: 8px 16px;
  }
  .confirm-modal {
    padding-block: 1.25rem;
  }
}
</style>
