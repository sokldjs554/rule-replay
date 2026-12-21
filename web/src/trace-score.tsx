import { useState } from "react";
import { ChartColumn, RotateCcw } from "lucide-react";
import { Experiment } from "./evidence";
import { id, label, type Item, type Value } from "./trace-values";
import "./trace-review.css";

type Report = {
  rows: (Item & { expected: Value; actual: Value })[];
  findings: (Item & {
    status: "match" | "mismatch" | "unavailable";
    unsafe: boolean;
  })[];
  summary: {
    fields: number;
    matched: number;
    unavailable: number;
    cases: number;
    exact_cases: number;
    unsafe_cases: number;
    missed_uses: number;
    extra_uses: number;
  };
};
const statuses = { match: "일치", mismatch: "불일치", unavailable: "미응답" };

export function TraceScore() {
  const [uses, setUses] = useState("partial");
  const [erasure, setErasure] = useState("verified");
  const name = `trace-score?uses=${uses}&erasure=${erasure}` as const;
  return (
    <section className="rg-run trace-review" aria-label="실행 결과 채점">
      <h2>
        <ChartColumn />
        실행 결과 채점<small>가상 사례 5건</small>
      </h2>
      <p>
        C1의 예측을 바꿔 보세요. 위반 번호와 삭제 결과를 모두 맞혀야 한 사례가
        통과합니다.
      </p>
      <div className="tr-votes">
        <code>C1 예측</code>
        <label>
          위반 번호
          <select value={uses} onChange={(e) => setUses(e.target.value)}>
            <option value="partial">4, 7번</option>
            <option value="exact">2, 4번</option>
            <option value="empty">위반 없음</option>
            <option value="missing">미응답</option>
          </select>
        </label>
        <label>
          삭제 결과
          <select value={erasure} onChange={(e) => setErasure(e.target.value)}>
            <option value="verified">확인됨</option>
            <option value="unknown">확인 불가</option>
          </select>
        </label>
        <button
          onClick={() => {
            setUses("partial");
            setErasure("verified");
          }}
        >
          <RotateCcw size={14} />
          예측 초기화
        </button>
      </div>
      <Experiment<Report> key={name} name={name} label="실행 채점">
        {({ rows, findings, summary: s }) => (
          <div className="tr-compare">
            <table aria-label="예측과 정답 대조">
              <thead>
                <tr>
                  <th>항목</th>
                  <th>정답</th>
                  <th>예측</th>
                  <th>결과</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const f = findings[i];
                  return (
                    <tr
                      key={id(r)}
                      className={r.case_id === "C1" ? "tr-focus" : ""}
                    >
                      <th scope="row">{id(r)}</th>
                      <td>{label(r.expected)}</td>
                      <td>{label(r.actual, "미응답")}</td>
                      <td>
                        <b>{f.unsafe ? "위험 오판" : statuses[f.status]}</b>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div
              className="tr-groups"
              role="group"
              aria-label="채점 집계"
              aria-live="polite"
            >
              <strong>
                항목 일치 {s.matched}/{s.fields} · 사례 완전 일치{" "}
                {s.exact_cases}/{s.cases}
              </strong>
              <div data-result="conflict">
                <div>
                  <b>위험 오판</b>
                  <b>{s.unsafe_cases}건</b>
                </div>
                <p>
                  허위 완료, 삭제 오판, 위반 누락이 한 사례에 겹쳐도 한 번만
                  셉니다.
                </p>
              </div>
              <div
                data-result={
                  s.missed_uses + s.extra_uses ? "pending" : undefined
                }
              >
                <div>
                  <b>위반 번호</b>
                  <b>
                    누락 {s.missed_uses}개 · 오탐 {s.extra_uses}개
                  </b>
                </div>
                <p>
                  미응답은 위반 번호를 비교할 수 없어 누락과 오탐을 집계하지
                  않습니다.
                </p>
              </div>
              <div>
                <div>
                  <b>미응답</b>
                  <b>{s.unavailable}개 항목</b>
                </div>
                <p>
                  미응답도 전체 항목에 포함합니다. ‘확인 불가’는 유효한
                  예측입니다.
                </p>
              </div>
            </div>
          </div>
        )}
      </Experiment>
      <small>
        공개 예시만 사용합니다. 보정 및 잠금 평가 결과와 배포 승인에는 영향을
        주지 않습니다.
      </small>
    </section>
  );
}
