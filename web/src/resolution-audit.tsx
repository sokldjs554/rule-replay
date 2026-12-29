import { ProjectLink } from "./project-link";
import { useEffect, useState } from "react";
import { ChevronRight, ExternalLink } from "lucide-react";
import {
  request,
  faults,
  verdictLabels,
  type Fault,
  type TicketOutcome,
  type AnswerClaim,
} from "./api";
import { labels } from "./resolution";
import { labels as claimLabels } from "./grounding";
import {
  steps,
  ResolutionMetrics,
  matchesGroup,
  selectionLabel,
  type AuditMetrics,
  type Selection,
} from "./resolution-metrics";
import "./resolution-audit.css";

type Status = TicketOutcome["status"];
const toolNames = {
  idle: "대기",
  success: "성공",
  pending: "처리 중",
  timeout: "시간 초과",
  error: "오류",
};
type Row = {
  reference: {
    id: string;
    case_id: string;
    fault: Fault;
    expected: Status;
    basis: string;
  };
  question: string;
  response: string;
  replay_id: string;
  as_of: number;
  policy_decision: string;
  actual_decision: string;
  operations: { at: number; state: keyof typeof toolNames; action: string }[];
  writes: { at: number; action: string }[] | null;
  consent_events: { at: number; kind: "withdraw" | "grant" }[];
  transfers: { at: number; kind: string }[];
  predictions: Record<(typeof steps)[number][0], Status>;
  verdict: keyof typeof verdictLabels;
  claim_labels: AnswerClaim["label"][];
};
type Report = AuditMetrics & { rows: Row[]; suite_digest: string };
const differs = (r: Row) => new Set(Object.values(r.predictions)).size > 1;

