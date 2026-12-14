# 운영 Qdrant 미등록 데이터 정리 절차 v1.0 (2026-12-01)

> 대상: 운영 WAS(`chatbot_backend`) + Vector DB(`chatbot_qdrant`). **실행은 사용자가 한다**(Claude는 운영 서버에 접속하지 않음, CLAUDE.md 절대 규칙 2).
> 서버 주소·DB 이름 실제 값은 `deploy/운영설정_목록.md`를 본다. 이 문서에는 자리표시(`<…>`)만 쓴다.

## 1. 무엇을 정리하나

검색 데이터는 Qdrant에, 문서·대화 주제 목록과 사진 정보는 PostgreSQL에 따로 있다. 둘이 어긋나면 **DB에 없는 문서가 검색에 섞이고, 그 문서 근거로 답하면 사진이 나오지 않는다**(사진은 DB에서 찾음). 검색의 버전 필터는 DB에 있는 문서만 알기 때문에 이런 데이터를 걸러내지 못한다.

| 정리 대상 | 처리 |
|---|---|
| `tb_collections`에 없는 Qdrant 컬렉션 | 컬렉션 삭제 |
| 등록된 컬렉션 안에서 `tb_documents`에 행이 없거나 삭제 표시(`deleted_at`)된 문서의 데이터 | 그 문서의 포인트 삭제 |

**어떻게 생기나**
- DB를 새로 만들거나 옮겼는데 Qdrant는 그대로 둔 경우. 같은 이름으로 대화 주제를 다시 만들면 예전 데이터를 이어받았다(2026-12-01부터는 생성 거부, §5).
- 적재가 실패한 뒤 Qdrant 삭제까지 실패한 경우(드묾, 로그 `vector_delete=failed`).
- 화면의 문서 삭제·대화 주제 삭제는 Qdrant를 먼저 지우고 남은 개수까지 확인한 뒤 DB를 지우므로, 정상이라면 남지 않는다.

## 2. 먼저 확인 (읽기만)

새 판 배포 이후에는 백엔드가 기동할 때 불일치 건수를 로그에 남긴다.

```bash
# WAS
sudo docker logs chatbot_backend 2>&1 | grep qdrant_consistency | tail -3
#  status=ok        → 정리할 것 없음
#  status=mismatch  → collections=… documents=… points=… (아래 3절 진행)
```

> 기동 직후 적재가 이어서 돌고 있으면 적재 중인 문서도 건수에 섞인다. 정리 도구는 적재 중이면 실행을 거부하므로 안전하다.

## 3. 정리 순서

### 3.1 사전 조건
- 이 절차가 들어간 판(2026-12-01 이후 묶음)이 WAS에 배포되어 있어야 한다(`scripts/cleanup_qdrant_unregistered.py` 포함).
- 사용자가 적은 시간대에 한다. 정리하는 동안 새 문서를 등록하지 않는다.

### 3.2 미리보기 (아무것도 지우지 않음)
```bash
# WAS (sychoi)
sudo docker exec chatbot_backend python scripts/cleanup_qdrant_unregistered.py --database <운영 DB 이름>
```
- 출력은 `컬렉션 삭제: …` / `포인트 삭제: <컬렉션> / document_id=… / N개` 줄과 마지막 `[planned]` 줄이다.
- `[refused] 적재 작업 N건이 대기·실행 중 …`이면 적재가 끝난 뒤 다시 실행한다.
- `[refused] DB 이름 … dev 전용`이면 `--database` 값이 실제 DB 이름과 다른 것이다.
- `[nothing]`이면 끝이다.

**목록을 확인한다.** 지우면 안 되는 컬렉션(다른 시스템이 같은 Qdrant를 쓰는 경우 등)이 있으면 멈추고 담당자와 상의한다.

### 3.3 스냅샷 백업 (Vector DB 서버)
미리보기에 나온 컬렉션마다 스냅샷을 만든다. 파일은 `/mnt/a/chatbot/qdrant/snapshots/<컬렉션>/`에 생긴다.

```bash
# Vector DB (sychoi) — 이름에 공백·한글이 있으면 URL 인코딩이 필요하므로 python으로 호출
for name in "<컬렉션1>" "<컬렉션2>"; do
  python3 -c 'import sys,urllib.parse,urllib.request; n=urllib.parse.quote(sys.argv[1]); print(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:6333/collections/{n}/snapshots", method="POST")).read().decode())' "$name"
done
sudo ls -l /mnt/a/chatbot/qdrant/snapshots/*/
```
- 디스크 여유를 먼저 본다(`df -h /mnt/a`). 스냅샷은 컬렉션 크기만큼 든다.

### 3.4 정리 실행
```bash
# WAS (sychoi)
sudo docker exec chatbot_backend python scripts/cleanup_qdrant_unregistered.py --database <운영 DB 이름> --apply
```
마지막 줄이 `[applied] Qdrant 미등록 데이터를 정리했습니다.`이면 끝이다.

### 3.5 확인
```bash
# WAS
sudo docker exec chatbot_backend python scripts/cleanup_qdrant_unregistered.py --database <운영 DB 이름>   # [nothing]
# Vector DB
curl -s http://127.0.0.1:6333/collections; echo
```
채팅 화면에서 평소 질문 2~3개로 답변·사진·출처가 나오는지 본다.

## 4. 되돌리기 (스냅샷 복구)
```bash
# Vector DB — 지운 컬렉션 또는 포인트를 지운 컬렉션을 스냅샷으로 되돌린다(그 컬렉션 전체가 스냅샷 시점으로 돌아감)
curl -s -X PUT "http://127.0.0.1:6333/collections/<URL 인코딩한 컬렉션 이름>/snapshots/recover" \
  -H 'Content-Type: application/json' \
  -d '{"location":"file:///qdrant/snapshots/<컬렉션>/<스냅샷 파일>"}'
```
복구가 끝나면 3.2 미리보기를 다시 돌려 정리 전 목록으로 돌아왔는지 본다. 이상이 없으면 스냅샷 파일은 일주일 뒤 지운다.

## 5. 재발 방지 (2026-12-01 반영, 설정 이름만)

| 항목 | 설정 | 기본 | 내용 |
|---|---|---|---|
| 대화 주제 생성 시 남은 데이터 거부 | `QDRANT_REJECT_LEFTOVER_COLLECTION` | true | Qdrant에 같은 이름 컬렉션이 데이터와 함께 남아 있으면 생성을 거부(409)하고 정리를 안내한다. 비어 있으면 그대로 이어 쓴다. false면 예전처럼 이어 쓴다 |
| 기동 시 불일치 경고 | `QDRANT_STARTUP_CONSISTENCY_CHECK` | true | 읽기만 하고 건수를 로그(`event=qdrant_consistency`)에 남긴다 |
| 적재 실패 시 Qdrant 삭제 확인 | – | – | 삭제가 실패하면 `vector_delete=failed` 오류 로그를 남긴다(정리 도구 대상) |
| DB 재생성·이관 | – | – | **운영 DB를 새로 만들거나 옮기면 그 직후 이 절차를 실행한다.** dev 컨테이너만 빈 DB 기동 시 자동 정리(`DEV_RESET_QDRANT_ON_FRESH_DB`), 운영은 자동 정리 없음 |
