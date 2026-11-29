"""엑셀 시각 요소 보강 (2026.11.26(sooyeon.choi) 추가 - 흐름도 VLM 보강, R3-4).

설계: ``docs/design/흐름도_VLM_보강_설계_v0.2.md``.
excel_ingest(추출 규칙)는 수정하지 않고 ``parse_workbook()`` 결과를 후처리한다(절대 규칙 5).
처리 종류(kind)별 처리기를 두며, 1단계는 ``flowchart``의 L1 좌표 보강만 구현한다.
"""
