import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue';
import { chatApi } from '../api/chatApi';
import { chatStreamApi } from '../api/chatStreamApi';
import { TEMPORARY_ERROR_MESSAGE } from '../constants/userMessages';
import { useAuthStore } from '../stores/authStore';
import { sortCitations } from '../utils/textFormat';

export const useChatView = ({ router, route }) => {
  const authStore = useAuthStore();

  const showAccessDeniedModal = ref(false);
  // 2026.11.20(woojin.jung) 추가 - 거부 사유: 'manager'(운영관리자 전용 화면) / 그 외(관리자 전용 화면)
  const accessDeniedReason = ref('');
  const sidebarOpen = ref(false);
  // 2026.11.04(woojin.jung) 추가 - 넓은 화면에서 사이드바 접기(모바일 오버레이는 sidebarOpen)
  const sidebarCollapsed = ref(false);
  const userInput = ref('');
  const messages = ref([]);
  const isLoading = ref(false);
  const isResettingChat = ref(false);
  const isChatBusy = computed(() => isLoading.value || isResettingChat.value);
  const isStreaming = ref(false);
  const streamingStage = ref('');
  const isOnline = ref(false);
  const chatArea = ref(null);
  const lastError = ref('');

  const chatCollections = ref([]);
  const selectedCollection = ref('');
  const collectionsLoaded = ref(false);
  const isCollectionLoading = ref(false);
  // 2026.11.12(woojin.jung) 추가 - 채팅 시작 화면 질문(추천 질문·많이 찾는 질문)
  const startQuestions = ref({ recommended: [], popular: [] });

  const sourcesPanelOpen = ref(false);
  const selectedCitationId = ref(null);
  const activeCitations = ref([]);
  const citationPanelRef = ref(null);

  const modelSelectorOpen = ref(false);
  const availableModels = ref([]);
  const selectedModel = ref(null);
  const hasApiKey = ref(false);
  const openaiApiKey = ref('');
  const showApiKeyInput = ref(false);
  const isSavingModel = ref(false);
  const modelSaveError = ref('');

  let healthCheckTimer = null;
  // 같은 주제를 다시 선택하더라도 이전 조회 응답을 구분한다.
  let collectionRequestId = 0;

  const authUser = computed(() => authStore.user);
  const currentCollectionName = computed(() => {
    const col = chatCollections.value.find((c) => c.qdrant_name === selectedCollection.value);
    return col ? col.collection_name : '';
  });
  // 2026.12.04(woojin.jung) 수정 - 로컬 모델도 실제 모델명(vLLM) 대신 하단과 같은 표시 이름(Local-LLM)으로 표기
  const displayModelName = computed(() => selectedModel.value?.model_name || selectedModel.value?.model_id || '');
  const streamingStatusText = computed(() => {
    if (streamingStage.value === 'searching') return '문서 검색 중...';
    if (streamingStage.value === 'generating') return '답변 생성 중...';
    return '';
  });

  const isNearBottom = () => {
    const el = chatArea.value;
    if (!el) return true;
    return el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };

  const scrollToBottom = async ({ force = true } = {}) => {
    const shouldScroll = force || isNearBottom();
    await nextTick();
    if (shouldScroll && chatArea.value) chatArea.value.scrollTop = chatArea.value.scrollHeight;
  };

  const normalizeCitations = (items = []) =>
    items.map((c) => ({
      ...c,
      document_id: c.document_id || c.doc_id || c.file_id || c.source_document_id || c.metadata?.document_id || c.metadata?.doc_id || null,
    }));

  // 2026.10.22(woojin.jung) 수정 - 스트림·이력의 이미지 응답을 동일한 메시지 표시 형식으로 정규화
  const normalizeImages = (items = []) =>
    items
      .filter((image) => image?.resource_id)
      .map((image) => ({
        ...image,
        resource_id: String(image.resource_id),
        document_id: image.document_id || null,
        title: image.title || image.step_title || '관련 이미지',
      }));

  // 2026.11.06(sooyeon.choi) 추가 - 출처 사진 전체 장수(같은 그림 1장). 값이 없는 이전 이력은 표시 장수로 대체
  const normalizeImagesTotal = (total, images = []) => {
    const value = Number(total);
    return Number.isFinite(value) && value > images.length ? value : images.length;
  };

  // 2026.06.24(woojin.jung) 추가 - DB 피드백 값을 화면 표시 값으로 정규화
  const normalizeFeedback = (feedback) => {
    if (feedback === 'like' || feedback === 1 || feedback === true) return 'like';
    if (feedback === 'dislike' || feedback === 0 || feedback === false) return 'dislike';
    return null;
  };

  const checkHealth = async () => {
    try {
      const res = await chatApi.health({ timeout: 5000 });
      isOnline.value = res.status === 200;
    } catch {
      isOnline.value = false;
    }
  };

  const loadChatCollections = async () => {
    try {
      const res = await chatApi.queryCollections();
      chatCollections.value = res.data.collections || [];
    } catch {
      chatCollections.value = [];
    } finally {
      collectionsLoaded.value = true;
    }
  };

  const loadChatHistory = async (collectionName, requestId) => {
    try {
      const res = await chatApi.history(collectionName);
      if (requestId !== collectionRequestId) return;
      const history = res.data.history || [];
      // 2026.06.24(woojin.jung) 수정 - 히스토리 응답의 로그 ID와 저장된 피드백 복원
      // 2026.10.26(woojin.jung) 수정 - 참고 문서 컨텍스트에 실제 답변 시각을 표시할 수 있도록 메시지 생성 시각 보존
      messages.value = history.map((h) => ({
        role: h.role,
        content: String(h.content ?? ''),
        createdAt: h.created_at ?? h.createdAt ?? h.timestamp ?? null,
        citations: normalizeCitations(h.citations || []),
        images: normalizeImages(h.images || []),
        // 2026.11.06(sooyeon.choi) 추가 - 이력 복원 시 "전체 N장 보기" 표시용
        imagesTotal: normalizeImagesTotal(h.images_total, normalizeImages(h.images || [])),
        logId: h.log_id ?? h.logId ?? null,
        feedback: normalizeFeedback(h.feedback),
        inputMode: h.input_mode ?? h.inputMode ?? 'text',
        voiceTranscriptionId: h.voice_transcription_id ?? h.voiceTranscriptionId ?? null,
        voiceEdited: Boolean(h.voice_edited ?? h.voiceEdited),
      }));
      await scrollToBottom();
      if (requestId !== collectionRequestId) return;

      const lastWithCitations = [...messages.value].reverse().find((m) => m.role === 'assistant' && m.citations?.length > 0);
      if (lastWithCitations) {
        activeCitations.value = lastWithCitations.citations;
        selectedCitationId.value = lastWithCitations.citations[0]?.citation_id ?? null;
        sourcesPanelOpen.value = true;
      }
    } catch {
      if (requestId === collectionRequestId) messages.value = [];
    }
  };

  // 2026.11.12(woojin.jung) 추가 - 대화 주제의 시작 화면 질문 조회 (실패하면 질문 없이 기본 시작 화면 표시)
  const loadStartQuestions = async (collectionName, requestId) => {
    try {
      const res = await chatApi.startQuestions(collectionName);
      if (requestId !== collectionRequestId) return;
      startQuestions.value = { recommended: res.data.recommended || [], popular: res.data.popular || [], popularDays: res.data.popular_days ?? 30 };
    } catch {
      if (requestId === collectionRequestId) startQuestions.value = { recommended: [], popular: [] };
    }
  };

  const loadModels = async (collectionName, requestId) => {
    try {
      const res = await chatApi.models(collectionName);
      if (requestId !== collectionRequestId) return;
      availableModels.value = res.data.models || [];
    } catch {
      if (requestId === collectionRequestId) availableModels.value = [];
    }
  };

  const loadUserLlmSetting = async (collectionName, requestId) => {
    try {
      const res = await chatApi.userLlmSetting(collectionName);
      if (requestId !== collectionRequestId) return;
      const setting = res.data.setting;
      if (setting) {
        const found = availableModels.value.find((m) => m.model_id === setting.model_id);
        selectedModel.value = found || availableModels.value[0] || null;
        hasApiKey.value = setting.has_api_key;
      } else {
        selectedModel.value = availableModels.value[0] || null;
      }
    } catch {
      if (requestId === collectionRequestId) selectedModel.value = availableModels.value[0] || null;
    }
  };

  const selectCollection = async (col) => {
    if (isChatBusy.value) return;
    if (selectedCollection.value === col.qdrant_name) {
      sidebarOpen.value = false;
      return;
    }

    const requestId = ++collectionRequestId;
    isCollectionLoading.value = true;
    selectedCollection.value = col.qdrant_name;
    messages.value = [];
    lastError.value = '';
    sourcesPanelOpen.value = false;
    selectedCitationId.value = null;
    activeCitations.value = [];
    sidebarOpen.value = false;
    startQuestions.value = { recommended: [], popular: [] }; // 2026.11.12(woojin.jung) 추가 - 이전 대화 주제 질문 노출 방지
    modelSelectorOpen.value = false;
    availableModels.value = [];
    selectedModel.value = null;
    hasApiKey.value = false;
    openaiApiKey.value = '';
    showApiKeyInput.value = false;
    isSavingModel.value = false;
    modelSaveError.value = '';

    // 2026.11.12(woojin.jung) 수정 - 시작 화면 질문도 함께 조회
    try {
      await Promise.all([
        loadChatHistory(col.qdrant_name, requestId),
        loadModels(col.qdrant_name, requestId),
        loadStartQuestions(col.qdrant_name, requestId),
      ]);
      if (requestId !== collectionRequestId) return;
      await loadUserLlmSetting(col.qdrant_name, requestId);
    } finally {
      if (requestId === collectionRequestId) isCollectionLoading.value = false;
    }
  };

  const saveModelSetting = async (model, apiKey) => {
    const requestId = collectionRequestId;
    isSavingModel.value = true;
    modelSaveError.value = '';

    try {
      if (!authUser.value.user_id) throw new Error('인증 필요');
      const { data } = await chatApi.saveUserLlmSetting({
        collection_name: selectedCollection.value,
        model_id: model.model_id,
        api_key: apiKey || undefined,
      });
      if (requestId !== collectionRequestId) return false;
      hasApiKey.value = data?.has_api_key === true;
      if (apiKey && !hasApiKey.value) throw new Error('API 키 저장 미확인');
      return true;
    } catch {
      if (requestId === collectionRequestId) {
        modelSaveError.value = apiKey ? 'API 키 저장에 실패했습니다. 잠시 후 다시 시도해 주세요.' : '모델 설정 저장에 실패했습니다. 잠시 후 다시 시도해 주세요.';
      }
      return false;
    } finally {
      if (requestId === collectionRequestId) isSavingModel.value = false;
    }
  };

  const selectModel = async (model) => {
    if (isCollectionLoading.value || isSavingModel.value || isResettingChat.value) return;
    modelSaveError.value = '';
    showApiKeyInput.value = false;

    if (model.requires_api_key && !hasApiKey.value) {
      selectedModel.value = model;
      return;
    }

    if (!(await saveModelSetting(model, null))) return;
    selectedModel.value = model;
    if (!model.requires_api_key) modelSelectorOpen.value = false;
  };

  const saveApiKey = async () => {
    if (isCollectionLoading.value || isSavingModel.value || isResettingChat.value || !openaiApiKey.value.trim() || !selectedModel.value) return;
    if (!(await saveModelSetting(selectedModel.value, openaiApiKey.value))) return;
    showApiKeyInput.value = false;
    openaiApiKey.value = '';
    modelSelectorOpen.value = false;
  };

  const sendMessage = async () => {
    const text = userInput.value.trim();
    if (!text || isChatBusy.value || isCollectionLoading.value || isSavingModel.value || !selectedCollection.value) return;

    if (selectedModel.value?.requires_api_key && !hasApiKey.value) {
      lastError.value = 'API 키를 먼저 저장해주세요. (+ 버튼 → 저장)';
      return;
    }

    messages.value.push({ role: 'user', content: text, createdAt: new Date().toISOString() });
    userInput.value = '';
    isLoading.value = true;
    lastError.value = '';
    await scrollToBottom();

    try {
      const res = await chatApi.send({
        query: text,
        collection_name: selectedCollection.value,
        llm_provider: selectedModel.value?.provider || 'local',
        llm_model: selectedModel.value?.model_id,
      });

      const reply = res.data.answer || res.data.response || res.data.message || JSON.stringify(res.data);
      const citations = normalizeCitations(res.data.citations || []);
      const images = normalizeImages(res.data.images || []);
      messages.value.push({
        role: 'assistant',
        content: String(reply),
        createdAt: new Date().toISOString(),
        citations,
        images,
        // 2026.11.06(sooyeon.choi) 추가 - 출처 사진 전체 장수
        imagesTotal: normalizeImagesTotal(res.data.images_total, images),
        logId: res.data.log_id ?? res.data.logId ?? null,
        feedback: normalizeFeedback(res.data.feedback),
      });
      if (citations.length > 0) {
        activeCitations.value = citations;
        sourcesPanelOpen.value = true;
        await nextTick();
        citationPanelRef.value?.setShowAll(true);
      }
    } catch (err) {
      console.error('질의 요청 실패:', err);
      lastError.value = TEMPORARY_ERROR_MESSAGE;
      messages.value.push({
        role: 'assistant',
        content: TEMPORARY_ERROR_MESSAGE,
        isError: true,
        createdAt: new Date().toISOString(),
      });
    } finally {
      isLoading.value = false;
      await scrollToBottom();
    }
  };

  // 2026.10.21(woojin.jung) 수정 - 텍스트·음성 질문을 동일한 스트리밍 흐름으로 전송하고 음성 메타데이터를 전달
  const sendMessageStream = async (messageOptions = null) => {
    const options = messageOptions?.inputMode ? messageOptions : {};
    const text = String(options.text ?? userInput.value).trim();
    if (!text || isChatBusy.value || isCollectionLoading.value || isSavingModel.value || !selectedCollection.value) return;

    if (selectedModel.value?.requires_api_key && !hasApiKey.value) {
      lastError.value = 'API 키를 먼저 저장해주세요. (+ 버튼 → 저장)';
      return;
    }

    // 2026.11.12(woojin.jung) 수정 - 시작 화면 추천 질문(recommended)·많이 찾는 질문(popular) 입력 경로 추가
    const inputMode = ['voice', 'recommended', 'popular'].includes(options.inputMode) ? options.inputMode : 'text';
    const voiceTranscriptionId = options.voiceTranscriptionId ?? null;
    const voiceEdited = inputMode === 'voice' && Boolean(options.voiceEdited);

    messages.value.push({
      role: 'user',
      content: text,
      createdAt: new Date().toISOString(),
      inputMode,
      voiceTranscriptionId,
      voiceEdited,
    });
    messages.value.push({ role: 'assistant', content: '', citations: [], images: [], createdAt: new Date().toISOString(), isStage: true, stage: 'searching', isStreaming: true });
    const idx = messages.value.length - 1;
    const replyMessage = messages.value[idx];
    const requestId = collectionRequestId;
    const isCurrentReply = () => requestId === collectionRequestId && messages.value[idx] === replyMessage;

    userInput.value = '';
    isLoading.value = true;
    isStreaming.value = true;
    streamingStage.value = 'searching';
    lastError.value = '';
    await scrollToBottom();

    let rawReply = '';
    let citations = [];
    let images = [];
    let imagesTotal = 0; // 2026.11.06(sooyeon.choi) 추가 - 출처 사진 전체 장수
    let renderFrame = null;

    const renderStreamingReply = async () => {
      renderFrame = null;
      if (!isCurrentReply()) return;
      replyMessage.content = rawReply;
      await scrollToBottom({ force: false });
    };

    const scheduleStreamingRender = () => {
      if (renderFrame !== null) return;
      renderFrame = window.requestAnimationFrame(renderStreamingReply);
    };

    try {
      const payload = {
        query: text,
        collection_name: selectedCollection.value,
        // 2026.06.05(sooyeon.choi) 수정 - top_k 하드코딩 제거
        //   백엔드 API 기본값(10)을 사용하여 백엔드 설정으로 제어
        //   top_k: 5,
        llm_provider: selectedModel.value?.provider || 'local',
        llm_model: selectedModel.value?.model_id,
      };

      // 2026.11.12(woojin.jung) 수정 - 직접 입력 외 경로는 input_mode로 전달 (많이 찾는 질문 집계에서 시작 화면 질문 클릭 제외)
      if (inputMode !== 'text') payload.input_mode = inputMode;
      if (inputMode === 'voice') {
        payload.voice_edited = voiceEdited;
        if (voiceTranscriptionId !== null && voiceTranscriptionId !== '') payload.voice_transcription_id = voiceTranscriptionId;
      }

      await chatStreamApi.send(payload, {
        onEvent: async (event) => {
          if (!isCurrentReply()) return;
          if (event.type === 'progress') {
            streamingStage.value = event.stage || '';
            if (!rawReply) {
              replyMessage.isStage = true;
              replyMessage.stage = event.stage || 'searching';
            }
            await scrollToBottom({ force: false });
            return;
          }

          // 2026.12.09(sooyeon.choi) 추가 - reset: 지금까지 받은 토큰을 지운다(LLM 재시도·인용 번호 정리 후 답변 재전송)
          if (event.type === 'reset') {
            rawReply = '';
            scheduleStreamingRender();
            return;
          }

          if (event.type === 'token') {
            streamingStage.value = '';
            rawReply += event.content || '';
            replyMessage.isStage = false;
            scheduleStreamingRender();
            return;
          }

          if (event.type === 'citations') {
            citations = normalizeCitations(event.data || []);
            replyMessage.citations = citations;
            return;
          }

          // 2026.10.22(woojin.jung) 수정 - SSE images 이벤트를 현재 답변에 연결해 즉시 갤러리 표시
          if (event.type === 'images') {
            images = normalizeImages(event.data || []);
            replyMessage.images = images;
            // 2026.11.06(sooyeon.choi) 추가 - images 이벤트 total(출처 사진 전체 장수)
            imagesTotal = normalizeImagesTotal(event.total, images);
            replyMessage.imagesTotal = imagesTotal;
            return;
          }

          // 2026.06.19(sooyeon.choi) 추가 - 스트리밍 로그 ID를 피드백 대상 메시지에 연결
          if (event.type === 'meta') {
            replyMessage.logId = event.log_id || null;
            return;
          }

          if (event.type === 'error') {
            throw new Error(event.message || TEMPORARY_ERROR_MESSAGE);
          }

          if (event.type === 'done') {
            return;
          }
        },
      });

      if (renderFrame !== null) {
        window.cancelAnimationFrame(renderFrame);
        renderFrame = null;
      }
      if (!isCurrentReply()) return;
      replyMessage.content = rawReply;
      replyMessage.isStage = false;
      replyMessage.isStreaming = false;
      replyMessage.citations = citations;
      replyMessage.images = images;
      replyMessage.imagesTotal = imagesTotal; // 2026.11.06(sooyeon.choi) 추가

      if (citations.length > 0) {
        activeCitations.value = citations;
        sourcesPanelOpen.value = true;
        await nextTick();
        if (isCurrentReply()) citationPanelRef.value?.setShowAll(true);
      }
    } catch (err) {
      console.error('스트리밍 질의 요청 실패:', err);
      if (renderFrame !== null) {
        window.cancelAnimationFrame(renderFrame);
        renderFrame = null;
      }
      if (!isCurrentReply()) return;
      lastError.value = TEMPORARY_ERROR_MESSAGE;
      replyMessage.isStage = false;
      replyMessage.isStreaming = false;
      replyMessage.content = TEMPORARY_ERROR_MESSAGE;
      replyMessage.isError = true;
      replyMessage.citations = [];
      replyMessage.images = [];
      replyMessage.imagesTotal = 0;
      replyMessage.logId = null;
    } finally {
      isLoading.value = false;
      isStreaming.value = false;
      streamingStage.value = '';
      await scrollToBottom({ force: false });
    }
  };

  const sendStreamingMessage = sendMessageStream;

  // 2026.11.12(woojin.jung) 추가 - 시작 화면 질문 클릭 시 바로 질문 (kind: 'recommended' | 'popular')
  const sendStartQuestion = (question, kind) => sendMessageStream({ text: question, inputMode: kind });

  // 2026.06.24(woojin.jung) 추가 - 피드백 반영 및 실패 시 이전 상태 복구
  const submitMessageFeedback = async (message, value) => {
    if (!message?.logId || message.feedbackPending) return;

    const previousFeedback = message.feedback ?? null;
    const nextFeedback = previousFeedback === value ? null : value;
    message.feedback = nextFeedback;
    message.feedbackPending = true;

    try {
      const res = await chatApi.submitFeedback(message.logId, nextFeedback);
      message.feedback = normalizeFeedback(res.data?.feedback);
      return message.feedback;
    } catch (error) {
      message.feedback = previousFeedback;
      throw error;
    } finally {
      message.feedbackPending = false;
    }
  };

  // 2026.11.05(woojin.jung) 추가 - 현재 평가에 사유·의견 저장
  const submitMessageFeedbackDetail = async (message, { reasons, comment }) => {
    if (!message?.logId || !message.feedback || message.feedbackPending) return;

    message.feedbackPending = true;
    try {
      await chatApi.submitFeedback(message.logId, message.feedback, { reasons, comment });
    } finally {
      message.feedbackPending = false;
    }
  };

  const newChat = async () => {
    if (!selectedCollection.value || isChatBusy.value || isCollectionLoading.value || isSavingModel.value) return;
    const requestId = collectionRequestId;
    isResettingChat.value = true;
    lastError.value = '';
    try {
      await chatApi.reset(selectedCollection.value);
      if (requestId !== collectionRequestId) return;
      messages.value = [];
      sourcesPanelOpen.value = false;
      selectedCitationId.value = null;
      activeCitations.value = [];
      // 2026.11.12(woojin.jung) 추가 - 새 대화 시작 화면에 최신 시작 화면 질문 표시
      await loadStartQuestions(selectedCollection.value, requestId);
    } catch {
      if (requestId === collectionRequestId) lastError.value = '대화 초기화에 실패했습니다. 잠시 후 다시 시도해 주세요.';
    } finally {
      if (requestId === collectionRequestId) isResettingChat.value = false;
    }
  };

  const logoutUser = async () => {
    await authStore.logoutAny();
    await router.replace('/login');
  };

  const openSourcesPanel = (citation, citations) => {
    activeCitations.value = citations;
    selectedCitationId.value = citation.citation_id;
    sourcesPanelOpen.value = true;
  };

  watch(
    () => route.query.access_denied,
    (val) => {
      if (val) {
        accessDeniedReason.value = String(val);
        showAccessDeniedModal.value = true;
        router.replace({ path: '/chat' });
      }
    },
    { immediate: true }
  );

  onMounted(async () => {
    await authStore.syncUser();
    await loadChatCollections();
    checkHealth();
    healthCheckTimer = window.setInterval(checkHealth, 30000);
  });

  onUnmounted(() => {
    collectionRequestId++;
    if (healthCheckTimer) window.clearInterval(healthCheckTimer);
  });

  return {
    showAccessDeniedModal,
    accessDeniedReason,
    sidebarOpen,
    sidebarCollapsed,
    userInput,
    messages,
    isLoading,
    isResettingChat,
    isChatBusy,
    isStreaming,
    streamingStage,
    streamingStatusText,
    isOnline,
    displayModelName,
    chatArea,
    lastError,
    authUser,
    chatCollections,
    selectedCollection,
    collectionsLoaded,
    isCollectionLoading,
    currentCollectionName,
    startQuestions, // 2026.11.12(woojin.jung) 추가
    sourcesPanelOpen,
    selectedCitationId,
    activeCitations,
    citationPanelRef,
    modelSelectorOpen,
    availableModels,
    selectedModel,
    hasApiKey,
    openaiApiKey,
    showApiKeyInput,
    isSavingModel,
    modelSaveError,
    selectCollection,
    selectModel,
    saveApiKey,
    sendMessage,
    sendMessageStream,
    sendStreamingMessage,
    sendStartQuestion, // 2026.11.12(woojin.jung) 추가
    submitMessageFeedback,
    submitMessageFeedbackDetail,
    newChat,
    logoutUser,
    openSourcesPanel,
    sortCitations,
  };
};
