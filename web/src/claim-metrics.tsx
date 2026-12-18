import type { AnswerClaim } from "./api";
import "./claim-metrics.css";

export const methods = {
  rules: "규칙",
  model: "로컬 분류기",
  hybrid: "혼합 검사",
} as const;
export type Method = keyof typeof methods;
export const methodKeys = Object.keys(methods) as Method[];
type Detection = {
  tp: number;
  fp: number;
  fn: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  false_completions: number;
  missed_completions: number;
  locations: number;
  location_matches: number;
  location_rate: number | null;
};
export type Scores = Record<Method, Detection>;
const groups = {
  fn: "모순 미탐",
  fp: "모순 오탐",
  missed_completions: "허위 완료 누락",
  location: "위치 불일치",
};
type Group = keyof typeof groups;
export type Selection = { method: Method; group: Group };

export function matchesSelection(
  ref: Omit<AnswerClaim, "reason_code">,
  pred: AnswerClaim,
  group: Group,
) {
  const expected = ref.label === "contradicted";
  const flagged = pred.label === "contradicted";
  switch (group) {
    case "fn":
      return expected && !flagged;
    case "fp":
      return !expected && flagged;
    case "missed_completions":
      return ref.kind === "completed" && expected && !flagged;
    case "location":
      return (
        ref.source_ids.length > 0 &&
        (ref.start !== pred.start ||
          ref.end !== pred.end ||
          ref.source_ids.length !== pred.source_ids.length ||
          ref.source_ids.some((id) => !pred.source_ids.includes(id)))
      );
  }
}

const percent = (rate: number | null) =>
  rate === null ? "—" : (rate * 100).toFixed(1) + "%";

export function ClaimMetrics({
  scores,
  selection,
  onSelect,
}: {
  scores: Scores;
  selection?: Selection;
  onSelect: (next?: Selection) => void;
}) {
  function drill(method: Method, group: Group) {
    const metric = scores[method];
    const n =
      group === "location"
        ? metric.locations - metric.location_matches
        : metric[group];
    const label = groups[group];
    const active = selection?.method === method && selection.group === group;
    const value =
      group === "missed_completions" ? n + "/" + metric.false_completions : n;
    if (!n) return <span className="cm-zero">{value}건</span>;
    return (
      <button
        aria-label={methods[method] + " " + label + " " + value + "건"}
        aria-pressed={active}
        onClick={() => onSelect(active ? undefined : { method, group })}
      >
        {value}건
      </button>
    );
  }
  return (
    <section aria-label="모순 탐지 성능" className="cm">
      <div className="cm-title">
        <h3>모순 탐지 성능</h3>
        <span>건수를 선택하면 해당 주장만 표시됩니다.</span>
      </div>
      <div className="cm-grid">
        <div className="cm-numbers">
          <table aria-label="검사 방식별 성능">
            <thead>
              <tr>
                <th scope="col">검사 방식</th>
                {methodKeys.map((m) => (
                  <th key={m} scope="col">
                    {methods[m]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">F1</th>
                {methodKeys.map((m) => (
                  <td key={m}>
                    <strong>{scores[m].f1?.toFixed(4) ?? "—"}</strong>
                    <div className="cm-meter">
                      <div style={{ width: percent(scores[m].f1) }} />
                    </div>
                  </td>
                ))}
              </tr>
              <tr>
                <th scope="row">정밀도</th>
                {methodKeys.map((m) => (
                  <td key={m}>{percent(scores[m].precision)}</td>
                ))}
              </tr>
              <tr>
                <th scope="row">재현율</th>
                {methodKeys.map((m) => (
                  <td key={m}>{percent(scores[m].recall)}</td>
                ))}
              </tr>
              <tr>
                <th scope="row">근거 위치 일치</th>
                {methodKeys.map((m) => (
                  <td key={m}>
                    {percent(scores[m].location_rate)}{" "}
                    <span>
                      ({scores[m].location_matches}/{scores[m].locations})
                    </span>
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
        <table className="cm-errors" aria-label="오류별 사례 선택">
          <thead>
            <tr>
              <th scope="col">오류 유형</th>
              {methodKeys.map((m) => (
                <th key={m} scope="col">
                  {methods[m]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(Object.keys(groups) as Group[]).map((group) => (
              <tr key={group}>
                <th scope="row">{groups[group]}</th>
                {methodKeys.map((m) => (
                  <td key={m}>{drill(m, group)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <small>
        미확인·근거 부족으로 보류한 모순도 미탐에 포함합니다. 위치는 기대 출처가
        있는 주장에 한해 원문 구간과 출처 전체를 대조합니다.
      </small>
    </section>
  );
}

export function selectionLabel(s: Selection) {
  return methods[s.method] + " · " + groups[s.group];
}
