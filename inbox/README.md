# inbox (0토큰 우체통 · v1.58)

`#20` 규칙에 따라 일반 배치 diff·단건 수동 완료는 클론 방 호출 대신 `inbox/{team}.jsonl` (`gomaji.jsonl`, `dalgaji.jsonl`, `yongaji.jsonl`, `songaji.jsonl`)에 1줄씩 Push 적재합니다.
허브의 0토큰 `check.sh`가 신규 라인을 감지해 자동 병합(`apply_diff.py`)하며, 충돌·에러·당첨·규칙 변경 시에만 본체를 호출합니다.
