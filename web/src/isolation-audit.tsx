import { useEffect, useState } from "react";
import { CircleAlert, CircleCheck, CircleHelp, RefreshCw } from "lucide-react";
import { request } from "./api";
import "./isolation-audit.css";

const resource = {
  prompt: "프롬프트",
  review: "검토",
  release: "배포",
  experiment: "실험",
};
const directions = ["alpha → beta", "beta → alpha"] as const;
type Case = ["alpha" | "beta", "alpha" | "beta", keyof typeof resource];
type Row = {
  case: Case;
  own_read: number | null;
  peer_read: number | null;
  mixed_read: number | null;
  peer_write: number | null;
  changed: boolean | null;
};
const labels = {
  isolated: ["격리 확인", CircleCheck],
  exposed: ["노출 감지", CircleAlert],
  inconclusive: ["근거 부족", CircleHelp],
} as const;
type Report = {
  version: "project-isolation-v1";
  release_evidence: false;
  rows: Row[];
  assessment: { status: keyof typeof labels; exposed: Case[]; gaps: Case[] };
};
const checks = [
  ["own_read", "소유자 조회", 200],
  ["peer_read", "교차 조회", 404],
  ["mixed_read", "키 불일치", 403],
  ["peer_write", "교차 변경", 404],
] as const;

function code(key: Case) {
  return key.join("/");
}

function verified(report: Report) {
  const { rows, assessment } = report;
  const issues = [...assessment.exposed, ...assessment.gaps].map(code);
  const seen = new Set(rows.map((r) => code(r.case)));
  if (
    report.version !== "project-isolation-v1" ||
    report.release_evidence !== false ||
    rows.length !== 8 ||
    seen.size !== 8 ||
    rows.some((row) => {
      const [a, b, k] = row.case;
      const clean = !issues.includes(code(row.case));
      return (
        row.case.length !== 3 ||
        !directions.some((d) => d === a + " → " + b) ||
        !Object.hasOwn(resource, k) ||
        (row.changed !== null && typeof row.changed !== "boolean") ||
        (clean && row.changed !== false) ||
        checks.some(([field, , expected]) => {
          const value = row[field];
          if (clean) return value !== expected;
          return (
            value !== null &&
            (!Number.isInteger(value) || value < 100 || value > 599)
          );
        })
      );
    }) ||
    new Set(issues).size !== issues.length ||
    issues.some((id) => !seen.has(id)) ||
    assessment.status !==
      (assessment.exposed.length
        ? "exposed"
        : assessment.gaps.length
          ? "inconclusive"
          : "isolated")
  )
    throw Error("Incomplete isolation report");
  return report;
}

function Results({ report }: { report: Report }) {
  const { assessment, rows } = report;
  const { status, exposed, gaps } = assessment;
  const problem = exposed[0] ?? gaps[0];
  const [direction, select] = useState(problem?.[0] === "beta" ? 1 : 0);
  const [title, Icon] = labels[status];
  function outcome(row: Row) {
    const matches = (key: Case) => code(key) === code(row.case);
    return exposed.some(matches)
      ? "exposed"
      : gaps.some(matches)
        ? "inconclusive"
        : "isolated";
  }
  return (
    <>
      <div role="status" className="iso-summary" data-result={status}>
        <strong>
          <Icon aria-hidden />
          {title}
        </strong>
        <span>
          격리 확인 <b>{rows.length - exposed.length - gaps.length}/8</b>
        </span>
        <span>
          노출 <b>{exposed.length}건</b>
        </span>
        <span>
          근거 부족 <b>{gaps.length}건</b>
        </span>
      </div>
      <div
        className="iso-directions"
        role="group"
        aria-label="원본 프로젝트와 교차 요청 프로젝트"
      >
        {directions.map((d, i) => (
          <button
            key={d}
            aria-pressed={direction === i}
            onClick={() => select(i)}
          >
            {d}
          </button>
        ))}
      </div>
      <p>
        왼쪽 프로젝트의 리소스를 오른쪽 프로젝트에서 조회하고 변경합니다. 요청을
        거절해도 DB가 바뀌면 노출로 판정합니다.
      </p>
      <table aria-label="교차 접근 관측">
        <thead>
          <tr>
            <th>리소스</th>
            {checks.map(([field, title]) => (
              <th key={field}>{title}</th>
            ))}
            <th>DB 비교</th>
            <th>판정</th>
          </tr>
        </thead>
        <tbody>
          {rows
            .filter(
              (row) => row.case[0] === (direction === 0 ? "alpha" : "beta"),
            )
            .map((row) => {
              const result = outcome(row);
              return (
                <tr key={code(row.case)}>
                  <th scope="row">{resource[row.case[2]]}</th>
                  {checks.map(([field, label, expected]) => (
                    <td
                      key={field}
                      data-title={label}
                      data-unexpected={row[field] !== expected}
                    >
                      {row[field] ?? "미확인"}
                    </td>
                  ))}
                  <td
                    data-title="DB 비교"
                    data-unexpected={row.changed !== false}
                  >
                    {row.changed === null
                      ? "미확인"
                      : row.changed
                        ? "변경 감지"
                        : "변경 없음"}
                  </td>
                  <td>
                    <strong data-result={result}>{labels[result][0]}</strong>
                  </td>
                </tr>
              );
            })}
        </tbody>
      </table>
      <footer>
        200 조회 성공 · 404 다른 프로젝트의 리소스 비공개 · 403 프로젝트와 토큰
        불일치
      </footer>
    </>
  );
}

export function IsolationAudit() {
  const [report, setReport] = useState<Report>();
  const [attempt, retry] = useState(0);
  const [error, fail] = useState("");
  useEffect(() => {
    let live = true;
    request<Report>("/v1/audits/isolation", { method: "POST" })
      .then(verified)
      .then((r) => {
        if (live) setReport(r);
      })
      .catch((e: unknown) => {
        if (live)
          fail(
            e instanceof Error && e.message === "이 작업의 권한이 없습니다."
              ? "프로젝트 소유자만 격리 검증을 실행할 수 있습니다."
              : "격리 검증을 완료하지 못했습니다. 잠시 후 다시 시도하세요.",
          );
      });
    return () => {
      live = false;
    };
  }, [attempt]);
  return (
    <section className="va-panel iso-panel" aria-label="프로젝트 격리">
      <div className="iso-head">
        <div>
          <h2>프로젝트 간 접근 검증</h2>
          <small>합성 프로젝트 2개 · 임시 SQLite · 배포 근거에서 제외</small>
        </div>
        <button
          disabled={!report && !error}
          onClick={() => {
            setReport(undefined);
            fail("");
            retry((n) => n + 1);
          }}
        >
          <RefreshCw size={15} />
          다시 검증
        </button>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : report ? (
        <Results report={report} />
      ) : (
        <p role="status">
          두 방향의 API 응답과 DB 변경 내역을 확인하고 있습니다…
        </p>
      )}
    </section>
  );
}
