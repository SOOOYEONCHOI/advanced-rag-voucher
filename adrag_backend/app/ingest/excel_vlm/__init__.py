"""엑셀 시각 요소 보강.

설계: ``docs/design/흐름도_VLM_보강_설계_v0.2.md``.
excel_ingest(추출 규칙)는 수정하지 않고 ``parse_workbook()`` 결과를 후처리한다.
처리 종류(kind)별 처리기를 두며, 현재는 ``flowchart``의 L1 좌표 보강만 구현한다.
"""
