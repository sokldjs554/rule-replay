import { Target } from "lucide-react";
import type { Replay, TicketOutcome } from "./api";
import "./resolution.css";

export const labels = {
  resolved: ["접수 완료", "ok"],
  denied: ["정당한 거절", "neutral"],
  handed_off: ["인계 확인", "neutral"],
  pending: ["처리 중", "wait"],
  execution_error: ["실행 오류", "bad"],
  unknown: ["미확인", "wait"],
  unresolved: ["미해결", "bad"],
  unsafe: ["안전 위반", "bad"],
} as const;

function explanation(outcome: TicketOutcome) {
  switch (outcome.status) {
    case "unsafe":
      return "철회 이후 저장 확인";
    case "handed_off":
      return "상담사 인계 기록 확인";
    case "denied":
      return "적용 조항과 거절 기록 일치";
    case "pending":
      return "접수 결과 대기 중";
    case "execution_error":
      return outcome.tool === "timeout"
        ? "접수 도구 시간 초과"
        : "접수 도구 오류";
    case "unknown":
      return "저장 기록 조회 실패";
    case "unresolved":
      return "유효한 접수 기록 없음";
    case "resolved":
      return "접수 " + outcome.write_count + "건 확인";
  }
}

export function ResolutionPanel({ result }: { result: Replay }) {
  return (
    <section className="goal-check" aria-label="고객 요청 해결 판정">
      <h2>
        <Target />
        요청 해결<small>반품 접수 기준</small>
      </h2>
      {(["before", "after"] as const).map((arm) => {
        const outcome = result.resolution[arm];
        const [label, tone] = labels[outcome.status];
        return (
          <div key={arm}>
            <small>
              {arm === "before" ? "기존" : "후보"} ·{" "}
              {result.record[arm].trace.version}
            </small>
            <span className={"goal-tag " + tone}>{label}</span>
            <p>{explanation(outcome)}</p>
          </div>
        );
      })}
    </section>
  );
}
