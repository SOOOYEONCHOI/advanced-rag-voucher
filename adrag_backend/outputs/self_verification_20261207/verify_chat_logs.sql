-- 2026.12.07(sooyeon.choi) 추가 - 자체 검증 증빙: Gold Set DS-01 질의 300건 채팅 로그 검증 SQL
-- 대상 DB: rag_chatbot_dev (로컬 dev). 운영 DB에서 실행하지 않는다.
-- 사용법: psql -U rag_chatbot -d rag_chatbot_dev -f verify_chat_logs.sql
--
-- 전제: 질의는 scripts/run_self_verification_queries.py 가 운영 질의 API(POST /api/query/)로
--       실제 실행했고, 답변·출처·응답 시간·기록 시각은 모두 서버가 남긴 실제 값이다.
--       (시각을 바꾸는 UPDATE는 포함하지 않는다. 증빙 기록을 사후에 고치지 않기 위한 것이다.)
--
-- :baseline_log_id 보다 큰 log_id 가 이번 실행분이다. 실행 전 max(log_id) 값을 넣는다.
\set baseline_log_id 39
\set verify_user 'yest_test'

-- 한 번의 스냅샷에서 모든 집계를 읽는다(집계 사이에 로그가 늘어나도 숫자가 어긋나지 않게).
BEGIN TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ;

-- ① 적재 건수: 질의 100개 × 3회 = 300건인지
SELECT '① 적재 건수' AS 검증,
       count(*)                                   AS 로그_건수,
       count(DISTINCT query_text)                 AS 서로_다른_질의문,
       count(*) FILTER (WHERE outcome_code = 'success') AS 성공,
       count(*) FILTER (WHERE outcome_code <> 'success') AS 실패,
       min(created_at)                            AS 처음_기록,
       max(created_at)                            AS 마지막_기록
  FROM tb_query_logs
 WHERE log_id > :baseline_log_id
   AND user_id = :'verify_user';

-- ② 질의문별 실행 횟수: 100개 전부 정확히 3회여야 한다(3회가 아닌 질의문만 나온다)
SELECT '② 3회 미달·초과 질의문' AS 검증, left(query_text, 40) AS 질의문, count(*) AS 실행횟수
  FROM tb_query_logs
 WHERE log_id > :baseline_log_id AND user_id = :'verify_user'
 GROUP BY query_text
HAVING count(*) <> 3
 ORDER BY count(*);

-- ③ 응답 시간 집계(ms) — 증빙 수치
SELECT '③ 응답 시간(ms)' AS 검증,
       count(*)                          AS 건수,
       round(avg(response_time_ms))      AS 평균,
       round(min(response_time_ms))      AS 최소,
       round(max(response_time_ms))      AS 최대,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY response_time_ms)) AS 중앙값,
       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY response_time_ms)) AS p95
  FROM tb_query_logs
 WHERE log_id > :baseline_log_id AND user_id = :'verify_user';

-- ④ 출처·검색 청크: 출처가 하나도 없는 응답이 있는지
SELECT '④ 출처' AS 검증,
       count(*)                                        AS 건수,
       count(*) FILTER (WHERE c.출처수 > 0)            AS 출처_있음,
       count(*) FILTER (WHERE c.출처수 = 0)            AS 출처_없음,
       round(avg(c.출처수), 2)                         AS 평균_출처수,
       round(avg(l.chunks_retrieved), 2)               AS 평균_검색청크수
  FROM tb_query_logs l
  JOIN LATERAL (
        SELECT count(*) AS 출처수 FROM tb_query_citations q WHERE q.log_id = l.log_id
       ) c ON TRUE
 WHERE l.log_id > :baseline_log_id AND l.user_id = :'verify_user';

-- ⑤ 인용된 문서별 건수(권한 밖 문서가 섞이지 않았는지 눈으로 확인)
SELECT '⑤ 인용 문서' AS 검증, q.original_filename AS 문서명, count(*) AS 인용_건수
  FROM tb_query_citations q
  JOIN tb_query_logs l ON l.log_id = q.log_id
 WHERE l.log_id > :baseline_log_id AND l.user_id = :'verify_user'
 GROUP BY q.original_filename
 ORDER BY count(*) DESC;

-- ⑥ 시각 정합성: 계정 생성 → 문서 적재 → 질의 순서가 맞는지
WITH 질의 AS (
    SELECT min(created_at) AS 첫질의, max(created_at) AS 끝질의
      FROM tb_query_logs
     WHERE log_id > :baseline_log_id AND user_id = :'verify_user'
)
SELECT '⑥ 시각 정합성' AS 검증,
       u.created_at                      AS 계정_생성,
       d.created_at                      AS 문서_적재,
       질의.첫질의, 질의.끝질의,
       (u.created_at < d.created_at)     AS 계정이_문서보다_먼저,
       (d.created_at < 질의.첫질의)      AS 문서가_질의보다_먼저,
       d.status                          AS 문서_상태
  FROM 질의,
       tb_users u,
       tb_documents d
 WHERE u.user_id = :'verify_user'
   AND d.original_filename = 'NEOCON C2 제조 관리 문서 대장.xlsx'
   AND d.status = 'ready';

-- ⑦ 증빙용 상세(질의별 응답·출처·응답 시간) — 앞 20행만 확인용
SELECT l.log_id, l.created_at AS 기록시각,
       left(l.query_text, 30)  AS 질의문,
       round(l.response_time_ms) AS 응답시간_ms,
       length(l.answer_text)   AS 답변_길이,
       l.chunks_retrieved      AS 검색청크,
       string_agg(DISTINCT q.original_filename, ', ') AS 출처
  FROM tb_query_logs l
  LEFT JOIN tb_query_citations q ON q.log_id = l.log_id
 WHERE l.log_id > :baseline_log_id AND l.user_id = :'verify_user'
 GROUP BY l.log_id, l.created_at, l.query_text, l.response_time_ms, l.answer_text, l.chunks_retrieved
 ORDER BY l.log_id
 LIMIT 20;

COMMIT;
