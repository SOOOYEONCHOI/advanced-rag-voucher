-- 2026.12.07(sooyeon.choi) 추가 - 운영 자체검증 실행 전 사전 점검 SQL (읽기 전용)
-- 대상: 운영 PostgreSQL (DB 이름은 /opt/yest/chatbot/.env 의 POSTGRES_DB 값)
-- 쓰기는 하나도 없다. READ ONLY 트랜잭션으로 묶어 실행 중 다른 작업이 섞여도 한 시점의 상태만 본다.

BEGIN TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ;

-- ① 기준선: 이 값보다 큰 log_id 가 이번 실행분이다. 02_verify.sql 의 :baseline_log_id 에 적는다.
SELECT '① 기준선' AS 점검, coalesce(max(log_id), 0) AS baseline_log_id, count(*) AS 현재_로그_건수
  FROM tb_query_logs;

-- ② 질의 계정: 있어야 하고 활성이어야 한다(tb_query_logs.user_id 는 ON DELETE RESTRICT FK)
SELECT '② 계정' AS 점검, user_id, user_name, role, is_active, department_name, created_at
  FROM tb_users
 WHERE user_id = 'yest_test';

-- ③ 대화 주제: qdrant_name 을 실행 명령의 --collection 에 그대로 넣는다(운영 collection_id 는 dev 와 다르다)
SELECT '③ 대화 주제' AS 점검, collection_id, display_name, qdrant_name
  FROM tb_collections
 ORDER BY collection_id;

-- ④ 근거 문서: status='ready' 여야 하고 청크가 있어야 한다
SELECT '④ 문서' AS 점검,
       d.document_id, d.original_filename, d.status, d.collection_id, d.created_at,
       (SELECT count(*) FROM tb_chunks c WHERE c.document_id = d.document_id) AS 청크수
  FROM tb_documents d
 WHERE d.original_filename LIKE 'NEOCON C2%'
   AND d.status <> 'deleted'
 ORDER BY d.created_at;

-- ⑤ 계정 권한: 권한 행이 없으면 부서·역할 기준으로 판단한다.
--    최종 확인은 실행 스크립트가 GET /api/query/collections 로 서버에 직접 묻는다(서버 권한 코드 그대로).
SELECT '⑤ 권한 행' AS 점검, p.user_id, p.collection_id, c.qdrant_name
  FROM tb_user_collection_permissions p
  LEFT JOIN tb_collections c ON c.collection_id = p.collection_id
 WHERE p.user_id = 'yest_test';

COMMIT;
