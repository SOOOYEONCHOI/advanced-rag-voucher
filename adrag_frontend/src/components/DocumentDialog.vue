<template>
  <div class="dialog-overlay" :class="{ 'fit-content': bodyTag === 'p' }" @click.self="closeOnBackdrop && $emit('close')">
    <div
      v-dialog-focus
      class="dialog-box"
      :class="{ 'dialog-layout': bodyTag === 'div' }"
      :style="{ '--document-dialog-width': width + 'px' }"
      :role="alert ? 'alertdialog' : 'dialog'"
      aria-modal="true"
      :aria-labelledby="titleId"
      tabindex="-1"
    >
      <div :id="titleId" class="dialog-title"><slot name="heading" /></div>
      <component :is="bodyTag" class="dialog-body" :class="{ 'dialog-msg': bodyTag === 'p', 'dialog-scroll': bodyTag === 'div' }">
        <slot />
      </component>
      <div class="dialog-actions" :class="{ 'wrap-actions': wrapActions }"><slot name="actions" /></div>
    </div>
  </div>
</template>

<script setup>
import { vDialogFocus } from '../utils/dialogKeydown';

defineProps({
  titleId: { type: String, required: true },
  width: { type: Number, default: 400 },
  bodyTag: { type: String, default: 'p' },
  alert: { type: Boolean, default: false },
  wrapActions: { type: Boolean, default: false },
  closeOnBackdrop: { type: Boolean, default: false },
});
defineEmits(['close']);
</script>

<style scoped src="../styles/documentDialog.css"></style>
