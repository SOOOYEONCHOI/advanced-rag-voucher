<template>
  <transition name="app-toast">
    <div v-if="message" class="app-toast" :class="[type, { 'admin-position': adminPosition }]" role="status" aria-live="polite">
      <span class="app-toast-icon" aria-hidden="true">
        <i :class="type === 'success' ? 'fa-solid fa-circle-check' : 'fa-solid fa-circle-exclamation'"></i>
      </span>
      <div class="app-toast-content">
        <p class="app-toast-text">{{ message }}</p>
        <!-- 2026.11.26 추가 - 선택 동작 버튼(예: 실행 취소). actionLabel이 없으면 표시하지 않음 -->
        <button v-if="actionLabel" class="app-toast-action" type="button" @click="$emit('action')">{{ actionLabel }}</button>
      </div>
      <button class="app-toast-close" type="button" aria-label="알림 닫기" @click="$emit('close')">
        <i class="fa-solid fa-xmark" aria-hidden="true"></i>
      </button>
    </div>
  </transition>
</template>

<script>
export default {
  name: 'AppToast',
  emits: ['close', 'action'],
  props: {
    message: { type: String, default: '' },
    type: { type: String, default: 'success' },
    adminPosition: { type: Boolean, default: false },
    actionLabel: { type: String, default: '' },
  },
};
</script>

<style scoped>
.app-toast {
  --toast-inset: 1.25rem;
  --toast-accent: #475569;
  --toast-bg: #ffffff;
  position: fixed;
  top: 20px;
  right: var(--toast-inset);
  box-sizing: border-box;
  width: min(380px, calc(100% - 2 * var(--toast-inset)));
  padding: 12px 10px 12px 12px;
  border: 1px solid #e2e8f0;
  border-left: 4px solid var(--toast-accent);
  border-radius: 12px;
  background: white;
  color: #0f172a;
  font-size: 0.875rem;
  font-weight: 600;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: start;
  gap: 10px;
  line-height: 1.5;
  box-shadow: 0 8px 20px rgba(15, 23, 42, 0.1);
  z-index: 300;
}
.app-toast.admin-position {
  --toast-inset: 2rem;
}
.app-toast.success {
  --toast-accent: #16a34a;
  --toast-bg: #f0fdf4;
}
.app-toast.error {
  --toast-accent: #dc2626;
  --toast-bg: #fef2f2;
}
.app-toast-icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: #ffffff;
  color: var(--toast-accent);
  font-size: 0.95rem;
}
/* 2026.08.03(sooyeon.choi) 수정 - 명시적 개행과 긴 평가 메시지 자동 줄바꿈 지원 */
.app-toast-text {
  margin: 4px 0 0;
  white-space: pre-line;
  overflow-wrap: anywhere;
  word-break: keep-all;
}
.app-toast-close {
  background: none;
  border: none;
  cursor: pointer;
  color: #64748b;
  font-size: 0.85rem;
  width: 30px;
  height: 30px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition:
    background 0.15s ease,
    color 0.15s ease;
}
.app-toast-action {
  max-width: 100%;
  margin-top: 8px;
  padding: 4px 10px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  color: #1d4ed8;
  font: inherit;
  font-size: 0.8125rem;
  cursor: pointer;
  overflow-wrap: anywhere;
}
.app-toast-action:hover {
  background: #eff6ff;
  border-color: #93c5fd;
}
.app-toast-close:hover {
  background: #f1f5f9;
  color: #475569;
}
.app-toast button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}
.app-toast-enter-active,
.app-toast-leave-active {
  transition:
    opacity 0.2s ease,
    transform 0.2s ease;
}
.app-toast-enter-from,
.app-toast-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}
@media (max-width: 768px) {
  .app-toast,
  .app-toast.admin-position {
    --toast-inset: 1rem;
  }
}
@media (prefers-reduced-motion: reduce) {
  .app-toast-enter-active,
  .app-toast-leave-active {
    transition: none;
  }
}
</style>
