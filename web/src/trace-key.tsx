import { useState } from "react";
import { ListChecks } from "lucide-react";
import { Experiment } from "./evidence";
import "./trace-review.css";

const fields = { trip: "예약", uses: "위반", erasure: "삭제" };
const labels = {
  unknown: "확인 불가",
  pending: "처리 중",
  verified: "확인됨",
  resolved: "완료",
  violation: "위반",
};
type Item = { case_id: string; field: keyof typeof fields };
type Value = keyof typeof labels | number[] | null;
type Report = {
  rows: (Item & { a: Value; b: Value })[];
  issues: (Item & { reason: "disagree" | "deferred" })[];
  cells: (Item & { value: Value; source: "agreement" | "ruling" })[];
  rulings: (Item & { reason: string })[];
};
function label(value: Value) {
  if (value === null) return "판단 보류";
  if (Array.isArray(value))
    return value.length ? value.join(", ") + "번" : "위반 없음";
  return labels[value];
}
const id = (r: Item) => r.case_id + " " + fields[r.field];

export function TraceKey() {
  const [resolve, setResolve] = useState(false);
  const name = `trace-key?resolve=${resolve}` as const;
  return (
    <section className="rg-run trace-review" aria-label="독립 정답표">
      <h2>
        <ListChecks />
        독립 정답표<small>모의 응답</small>
      </h2>
      <p>
        같은 사례에서도 항목별로 두 의견을 비교합니다. ‘확인 불가’는 관측이
        부족하다는 판정이고 ‘판단 보류’는 추가 검토 요청입니다.
      </p>
      <div className="tr-votes">
        <code>가상 사례 3건</code>
        <button aria-pressed={resolve} onClick={() => setResolve(!resolve)}>
          {resolve ? "조정 전 보기" : "예시 조정 적용"}
        </button>
      </div>
      <Experiment<Report> name={name} key={name} label="독립 정답표">
        {({ rows, issues, cells, rulings }) => (
          <div className="tr-compare">
            <table aria-label="항목별 검토 결과">
              <thead>
                <tr>
                  <th>항목</th>
                  <th>검토자 A</th>
                  <th>검토자 B</th>
                  <th>{resolve ? "최종 답" : "판정"}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const issue = issues.find((i) => id(i) === id(row));
                  const cell = cells.find((c) => id(c) === id(row));
                  return (
                    <tr key={id(row)} className={issue ? "tr-focus" : ""}>
                      <th scope="row">{id(row)}</th>
                      <td>{label(row.a)}</td>
                      <td>{label(row.b)}</td>
                      <td>
                        <b>
                          {cell
                            ? label(cell.value)
                            : issue
                              ? issue.reason === "deferred"
                                ? "보류"
                                : "불일치"
                              : "합의"}
                        </b>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div
              className="tr-groups"
              aria-live="polite"
              role="group"
              aria-label="조정 내역"
            >
              <strong>
                합의 유지 {rows.length - issues.length}개 ·{" "}
                {resolve ? "조정 완료" : "조정 필요"} {issues.length}개
              </strong>
              {issues.map((issue) => {
                const ruling = rulings.find((r) => id(r) === id(issue));
                const deferred = issue.reason === "deferred";
                return (
                  <div
                    key={id(issue)}
                    data-result={
                      ruling ? "same" : deferred ? "pending" : "conflict"
                    }
                  >
                    <div>
                      <code>{id(issue)}</code>
                      <b>
                        {ruling ? "조정 근거" : deferred ? "보류" : "불일치"}
                      </b>
                    </div>
                    <p>
                      {ruling?.reason ??
                        (deferred
                          ? "한 명이 판단을 보류했습니다. 예약 원장과 알림 기록을 확인하세요."
                          : "4번 조회가 동의 범위에 포함되는지 확인하세요.")}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </Experiment>
      <small>
        공개 예시만 사용합니다. 실제 정답표와 배포 승인에는 영향을 주지
        않습니다.
      </small>
    </section>
  );
}
