"""합성 예제. 입력 순서는 회차 순서와 다를 수 있다."""

from consistency import Trial, analyze_consistency

CASES = ("A", "B", "C", "D")
TRIALS = (
    Trial("B", 2, "승인", "fail"),
    Trial("A", 1, "거절", "pass"),
    Trial("C", 1, "승인", "pass"),
    Trial("A", 3, "거절", "pass"),
    Trial("B", 1, "승인", "pass"),
    Trial("C", 2, "검토", "unknown"),
    Trial("A", 2, "거절", "pass"),
    Trial("B", 3, "승인", "pass"),
)

if __name__ == "__main__":
    print("예정 사례", *CASES)
    for trial in TRIALS:
        print(trial.case_id, trial.repeat, trial.decision, trial.status)
    try:
        print(analyze_consistency(CASES, TRIALS, 3))
    except NotImplementedError:
        print("실습 15 · 미구현")
