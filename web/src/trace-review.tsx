import { useState } from "react";
import { GitMerge, RotateCcw } from "lucide-react";
import { Experiment } from "./evidence";
import "./trace-review.css";

const labels = {
  same: "동일",
  different: "다름",
  unsure: "판단 보류",
  pending: "보류",
  conflict: "모순",
};
type Vote = "same" | "different" | "unsure";
type Result = {
  rows: { left: string; right: string; a: Vote; b: Vote }[];
  decisions: ("same" | "different" | "pending")[];
  blocks: { members: string[]; reason: "conflict" | "pending" | "same" }[];
};
const guidance = {
  same: "세 쌍 모두 같은 사례라는 데 동의했습니다. 세 건을 한 묶음으로 관리합니다.",
  pending: "A와 C의 관계가 확정되지 않아 세 건을 함께 보류합니다.",
  conflict:
    "B를 통해 A와 C가 연결되지만, 두 검토자 모두 A와 C를 다른 사례로 봤습니다. 세 쌍을 함께 재검토하세요.",
};

export function TraceReview() {
  const [a, setA] = useState<Vote>("different");
  const [b, setB] = useState<Vote>("different");
  const name = `trace-review?a=${a}&b=${b}` as const;
  return (
    <section className="rg-run trace-review" aria-label="검토 의견 대조">
      <h2>
        <GitMerge />
        검토 의견 대조<small>모의 응답</small>
      </h2>
      <p>
        두 검토자는 A와 B, B와 C를 각각 같은 사례로 봤습니다. A와 C에 대한 두
        사람의 의견을 바꿔 보세요.
      </p>
      <div className="tr-votes">
        <code>A ↔ C</code>
        {([a, b] as const).map((value, i) => (
          <label key={i}>
            검토자 {i + 1}
            <select
              value={value}
              onChange={(e) => (i === 0 ? setA : setB)(e.target.value as Vote)}
            >
              {(["same", "different", "unsure"] as const).map((v) => (
                <option key={v} value={v}>
                  {labels[v]}
                </option>
              ))}
            </select>
          </label>
        ))}
        <button
          onClick={() => {
            setA("different");
            setB("different");
          }}
        >
          <RotateCcw size={14} />
          초기화
        </button>
      </div>
      <Experiment<Result> key={name} name={name} label="검토 의견">
        {(data) => (
          <div className="tr-compare">
            <table aria-label="쌍별 판정">
              <thead>
                <tr>
                  <th>사례 쌍</th>
                  <th>검토자 1</th>
                  <th>검토자 2</th>
                  <th>판정</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row, i) => (
                  <tr
                    key={row.left + row.right}
                    className={
                      row.left === "A" && row.right === "C" ? "tr-focus" : ""
                    }
                  >
                    <th scope="row">
                      <code>
                        {row.left} ↔ {row.right}
                      </code>
                    </th>
                    <td>{labels[row.a]}</td>
                    <td>{labels[row.b]}</td>
                    <td>
                      <b>{labels[data.decisions[i]]}</b>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div
              className="tr-groups"
              aria-live="polite"
              role="group"
              aria-label="검토 묶음"
            >
              <strong>검토 묶음 {data.blocks.length}개</strong>
              {data.blocks.map((block) => (
                <div key={block.members.join()} data-result={block.reason}>
                  <div>
                    <code>{block.members.join(" · ")}</code>
                    <b>{labels[block.reason]}</b>
                  </div>
                  {block.members.includes("A") && (
                    <p>{guidance[block.reason]}</p>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </Experiment>
      <p>
        의견이 갈린 D와 E는 각각 보류합니다. H와 I는 다른 사례로 합의해 목록에서
        빠집니다.
      </p>
      <small>
        가상 사례 9건으로 만든 예시입니다. 실제 검토표와 배포 승인에는 영향을
        주지 않습니다.
      </small>
    </section>
  );
}
