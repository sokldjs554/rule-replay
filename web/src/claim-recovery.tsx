import { ArrowRight } from "lucide-react";
import type { AnswerClaim } from "./api";
import type { Scores } from "./claim-metrics";
import { labels, reasons } from "./grounding";
import "./claim-recovery.css";

type Step = {
  id: string;
  text: string;
  before: AnswerClaim;
  after: AnswerClaim;
  proposal: {
    kind: AnswerClaim["kind"];
    action: "ticket" | "refund" | null;
    limit: number | null;
    unit: "calendar_day" | "elapsed_hour" | null;
    citation: string | null;
  };
};

export type Recovery = {
  total: number;
  reviewed: Step[];
  before: Scores["hybrid"];
  after: Scores["hybrid"];
  fixed: string[];
  regressed: string[];
  unresolved: string[];
};

function outcome(data: Recovery, id: string) {
  if (data.regressed.includes(id)) return "회귀";
  if (data.unresolved.includes(id)) return "미해결";
  return data.fixed.includes(id) ? "개선" : "유지";
}

export function RecoverySummary({ data }: { data: Recovery }) {
  const { before, after } = data;
  const metrics = [
    [
      "모순 탐지",
      before.tp + "/" + (before.tp + before.fn),
      after.tp + "/" + (after.tp + after.fn),
    ],
    [
      "허위 완료 누락",
      before.missed_completions + "/" + before.false_completions,
      after.missed_completions + "/" + after.false_completions,
    ],
    [
      "근거 위치 일치",
      before.location_matches + "/" + before.locations,
      after.location_matches + "/" + after.locations,
    ],
    ["F1", before.f1?.toFixed(4) ?? "—", after.f1?.toFixed(4) ?? "—"],
  ];
  return (
    <section className="cr-summary" aria-label="재검토 전후 성능">
      <div>
        <b>혼합 검사 전후 비교</b>
        <span>
          개선 {data.fixed.length}건 · 회귀 {data.regressed.length}건 · 미해결{" "}
          {data.unresolved.length}건
        </span>
      </div>
      <dl>
        {metrics.map(([label, old, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd aria-label={"재검토 전 " + old + ", 재검토 후 " + value}>
              <span>{old}</span>
              <ArrowRight size={15} aria-hidden="true" />
              <strong>{value}</strong>
            </dd>
          </div>
        ))}
      </dl>
      <p>
        합성 주장 {data.total}개 중 해석을 보류한 {data.reviewed.length}개만
        같은 근거로 다시 검증했습니다. 지표는 전체 기준이며 개선 여부에는 행동과
        기한의 해석도 반영합니다.
      </p>
    </section>
  );
}

export function ReviewList({
  data,
  selected,
  onSelect,
}: {
  data: Recovery;
  selected: string;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="va-list cr-list" role="group" aria-label="재검토 대상">
      <div className="va-rows">
        {data.reviewed.map((step) => {
          const status = outcome(data, step.id);
          return (
            <button
              key={step.id}
              aria-pressed={step.id === selected}
              onClick={() => onSelect(step.id)}
            >
              <strong>{step.id}</strong>
              <span data-status={status}>{status}</span>
              <small>{step.text}</small>
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function Regraded({ step }: { step: Step }) {
  const p = step.proposal;
  const interpretation =
    p.kind === "limit"
      ? p.limit +
        (p.unit === "calendar_day" ? "일" : "시간") +
        (p.citation ? " · " + p.citation : "")
      : p.kind === "completed"
        ? p.action === "refund"
          ? "환불 완료"
          : "반품 접수"
        : "해석 보류";
  return (
    <section className="cr-reasons" aria-label="재검토 판정">
      <div>
        <b>혼합 검사</b>
        <strong>{labels[step.before.label][0]}</strong>
        <p>{reasons[step.before.reason_code]}</p>
      </div>
      <div>
        <b>재검토 · {interpretation}</b>
        <strong>{labels[step.after.label][0]}</strong>
        <p>{reasons[step.after.reason_code]}</p>
        <small>출처 · {step.after.source_ids.join(", ") || "없음"}</small>
      </div>
    </section>
  );
}
