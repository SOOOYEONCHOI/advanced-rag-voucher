import DOMPurify from 'dompurify';
import { marked } from 'marked';

marked.setOptions({
  breaks: true,
  gfm: true,
});

export const escapeHtml = (value = '') => String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

const markdownTags = [
  'a', 'blockquote', 'br', 'code', 'del', 'em', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr', 'i', 'img', 'li',
  'ol', 'p', 'pre', 's', 'strong', 'table', 'tbody', 'td', 'th', 'thead', 'tr', 'ul',
];

const markdownAttributes = ['align', 'alt', 'colspan', 'href', 'rowspan', 'src', 'start', 'title'];

export const sanitizeMarkdown = (html, { tags = [], attributes = [], fragment = false } = {}) =>
  DOMPurify.sanitize(html, {
    ALLOWED_TAGS: [...markdownTags, ...tags],
    ALLOWED_ATTR: [...markdownAttributes, ...attributes],
    ALLOW_DATA_ATTR: false,
    RETURN_DOM_FRAGMENT: fragment,
  });

const parseAnswer = (text) => sanitizeMarkdown(marked.parse(String(text ?? '')), { fragment: true });

export const markdownPlainText = (text) => parseAnswer(text).textContent.trim();

export const sortCitations = (citations = []) => [...citations].sort((a, b) => (parseInt(a.citation_id) || 0) - (parseInt(b.citation_id) || 0));

// 동일한 문서는 한 번만 표시하고, 선택 가능한 페이지 목록을 함께 구성한다.
// 2026.07.10(sooeyon.choi) 추가 - 매핑된 매뉴얼 citation은 표시용 원본 PDF 기준 파일명/페이지 사용
export const citationDisplayFilename = (citation) =>
  citation?.manual_display_mapped
    ? citation.display_filename || citation.original_filename || citation.document_name || '문서명 없음'
    : citation?.original_filename || citation?.document_name || '문서명 없음';

export const citationDisplayPage = (citation) => (citation?.manual_display_mapped ? citation.display_page_number : citation?.page_number);

export const groupCitationsByDocument = (citations = []) => {
  const groups = new Map();

  sortCitations(citations).forEach((citation) => {
    const displayFilename = citationDisplayFilename(citation);
    const displayPage = citationDisplayPage(citation);
    const documentKey = String(displayFilename).trim().toLocaleLowerCase('ko-KR');
    if (!groups.has(documentKey)) {
      groups.set(documentKey, { key: documentKey, filename: displayFilename, pages: [] });
    }

    const group = groups.get(documentKey);
    const pageKey = displayPage == null ? `citation-${citation.citation_id}` : `page-${displayPage}`;
    if (!group.pages.some((item) => item.pageKey === pageKey)) {
      group.pages.push({ pageKey, citation });
    }
  });

  return [...groups.values()].map((group) => ({
    ...group,
    pages: group.pages.sort((a, b) => {
      const pageA = Number(citationDisplayPage(a.citation));
      const pageB = Number(citationDisplayPage(b.citation));
      if (Number.isFinite(pageA) && Number.isFinite(pageB)) return pageA - pageB;
      if (Number.isFinite(pageA)) return -1;
      if (Number.isFinite(pageB)) return 1;
      return (parseInt(a.citation.citation_id) || 0) - (parseInt(b.citation.citation_id) || 0);
    }),
  }));
};

const answerMarker = /\[(\d+)\]|\[IMG:([A-Za-z0-9_-]{1,160})\]|(?<![[\w])img:([A-Za-z0-9_-]{1,160})/gi;

export const renderInlineCitations = (text, citations = [], renderPending = false, selectedCitationId = null, images = []) => {
  const answer = parseAnswer(text);
  if (text) {
    const walker = document.createTreeWalker(answer, NodeFilter.SHOW_TEXT);
    const textNodes = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.parentElement?.closest('a, code, pre')) textNodes.push(node);
    }

    for (const node of textNodes) {
      const replacement = document.createDocumentFragment();
      let offset = 0;
      for (const match of node.data.matchAll(answerMarker)) {
        const [marker, citationNumber, tagRef, bareRef] = match;
        const index = match.index;
        replacement.append(node.data.slice(offset, index));
        offset = index + marker.length;

        if (citationNumber !== undefined) {
          const id = Number(citationNumber);
          const available = citations.some((citation) => String(citation.citation_id) === String(id));
          if (!available && !renderPending) {
            replacement.append(marker);
            continue;
          }
          const citation = document.createElement(available ? 'button' : 'span');
          citation.className = 'inline-citation';
          citation.textContent = marker;
          citation.classList.toggle('active', selectedCitationId != null && String(selectedCitationId) === String(id));
          if (available) {
            citation.type = 'button';
            citation.dataset.citationId = String(id);
          } else {
            citation.classList.add('pending');
          }
          replacement.append(citation);
          continue;
        }

        const imageIndex = images.findIndex((image) => image?.ref === (tagRef || bareRef));
        if (imageIndex < 0 && !renderPending) continue;
        const image = document.createElement(imageIndex >= 0 ? 'button' : 'span');
        const icon = document.createElement('i');
        icon.className = 'fa-regular fa-image';
        image.className = 'image-ref';
        image.append(icon);
        if (imageIndex >= 0) {
          const number = imageIndex + 1;
          image.type = 'button';
          image.dataset.imageIndex = String(imageIndex);
          image.title = '사진 ' + number + ' 원본 보기';
          image.append(' ' + number);
        } else {
          image.classList.add('pending');
        }
        replacement.append(image);
      }
      if (offset) {
        replacement.append(node.data.slice(offset));
        node.replaceWith(replacement);
      }
    }
  }

  const output = document.createElement('template');
  output.content.append(answer);
  return output.innerHTML;
};

// 엑셀 출처 범위를 화면용으로 바꾼다. 행 범위("13:13", "5:12")는 "13행"·"5~12행", 셀 범위("B5:F9")는 그대로 둔다.
// 저장값("시작:끝")은 시트 미리보기·사진 보충 조회가 그대로 쓰므로 표시할 때만 바꾼다.
export const formatSourceRange = (range) => {
  const text = String(range ?? '').trim();
  const match = text.match(/^(\d+)\s*:\s*(\d+)$/);
  if (!match) return text;
  const [start, end] = [Number(match[1]), Number(match[2])].sort((a, b) => a - b);
  return start === end ? `${start}행` : `${start}~${end}행`;
};

export const formatFileSize = (bytes) => {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
};

export const formatTime = (value) => {
  if (!value) return '-';

  const raw = String(value).trim();
  const match = raw.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})/);

  return match ? `${match[1]} ${match[2]}` : raw;
};

export const docTypeLabel = (type) => {
  const map = { law: '법령', manual: '매뉴얼', general: '일반', spreadsheet: '스프레드시트', drawing: '도면' };
  return map[type] || type || '-';
};
export const docTypeSourceLabel = (source) => {
  const map = {
    user_selected: '사용자 선택',
    auto_detected: '자동 감지',
    file_extension: '파일 확장자',
  };
  return map[source] || source || '-';
};

// 서버 내부 파서 식별자를 문서 목록에 노출할 사용자용 이름으로 변환한다.
export const parserTypeLabel = (type) => {
  const map = {
    excel_ingest: '엑셀 처리기',
    drawing_ingest: '도면 처리기',
  };
  return map[type] || type || '-';
};
