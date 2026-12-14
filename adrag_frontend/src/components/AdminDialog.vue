<template>
  <div class="modal-backdrop" role="dialog" aria-modal="true" :aria-labelledby="labelledBy" @click.self="closeOnBackdrop && !closeDisabled && $emit('close')">
    <section v-dialog-focus class="modal dialog-layout" tabindex="-1">
      <div class="modal-head">
        <slot name="heading" />
        <button class="close" type="button" aria-label="닫기" :disabled="closeDisabled" @click="$emit('close')">×</button>
      </div>
      <div ref="body" class="modal-body dialog-scroll"><slot /></div>
      <div class="modal-actions" :class="{ 'with-feedback': $slots.feedback }">
        <div v-if="$slots.feedback" class="modal-feedback"><slot name="feedback" /></div>
        <slot name="actions" />
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref } from 'vue';
import { vDialogFocus } from '../utils/dialogKeydown';

defineProps({
  labelledBy: { type: String, required: true },
  closeOnBackdrop: { type: Boolean, default: false },
  closeDisabled: { type: Boolean, default: false },
});
defineEmits(['close']);

const body = ref(null);
const resetBodyScroll = () => {
  if (body.value) body.value.scrollTop = 0;
};

defineExpose({ resetBodyScroll });
</script>

<style scoped>
.modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(15, 23, 42, 0.55);
  backdrop-filter: blur(2px);
}
.modal {
  width: min(var(--admin-dialog-width, 500px), 100%);
  max-height: 100%;
  border-radius: 14px;
  background: #fff;
  box-shadow: 0 24px 70px rgba(15, 23, 42, 0.24);
}
.modal:focus {
  outline: none;
}
.modal-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  overflow-wrap: anywhere;
  padding: 21px 22px 15px;
  border-bottom: 1px solid #e2e8f0;
}
.modal-head :deep(h2) {
  margin: 0 0 5px;
  font-size: 18px;
}
.modal-head :deep(p) {
  margin: 0;
  color: #64748b;
  font-size: 12px;
}
.close {
  flex-shrink: 0;
  width: 30px;
  height: 30px;
  border: 0;
  border-radius: 6px;
  color: #64748b;
  background: #f1f5f9;
  font-size: 18px;
  cursor: pointer;
}
.modal-body {
  block-size: var(--admin-dialog-body-size, auto);
  padding: 20px 22px;
}
.modal-feedback {
  flex: 1 1 0;
  min-width: 0;
}
.modal-actions.with-feedback {
  align-items: center;
}
.modal-actions {
  display: flex;
  align-items: var(--admin-dialog-actions-align, stretch);
  justify-content: flex-end;
  gap: 8px;
  padding: 15px 22px 20px;
  border-top: 1px solid #e2e8f0;
}
.compact-admin-dialog .modal-head {
  padding-block: 16px 12px;
}
.compact-admin-dialog .modal-body {
  padding-block: 14px;
}
.compact-admin-dialog .modal-actions {
  padding-block: 10px 12px;
}
@media (max-width: 768px) {
  .modal-backdrop {
    padding: 16px;
  }
  .modal-head,
  .modal-body {
    padding-right: 16px;
    padding-left: 16px;
  }
  .modal-actions {
    flex-wrap: var(--admin-dialog-mobile-actions-wrap, nowrap);
    padding: 12px 16px 16px;
  }
  .close {
    width: var(--admin-dialog-mobile-close-size, 30px);
    height: var(--admin-dialog-mobile-close-size, 30px);
  }
}
@media (max-width: 480px) {
  .modal-actions.with-feedback {
    flex-wrap: wrap;
    row-gap: 6px;
  }
  .modal-feedback {
    flex-basis: 100%;
  }
}
</style>
