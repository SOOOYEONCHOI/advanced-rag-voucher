const dialogs = [];
const focusable = 'button, input, select, textarea, a[href], summary, [tabindex], iframe';

// 열린 대화상자 중 가장 위에 있는 창에서만 Tab을 순환시킨다.
const handleDialogKeydown = (event) => {
  if (event.key === 'Escape') {
    event.stopPropagation();
    return;
  }
  if (event.key !== 'Tab') return;
  const { panel } = dialogs.at(-1);
  const items = [...panel.querySelectorAll(focusable)].filter(
    (element) => element.tabIndex >= 0 && !element.matches(':disabled') && element.getClientRects().length > 0,
  );
  const edge = event.shiftKey ? items[0] : items.at(-1);
  const active = panel.ownerDocument.activeElement;
  if (active === edge || !items.includes(active)) {
    event.preventDefault();
    const target = event.shiftKey ? items.at(-1) : items[0];
    (target || panel).focus();
  }
};

// 창을 닫은 뒤 창을 연 버튼으로 포커스를 돌린다(버튼이 사라졌거나 비활성이면 건너뜀)
export const restoreFocus = (el) => {
  if (el?.isConnected && !el.disabled) el.focus();
};

export const vDialogFocus = {
  mounted(panel, { value: initialSelector }) {
    const doc = panel.ownerDocument;
    dialogs.push({ panel, opener: doc.activeElement });
    if (dialogs.length === 1) doc.addEventListener('keydown', handleDialogKeydown, true);
    const target = initialSelector && panel.querySelector(initialSelector);
    (target || panel).focus();
  },
  beforeUnmount(panel) {
    const index = dialogs.findIndex((dialog) => dialog.panel === panel);
    if (index < 0) return;
    const wasTop = index === dialogs.length - 1;
    const [{ opener }] = dialogs.splice(index, 1);
    const next = dialogs.at(-1);
    if (!next) panel.ownerDocument.removeEventListener('keydown', handleDialogKeydown, true);
    if (!wasTop) {
      const above = dialogs[index];
      if (panel.contains(above.opener)) above.opener = opener;
      return;
    }
    if (next && (!next.panel.contains(opener) || opener.disabled)) next.panel.focus();
    else restoreFocus(opener);
  },
};
