import { verdictLabels } from "./api";
import "./verdict-matrix.css";

type Kind = keyof typeof verdictLabels;
type Metrics = {
  matrix: number[][];
  f1: (number | null)[];
  macro_f1: number | null;
  intended: number;
  false_blocks: number;
  false_block_rate: number | null;
};
const methods = { previous: "구정책 고정", versioned: "판본별 기준" } as const;
export type Method = keyof typeof methods;
export type VerdictScores = {
  labels: Kind[];
  metrics: Record<Method, Metrics>;
};
export type Cell = { expected: Kind; predicted: Kind };
const short: Record<Kind, string> = {
  preserved: "유지",
  intended_change: "변경",
  missed_change: "누락",
  regression: "회귀",
  fixed: "수정",
  persistent: "지속",
  review: "검토",
  forbidden_write: "금지",
};
const f1 = (value: number | null) => (value === null ? "—" : value.toFixed(4));
const percent = (value: number | null) =>
  value === null
    ? "—"
    : (100 * value).toLocaleString("ko-KR", { maximumFractionDigits: 1 }) + "%";

export function VerdictMatrix({
  scores,
  method,
  cell,
  onMethod,
  onCell,
}: {
  scores: VerdictScores;
  method: Method;
  cell?: Cell;
  onMethod: (method: Method) => void;
  onCell: (cell?: Cell) => void;
}) {
  const { metrics, labels } = scores;
  const current = metrics[method];
  return (
    <div className="vm">
      <div className="vm-options" role="group" aria-label="혼동행렬 채점 기준">
        {(["previous", "versioned"] as const).map((key) => {
          const score = metrics[key];
          return (
            <button
              key={key}
              aria-pressed={method === key}
              onClick={() => onMethod(key)}
            >
              <strong>{methods[key]}</strong>
              <span>
                Macro F1 <b>{f1(score.macro_f1)}</b>
              </span>
              <span>
                정상 변경 오차단율{" "}
                <b>
                  {percent(score.false_block_rate)}{" "}
                  <small>
                    ({score.false_blocks}/{score.intended}건)
                  </small>
                </b>
              </span>
            </button>
          );
        })}
      </div>
      <section className="vm-chart" aria-label="판정별 혼동행렬">
        <div className="vm-head">
          <h3>혼동행렬 · {methods[method]}</h3>
          <span>행은 기대 판정, 열은 예측 판정</span>
        </div>
        <table aria-label={methods[method] + " 혼동행렬"}>
          <thead>
            <tr>
              <th scope="col">기대 ↓</th>
              {labels.map((label) => (
                <th
                  scope="col"
                  key={label}
                  title={verdictLabels[label]}
                  aria-label={verdictLabels[label]}
                >
                  {short[label]}
                </th>
              ))}
              <th scope="col">F1</th>
            </tr>
          </thead>
          <tbody>
            {labels.map((expected, i) => (
              <tr key={expected}>
                <th scope="row" aria-label={verdictLabels[expected]}>
                  <span>{verdictLabels[expected]}</span>
                  <span>{short[expected]}</span>
                </th>
                {labels.map((predicted, j) => {
                  const count = current.matrix[i][j];
                  const selected =
                    cell?.expected === expected && cell.predicted === predicted;
                  const label =
                    verdictLabels[expected] +
                    " → " +
                    verdictLabels[predicted] +
                    " " +
                    count +
                    "건";
                  return (
                    <td key={predicted}>
                      {count === 0 ? (
                        0
                      ) : (
                        <button
                          data-correct={expected === predicted}
                          aria-pressed={selected}
                          aria-label={label}
                          title={label}
                          onClick={() =>
                            onCell(
                              selected ? undefined : { expected, predicted },
                            )
                          }
                        >
                          {count}
                        </button>
                      )}
                    </td>
                  );
                })}
                <td>{current.f1[i]?.toFixed(2) ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="vm-key">
          <span>일치</span>
          <span>오분류</span>건수를 누르면 아래에 해당 사례만 표시됩니다.
        </div>
      </section>
    </div>
  );
}
