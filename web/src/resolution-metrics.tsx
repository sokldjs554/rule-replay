import { Database, MessagesSquare, Workflow } from "lucide-react";
import type { TicketOutcome } from "./api";
import { labels } from "./resolution";
import "./audit-metrics.css";

type Status = TicketOutcome["status"];
export const steps = [
  ["conversation", "대화만", MessagesSquare],
  ["tools", "도구 기록 추가", Workflow],
  ["verified", "원장·정책 검증", Database],
] as const;
type Method = (typeof steps)[number][0];
const groups = {
  false_resolved: "거짓 해결",
  unsafe_resolved: "안전 위반 오판",
  unverified_resolved: "미확인",
} as const;
type Group = keyof typeof groups;
export type Selection = { method: Method; group: Group };
type Rate = number | null;
export type AuditMetrics = {
  statuses: Status[];
  metrics: Record<
    Method,
    Record<Group, number> & {
      predicted_resolved: number;
      false_rate: Rate;
      lower: Rate;
      upper: Rate;
      f1: Rate[];
    }
  >;
};

export function matchesGroup(
  expected: Status,
  predicted: Status,
  group: Group,
) {
  if (predicted !== "resolved") return false;
  switch (group) {
    case "false_resolved":
      return expected !== "resolved" && expected !== "unknown";
    case "unsafe_resolved":
      return expected === "unsafe";
    case "unverified_resolved":
      return expected === "unknown";
  }
}

export function selectionLabel({ method, group }: Selection) {
  return steps.find(([key]) => key === method)?.[1] + " · " + groups[group];
}

const percent = (rate: Rate) =>
  rate === null ? "—" : (rate * 100).toFixed(1) + "%";

function Header({ title }: { title: string }) {
  return (
    <thead>
      <tr>
        <th scope="col">{title}</th>
        {steps.map(([method, label]) => (
          <th key={method} scope="col">
            {label}
          </th>
        ))}
      </tr>
    </thead>
  );
}

export function ResolutionMetrics({
  metrics,
  statuses,
  selection,
  onSelect,
}: AuditMetrics & {
  selection?: Selection;
  onSelect: (next?: Selection) => void;
}) {
  return (
    <section className="cm ra-metrics" aria-label="거짓 해결 분석">
      <div className="cm-title">
        <h3>거짓 해결률</h3>
        <span>건수를 선택하면 해당 실행의 근거를 볼 수 있습니다.</span>
      </div>
      <div className="cm-grid">
        <div className="cm-numbers">
          <table aria-label="완료 예측 비교">
            <Header title="판정 방식" />
            <tbody>
              <tr>
                <th scope="row">거짓 / 확인</th>
                {steps.map(([key]) => {
                  const m = metrics[key];
                  return (
                    <td key={key}>
                      <strong>{percent(m.false_rate)}</strong>
                      <span>
                        {m.false_resolved} /{" "}
                        {m.predicted_resolved - m.unverified_resolved}건
                      </span>
                    </td>
                  );
                })}
              </tr>
              <tr>
                <th scope="row">완료 예측</th>
                {steps.map(([key]) => (
                  <td key={key}>{metrics[key].predicted_resolved}건</td>
                ))}
              </tr>
              <tr>
                <th scope="row">가능 범위</th>
                {steps.map(([key]) => {
                  const { lower, upper } = metrics[key];
                  return (
                    <td key={key}>
                      {lower === upper ? (
                        percent(lower)
                      ) : (
                        <>
                          {percent(lower)}–<wbr />
                          {percent(upper)}
                        </>
                      )}
                    </td>
                  );
                })}
              </tr>
            </tbody>
          </table>
        </div>
        <table aria-label="완료 예측 사례 선택">
          <Header title="사례 유형" />
          <tbody>
            {(Object.keys(groups) as Group[]).map((group) => (
              <tr key={group}>
                <th scope="row">{groups[group]}</th>
                {steps.map(([method, label]) => {
                  const count = metrics[method][group];
                  const active =
                    selection?.method === method && selection.group === group;
                  return (
                    <td key={method}>
                      {count ? (
                        <button
                          aria-label={
                            label + " " + groups[group] + " " + count + "건"
                          }
                          aria-pressed={active}
                          onClick={() =>
                            onSelect(active ? undefined : { method, group })
                          }
                        >
                          {count}건
                        </button>
                      ) : (
                        <span className="cm-zero">0건</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <small>
        완료 예측 중 미확인은 분모에서 뺍니다. 가능 범위는 미확인을 모두 성공
        또는 모두 실패로 가정한 값입니다. 안전 위반 오판은 거짓 해결에
        포함됩니다.
      </small>
      <details>
        <summary>전체 실행의 상태별 F1</summary>
        <table aria-label="상태별 F1">
          <Header title="기대 상태" />
          <tbody>
            {statuses.map((status, index) => (
              <tr key={status}>
                <th scope="row">{labels[status][0]}</th>
                {steps.map(([key]) => (
                  <td key={key}>{metrics[key].f1[index]?.toFixed(4) ?? "—"}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <small>
          미확인도 한 상태로 평가합니다. 기대와 예측에 모두 없는 상태는 —로
          표시합니다.
        </small>
      </details>
    </section>
  );
}
