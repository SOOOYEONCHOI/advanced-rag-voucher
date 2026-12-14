<template>
  <div class="modal-overlay" @pointerdown.self="$emit('close')">
    <div
      v-dialog-focus="initialFocus"
      class="modal dialog-layout"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      tabindex="-1"
    >
      <div class="modal-head">
        <h3 :id="titleId"><i class="fa-solid" :class="icon" aria-hidden="true"></i> {{ title }}</h3>
      </div>
      <form class="dialog-form" @submit.prevent="submitForm">
        <div class="modal-body dialog-scroll"><slot /></div>
        <div class="modal-actions"><slot name="actions" /></div>
      </form>
    </div>
  </div>
</template>

<script setup>
import { nextTick } from 'vue';
import { vDialogFocus } from '../utils/dialogKeydown';

defineProps({
  title: { type: String, required: true },
  titleId: { type: String, required: true },
  icon: { type: String, required: true },
  initialFocus: { type: String, default: '' },
});
const emit = defineEmits(['close', 'submit']);

const submitForm = async (event) => {
  const panel = event.currentTarget.parentElement;
  emit('submit');
  await nextTick();
  const { activeElement, body } = panel.ownerDocument;
  if (panel.isConnected && (activeElement === body || (panel.contains(activeElement) && activeElement.matches(':disabled')))) {
    panel.focus({ preventScroll: true });
  }
};
</script>

<style scoped src="../styles/evalDialog.css"></style>
<style scoped src="../styles/evalDatasetDialog.css"></style>
