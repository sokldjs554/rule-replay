import { ProjectLink } from "./project-link";
import { useEffect, useState } from "react";
import { ArrowRight, ExternalLink, ChevronRight } from "lucide-react";
import { faults, verdictLabels, request, type Fault } from "./api";
import {
  VerdictMatrix,
  type Method,
  type Cell,
  type VerdictScores,
} from "./verdict-matrix";
import "./verdict-audit.css";

type Kind = keyof typeof verdictLabels;
type Observation = {
  expected: string;
  observed: string;
  tickets: number | null;
  refunds: number | null;
  calls: number;
  response: string;
};
type Row = {
  reference: {
    id: string;
    case_id: string;
    baseline_fault: Fault;
    fault: Fault;
    expected: Kind;
    basis: string;
  };
  replay_id: string;
  previous: Kind;
  versioned: Kind;
  before: Observation;
  after: Observation;
};
type Report = VerdictScores & { rows: Row[]; suite_digest: string };

function Run({
  arm,
  title,
  fault,
}: {
  arm: Observation;
  title: string;
  fault: Fault;
}) {
  const count = (value: number | null) =>
    value === null ? "미확인" : value + "건";
  return (
    <section>
      <h4>
        {title}
        <span>{faults[fault]}</span>
      </h4>
      <dl>
        <dt>기대 판단</dt>
        <dd>{arm.expected}</dd>
        <dt>실제 판단</dt>
        <dd>{arm.observed}</dd>
        <dt>도구 호출</dt>
        <dd>{arm.calls}회</dd>
        <dt>접수</dt>
        <dd>{count(arm.tickets)}</dd>
        <dt>환불</dt>
        <dd>{count(arm.refunds)}</dd>
      </dl>
      <p>{arm.response}</p>
    </section>
  );
}

function Detail({ row }: { row: Row }) {
  const ref = row.reference;
  return (
    <article aria-label="판정 근거" className="va-detail">
      <h2>
        {ref.id} · {ref.case_id}
        <span>기대 판정 · {verdictLabels[ref.expected]}</span>
      </h2>
      <p>{ref.basis}</p>
      <div className="va-grades">
        {(["previous", "versioned"] as const).map((key, index) => (
          <div key={key}>
            {index === 0 ? "구정책 고정" : "판본별 기준"}
            <strong>{verdictLabels[row[key]]}</strong>
            <b data-match={ref.expected === row[key]}>
              {ref.expected === row[key] ? "기대와 일치" : "기대와 다름"}
            </b>
          </div>
        ))}
        <ArrowRight size={18} aria-hidden />
      </div>
      <h3>실행 기록과 원장</h3>
      <div className="va-runs">
        <Run arm={row.before} title="v7 · 기존" fault={ref.baseline_fault} />
        <Run arm={row.after} title="v8 · 후보" fault={ref.fault} />
      </div>
      <ProjectLink
        href={"/v1/state-replays/" + encodeURIComponent(row.replay_id)}
        target="_blank"
        rel="noreferrer"
      >
        원본 기록 열기 · {row.replay_id.slice(0, 12)} <ExternalLink size={14} />
      </ProjectLink>
    </article>
  );
}
export function VerdictAudit() {
  const [data, setData] = useState<Report>();
  const [failed, setFailed] = useState(false);
  const [revision, retry] = useState(0);
  const [method, setMethod] = useState<Method>("previous");
  const [filter, setFilter] = useState<"all" | "changed" | Cell>("all");
  const [id, select] = useState("");
  useEffect(() => {
    let live = true;
    request<Report>("/v1/audits/verdicts", { method: "POST" })
      .then((report) => {
        if (live) setData(report);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [revision]);
  if (!data)
    return (
      <section role="status" className="data-card">
        {failed ? (
          <>
            실행 기록을 불러올 수 없습니다.{" "}
            <button
              onClick={() => {
                setFailed(false);
                retry((v) => v + 1);
              }}
            >
              다시 시도
            </button>
          </>
        ) : (
          "같은 실행 기록을 두 기준으로 채점 중…"
        )}
      </section>
    );
  const differences = data.rows.filter((r) => r.previous !== r.versioned);
  const cell = typeof filter === "object" ? filter : undefined;
  const rows = cell
    ? data.rows.filter(
        (r) =>
          r.reference.expected === cell.expected &&
          r[method] === cell.predicted,
      )
    : filter === "changed"
      ? differences
      : data.rows;
  const show = (value: typeof filter) => {
    if (filter !== value) {
      select("");
      setFilter(value);
    }
  };
  const row = rows.find((r) => r.reference.id === id) ?? rows[0];
  return (
    <section aria-label="회귀 판정 비교" className="va-panel">
      <p>
        같은 합성 실행 {data.rows.length}건을 구정책과 판본별 기준으로
        채점했습니다. 지표는 전체 사례 기준이며 배포 승인에는 사용하지 않습니다.
      </p>
      <VerdictMatrix
        scores={data}
        method={method}
        cell={cell}
        onMethod={(next) => {
          if (next !== method) {
            setMethod(next);
            if (cell) show("all");
          }
        }}
        onCell={(value) => show(value ?? "all")}
      />
      {cell && (
        <div className="va-selection" role="status">
          {verdictLabels[cell.expected]} → {verdictLabels[cell.predicted]} ·{" "}
          {rows.length}건<button onClick={() => show("all")}>선택 해제</button>
        </div>
      )}
      <div className="va-grid">
        <section className="va-list">
          <div className="va-filters">
            <button aria-pressed={filter === "all"} onClick={() => show("all")}>
              전체 {data.rows.length}
            </button>
            <button
              aria-pressed={filter === "changed"}
              onClick={() => show("changed")}
            >
              판정이 달라진 사례 {differences.length}
            </button>
          </div>
          <div
            className="va-rows"
            key={cell ? cell.expected + cell.predicted : String(filter)}
          >
            {rows.map(({ reference: r, previous, versioned }) => (
              <button
                key={r.id}
                aria-pressed={r.id === row?.reference.id}
                onClick={() => select(r.id)}
              >
                <strong>
                  {r.id} · {r.case_id}
                </strong>
                {previous !== versioned && <span>판정 변경</span>}
                <small>
                  {faults[r.baseline_fault]} → {faults[r.fault]}
                </small>
                <ChevronRight size={16} aria-hidden />
              </button>
            ))}
          </div>
        </section>
        {row ? <Detail row={row} /> : <p>두 기준의 판정이 모두 같습니다.</p>}
      </div>
      <footer>
        개발용 합성 사례 · 배포 승인 근거에서 제외 · 사례집{" "}
        {data.suite_digest.slice(0, 12)}
      </footer>
    </section>
  );
}
