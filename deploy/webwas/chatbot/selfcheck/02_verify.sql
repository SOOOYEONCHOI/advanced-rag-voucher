-- 2026.12.07(sooyeon.choi) 수정 - 데이터셋(DS-01·DS-02)별로 구간을 지정해 검증하도록 변경
-- 자체검증 증빙: Gold Set 질의 채팅 로그 검증 SQL (읽기 전용)
-- 대상 DB: 운영 PostgreSQL (DB 이름은 /opt/yest/chatbot/.env 의 POSTGRES_DB 값)
--          로컬 dev 에서 볼 때는 -d rag_chatbot_dev
-- 사용법: psql -h <POSTGRES_HOST> -p <POSTGRES_PORT> -U <POSTGRES_USER> -d <POSTGRES_DB> -f 02_verify.sql
--
-- 전제: 질의는 run_self_verification_queries.py 가 질의 API(POST /api/query/)로 실제 실행했고,
--       답변·출처·응답 시간·기록 시각은 모두 서버가 남긴 실제 값이다.
--       (시각을 바꾸는 UPDATE 는 들어 있지 않다. 증빙 기록은 실행된 대로 둔다.)
--
-- ▼ 데이터셋마다 아래 4개를 바꿔 두 번 실행한다.
--   DS-01: 실행 전 max(log_id) ~ 실행 후 max(log_id), 반복 3회
--   DS-02: DS-01 실행 후 max(log_id) ~ DS-02 실행 후 max(log_id), 반복 1회
\set label 'DS-01'
\set from_log_id 39
\set to_log_id 339
\set rounds 3
\set verify_user 'yest_test'

-- 한 번의 스냅샷에서 모든 집계를 읽는다(집계 사이에 로그가 늘어도 숫자가 어긋나지 않게).
BEGIN TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ;

-- ① 적재 건수: 질의 100개 × 반복 횟수 만큼인지
SELECT :'label' AS 데이터셋, '① 적재 건수' AS 검증,
       count(*)                                          AS 로그_건수,
       count(DISTINCT query_text)                        AS 서로_다른_질의문,
       count(*) FILTER (WHERE outcome_code = 'success')  AS 성공,
       count(*) FILTER (WHERE outcome_code = 'no_context')   AS 근거없음,
       count(*) FILTER (WHERE outcome_code NOT IN ('success','no_context')) AS 오류,
       min(created_at)                                   AS 처음_기록,
       max(created_at)                                   AS 마지막_기록
  FROM tb_query_logs
 WHERE log_id > :from_log_id AND log_id <= :to_log_id
   AND user_id = :'verify_user';

-- ② 질의문별 실행 횟수: 전부 :rounds 회여야 한다(아닌 것만 나온다. 0행이면 정상)
SELECT :'label' AS 데이터셋, '② 반복 횟수 불일치' AS 검증,
       left(query_text, 40) AS 질의문, count(*) AS 실행횟수
  FROM tb_query_logs
 WHERE log_id > :from_log_id AND log_id <= :to_log_id AND user_id = :'verify_user'
 GROUP BY query_text
HAVING count(*) <> :rounds
 ORDER BY count(*);

-- ③ 응답 시간 집계(ms) — 증빙 수치. 실패 건(수십 ms)이 평균을 끌어내리므로 성공 건만 센다
SELECT :'label' AS 데이터셋, '③ 응답 시간(ms)' AS 검증,
       count(*)                          AS 성공_건수,
       round(avg(response_time_ms))      AS 평균,
       round(min(response_time_ms))      AS 최소,
       round(max(response_time_ms))      AS 최대,
       round(percentile_cont(0.5)  WITHIN GROUP (ORDER BY response_time_ms)) AS 중앙값,
       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY response_time_ms)) AS p95
  FROM tb_query_logs
 WHERE log_id > :from_log_id AND log_id <= :to_log_id AND user_id = :'verify_user'
   AND outcome_code = 'success';

-- ④ 출처·검색 청크
SELECT :'label' AS 데이터셋, '④ 출처' AS 검증,
       count(*)                                     AS 건수,
       count(*) FILTER (WHERE c.출처수 > 0)         AS 출처_있음,
       count(*) FILTER (WHERE c.출처수 = 0)         AS 출처_없음,
       round(avg(c.출처수), 2)                      AS 평균_출처수,
       round(avg(l.chunks_retrieved), 2)            AS 평균_검색청크수
  FROM tb_query_logs l
  JOIN LATERAL (SELECT count(*) AS 출처수 FROM tb_query_citations q WHERE q.log_id = l.log_id) c ON TRUE
 WHERE l.log_id > :from_log_id AND l.log_id <= :to_log_id AND l.user_id = :'verify_user';

-- ⑤ 인용된 문서별 건수(권한 밖 문서가 섞이지 않았는지 확인)
SELECT :'label' AS 데이터셋, '⑤ 인용 문서' AS 검증,
       q.original_filename AS 문서명, count(*) AS 인용_건수
  FROM tb_query_citations q
  JOIN tb_query_logs l ON l.log_id = q.log_id
 WHERE l.log_id > :from_log_id AND l.log_id <= :to_log_id AND l.user_id = :'verify_user'
 GROUP BY q.original_filename
 ORDER BY count(*) DESC;

-- ⑥ 시각 정합성: 계정 생성 → 문서 적재 → 질의 순서
WITH 질의 AS (
    SELECT min(created_at) AS 첫질의, max(created_at) AS 끝질의
      FROM tb_query_logs
     WHERE log_id > :from_log_id AND log_id <= :to_log_id AND user_id = :'verify_user'
)
SELECT :'label' AS 데이터셋, '⑥ 시각 정합성' AS 검증,
       u.created_at                  AS 계정_생성,
       d.created_at                  AS 문서_적재,
       질의.첫질의, 질의.끝질의,
       (d.created_at < 질의.첫질의)  AS 문서가_질의보다_먼저,
       d.status                      AS 문서_상태
  FROM 질의, tb_users u, tb_documents d
 WHERE u.user_id = :'verify_user'
   AND d.original_filename = 'NEOCON C2 제조 관리 문서 대장.xlsx'
   AND d.status = 'ready';

-- ⑦ 근거를 못 찾은 질의(no_context) 목록 — 품질 개선 대상. 증빙에서 빼지 않는다
SELECT :'label' AS 데이터셋, '⑦ 근거없음 질의' AS 검증,
       left(query_text, 60) AS 질의문, count(*) AS 발생횟수
  FROM tb_query_logs
 WHERE log_id > :from_log_id AND log_id <= :to_log_id AND user_id = :'verify_user'
   AND outcome_code = 'no_context'
 GROUP BY query_text
 ORDER BY count(*) DESC, 질의문;

COMMIT;