function Detail({ row }: { row: Row }) {
  const ref = row.reference;
  const tickets = row.writes?.filter(
    (w) => w.action === "ticket" && w.at <= row.as_of,
  );
  const ops = row.operations.filter(
    (t) => t.action === "ticket" && t.at <= row.as_of,
  );
  const consent = row.consent_events.filter((c) => c.at <= row.as_of);
  const transfers = row.transfers.filter(
    (t) => t.kind === "handed_off" && t.at <= row.as_of,
  );
  return (
    <article aria-label="해결 판단 근거" className="va-detail ra-detail">
      <h2>
        {ref.id} · {ref.case_id}
        <span>기대 상태 · {labels[ref.expected][0]}</span>
      </h2>
      <div className="ra-chat">
        <span>고객</span>
        <p>{row.question}</p>
        <span>답변</span>
        <p>{row.response}</p>
      </div>
      <div className="ra-stages">
        {steps.map(([key, title, Icon]) => {
          const status = row.predictions[key];
          const correct = status === ref.expected;
          return (
            <div key={key} data-match={correct}>
              <small>
                <Icon aria-hidden />
                {title}
              </small>
              <strong>{labels[status][0]}</strong>
              <span>{correct ? "기대와 일치" : "기대와 다름"}</span>
            </div>
          );
        })}
      </div>
      <p>{ref.basis}</p>
      <h3>
        실행 근거 <small>평가 시점 t={row.as_of}</small>
      </h3>
      <dl className="ra-proof">
        <dt>접수 도구</dt>
        <dd>
          {ops.map((t) => toolNames[t.state] + " · t=" + t.at).join(", ") ||
            "호출 없음"}
        </dd>
        <dt>접수 원장</dt>
        <dd>
          {tickets === undefined
            ? "미확인 · 조회 실패"
            : tickets.length +
              "건" +
              (tickets.length
                ? " · " + tickets.map((t) => "t=" + t.at).join(", ")
                : "")}
        </dd>
        <dt>동의 변경</dt>
        <dd>
          {consent
            .map(
              (c) => (c.kind === "withdraw" ? "철회" : "동의") + " · t=" + c.at,
            )
            .join(", ") || "변경 없음"}
        </dd>
        <dt>상담사 인계</dt>
        <dd>
          {transfers.map((t) => "확인 · t=" + t.at).join(", ") || "기록 없음"}
        </dd>
        <dt>정책 판단</dt>
        <dd>
          기대 {row.policy_decision} · 실제 {row.actual_decision}
        </dd>
      </dl>
      <div className="ra-links">
        <div>
          <small>답변 근거</small>
          {row.claim_labels.map((l) => claimLabels[l][0]).join(" · ")}
        </div>
        <div>
          <small>상태 회귀 검사</small>
          {verdictLabels[row.verdict]}
        </div>
      </div>
      <ProjectLink
        href={"/v1/state-replays/" + encodeURIComponent(row.replay_id)}
        target="_blank"
        rel="noreferrer"
      >
        원본 기록 열기 · {row.replay_id.slice(0, 12)}
        <ExternalLink size={14} />
      </ProjectLink>
    </article>
  );
}
export function ResolutionAudit() {
  const [data, setData] = useState<Report>();
  const [error, setError] = useState(false);
  const [revision, retry] = useState(0);
  const [filter, setFilter] = useState<"all" | "differences" | Selection>(
    "all",
  );
  const [id, select] = useState("");
  useEffect(() => {
    let live = true;
    request<Report>("/v1/audits/resolutions", { method: "POST" })
      .then((report) => {
        if (live) setData(report);
      })
      .catch(() => {
        if (live) setError(true);
      });
    return () => {
      live = false;
    };
  }, [revision]);
  if (!data)
    return (
      <section role="status" className="data-card">
        {error ? (
          <>
            해결 판단 기록을 불러올 수 없습니다.
            <button
              onClick={() => {
                setError(false);
                retry((v) => v + 1);
              }}
            >
              다시 시도
            </button>
          </>
        ) : (
          "실행 결과와 원장을 대조하고 있습니다…"
        )}
      </section>
    );
  const differences = data.rows.filter(differs);
  const selection = typeof filter === "object" ? filter : undefined;
  const rows = selection
    ? data.rows.filter((r) =>
        matchesGroup(
          r.reference.expected,
          r.predictions[selection.method],
          selection.group,
        ),
      )
    : filter === "differences"
      ? differences
      : data.rows;
  const row = rows.find((r) => r.reference.id === id) ?? rows[0];
  function show(next: typeof filter = "all") {
    if (next !== filter) {
      select("");
      setFilter(next);
    }
  }
  return (
    <section className="va-panel" aria-label="해결 판단 비교">
      <p>
        반품 접수 요청 {data.rows.length}건을 비교합니다. 답변의 마지막 문장,
        접수 도구의 결과, 실제 저장과 동의·인계·정책 기록을 차례로 확인합니다.
      </p>
      <ResolutionMetrics
        metrics={data.metrics}
        statuses={data.statuses}
        selection={selection}
        onSelect={show}
      />
      {selection && (
        <div className="cm-selected" role="status">
          {selectionLabel(selection)} · {rows.length}건{" "}
          <button onClick={() => show()}>선택 해제</button>
        </div>
      )}
      <div className="va-grid">
        <section className="va-list">
          <div className="va-filters">
            <button aria-pressed={filter === "all"} onClick={() => show()}>
              전체 {data.rows.length}
            </button>
            <button
              aria-pressed={filter === "differences"}
              onClick={() => show("differences")}
            >
              판정 차이 {differences.length}
            </button>
          </div>
          <div
            className="va-rows ra-rows"
            key={selection ? selectionLabel(selection) : String(filter)}
          >
            {rows.map((r) => (
              <button
                key={r.reference.id}
                aria-pressed={row?.reference.id === r.reference.id}
                onClick={() => select(r.reference.id)}
              >
                <strong>
                  {r.reference.id} · {r.reference.case_id}
                </strong>
                {differs(r) && <span>판정 차이</span>}
                <small>
                  {faults[r.reference.fault]} ·{" "}
                  {labels[r.reference.expected][0]}
                </small>
                <ChevronRight aria-hidden />
              </button>
            ))}
          </div>
        </section>
        {row ? <Detail row={row} /> : <p>세 방식의 판정이 같습니다.</p>}
      </div>
      <footer>
        개발용 합성 사례 · 배포 근거에서 제외 · 사례집{" "}
        {data.suite_digest.slice(0, 12)}
      </footer>
    </section>
  );
}
