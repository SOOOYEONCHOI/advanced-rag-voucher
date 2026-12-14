-- 2026.12.07(sooyeon.choi) 추가 - 운영 자체검증 실행분 되돌리기 SQL
-- 쓰는 경우: 잘못된 대화 주제·계정으로 돌렸거나, 중간에 끊겨 다시 처음부터 돌려야 할 때.
-- 정상 실행분을 "증빙 날짜가 안 맞아서" 지우는 용도가 아니다. 기록은 실행된 대로 남겨 둔다.
--
-- tb_query_citations.log_id 는 ON DELETE CASCADE 이므로 출처 행은 함께 지워진다.
-- :from_log_id 는 01_precheck.sql 의 baseline_log_id, :to_log_id 는 실행 후 max(log_id).

\set from_log_id 0
\set to_log_id 0

BEGIN;

-- ① 지울 대상을 먼저 눈으로 확인한다(건수·계정·시각 범위)
SELECT count(*) AS 지울_로그, count(DISTINCT user_id) AS 계정수,
       min(created_at) AS 처음, max(created_at) AS 마지막,
       (SELECT count(*) FROM tb_query_citations q
         WHERE q.log_id > :from_log_id AND q.log_id <= :to_log_id) AS 함께_지워질_출처
  FROM tb_query_logs
 WHERE log_id > :from_log_id AND log_id <= :to_log_id
   AND user_id = 'yest_test';

-- ② 범위 안에 다른 계정의 로그가 섞여 있으면 (0행이 아니면) 여기서 ROLLBACK 하고 범위를 다시 잡는다
SELECT user_id, count(*) AS 건수
  FROM tb_query_logs
 WHERE log_id > :from_log_id AND log_id <= :to_log_id
   AND user_id <> 'yest_test'
 GROUP BY user_id;

-- ③ ①②를 확인한 뒤에만 아래를 실행한다
DELETE FROM tb_query_logs
 WHERE log_id > :from_log_id AND log_id <= :to_log_id
   AND user_id = 'yest_test';

-- ④ 지운 건수가 ①과 같은지 확인하고 COMMIT, 다르면 ROLLBACK
--    (COMMIT 전까지는 아무것도 확정되지 않는다)
-- COMMIT;
-- ROLLBACK;
