import { onScopeDispose, shallowRef } from 'vue';

export const useToast = (duration = 2500) => {
  const toast = shallowRef({ message: '', type: 'success', action: null });
  let timer;
  let disposed = false;

  const closeToast = () => {
    clearTimeout(timer);
    toast.value = { ...toast.value, message: '', action: null };
  };

  const showToast = (message, type = 'success', action = null) => {
    if (disposed) return;
    clearTimeout(timer);
    toast.value = { message, type, action };
    timer = setTimeout(closeToast, action ? 5000 : duration);
  };

  const runToastAction = async () => {
    const action = toast.value.action;
    closeToast();
    await action?.handler?.();
  };

  onScopeDispose(() => {
    disposed = true;
    clearTimeout(timer);
  });

  return { toast, showToast, closeToast, runToastAction };
};
