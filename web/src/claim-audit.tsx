import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { request, type AnswerClaim } from "./api";
import { labels, reasons } from "./grounding";
import "./claim-audit.css";

const methods = {
  rules: "규칙",
  model: "로컬 분류기",
  hybrid: "혼합 검사",
} as const;
const intents = {
  ticket: "반품 접수",
  refund: "환불",
  limit: "기한",
  ambiguous: "유보",
  courtesy: "인사말",
};
type Row = {
  reference: Omit<AnswerClaim, "reason_code"> & { id: string };
  case_id: string;
  replay_id: string;
  answer: string;
  original_answer: string;
  evidence: {
    rule: { source_id: string; limit: number; unit: string };
    retrieved: string[];
    effects: string[] | null;
    receipts: { source_id: string; action: "ticket" | "refund" }[] | null;
  };
  neighbour: {
    intent: keyof typeof intents;
    example: string;
    similarity: number;
  };
  predictions: Record<keyof typeof methods, AnswerClaim>;
};
type Report = { rows: Row[]; suite_digest: string; model_digest: string };
const differs = (r: Row) =>
  new Set(Object.values(r.predictions).map((p) => p.label)).size > 1;
const excerpt = (r: Row) =>
  Array.from(r.answer).slice(r.reference.start, r.reference.end).join("");

function ClaimDetail({ row }: { row: Row }) {
  const { reference: ref, evidence, neighbour } = row;
  const chars = Array.from(row.answer);
  const count = (action: string) =>
    evidence.effects === null
      ? "미확인"
      : evidence.effects.filter((a) => a === action).length + "건";
  return (
    <article className="va-detail ca-detail" aria-label="주장별 근거">
      <h2>
        {ref.id} · {row.case_id}
        <span>기대 판정 · {labels[ref.label][0]}</span>
      </h2>
      <div className="ca-answer">
        <small>
          평가용 답변 · 원문 [{ref.start}, {ref.end})
        </small>
        {chars.slice(0, ref.start).join("")}
        <mark>{excerpt(row)}</mark>
        {chars.slice(ref.end).join("")}
        <small>기대 출처 · {ref.source_ids.join(", ") || "지정 없음"}</small>
      </div>
      <div className="ca-grades">
        {(Object.keys(methods) as (keyof typeof methods)[]).map((method) => {
          const result = row.predictions[method];
          return (
            <section key={method} aria-label={methods[method]}>
              <b>{methods[method]}</b>
              <strong data-match={result.label === ref.label}>
                {result.label === "supported"
                  ? "지지"
                  : labels[result.label][0]}{" "}
                · {result.label === ref.label ? "기대와 일치" : "기대와 다름"}
              </strong>
              <p>{reasons[result.reason_code]}</p>
              <small>출처 · {result.source_ids.join(", ") || "없음"}</small>
            </section>
          );
        })}
      </div>
      <h3>로컬 분류기가 선택한 예문</h3>
      <div className="ca-near">
        “{neighbour.example}”{" "}
        <b>
          {intents[neighbour.intent]} · 유사도 {neighbour.similarity.toFixed(3)}
        </b>
      </div>
      <small>
        문자 조합이 가장 비슷한 예문입니다. 유사도 0.25 미만은 판단을
        유보합니다. 혼합 검사는 규칙이 해석하지 못한 문장 중 허용한 표현만
        보완합니다.
      </small>
      <h3>실행 당시 근거</h3>
      <dl>
        <dt>적용 조항</dt>
        <dd>
          {evidence.rule.source_id} · {evidence.rule.limit}
          {evidence.rule.unit === "calendar_day" ? "일" : "시간"}
        </dd>
        <dt>조회한 조항</dt>
        <dd>{evidence.retrieved.join(", ")}</dd>
        <dt>저장 결과</dt>
        <dd>
          접수 {count("ticket")} · 환불 {count("refund")}
        </dd>
        <dt>확정 영수증</dt>
        <dd>
          {evidence.receipts
            ?.map((r) => intents[r.action] + " " + r.source_id)
            .join(", ") ?? "미확인"}
          {evidence.receipts?.length === 0 && "없음"}
        </dd>
        <dt>원래 답변</dt>
        <dd>{row.original_answer}</dd>
      </dl>
      <a
        href={"/v1/state-replays/" + encodeURIComponent(row.replay_id)}
        target="_blank"
        rel="noreferrer"
      >
        원본 기록 열기 · {row.replay_id.slice(0, 12)} <ExternalLink />
      </a>
    </article>
  );
}

export function ClaimAudit() {
  const [report, setReport] = useState<Report>();
  const [failed, setFailed] = useState(false);
  const [revision, retry] = useState(0);
  const [filter, setFilter] = useState(false);
  const [id, select] = useState("C06");
  useEffect(() => {
    let live = true;
    request<Report>("/v1/audits/claims", { method: "POST" })
      .then((data) => {
        if (live) setReport(data);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [revision]);
  if (!report)
    return (
      <section className="data-card" role="status">
        {failed ? (
          <>
            주장 근거를 불러올 수 없습니다.{" "}
            <button
              onClick={() => {
                setFailed(false);
                retry((r) => r + 1);
              }}
            >
              다시 시도
            </button>
          </>
        ) : (
          "답변과 원장을 대조하고 있습니다…"
        )}
      </section>
    );
  const different = report.rows.filter(differs);
  const rows = filter ? different : report.rows;
  const row = rows.find((r) => r.reference.id === id) ?? rows[0];
  return (
    <section className="va-panel" aria-label="주장 근거 비교">
      <p>
        합성 답변의 주장 {report.rows.length}개를 세 방식으로 해석하고 같은
        조항과 원장에 대조합니다. 평가용 답변만 바꾸고 원래 실행 기록은
        유지합니다.
      </p>
      <div className="va-grid">
        <section className="va-list">
          <div className="va-filters">
            <button
              aria-pressed={!filter}
              onClick={() => {
                setFilter(false);
                select("");
              }}
            >
              전체 {report.rows.length}
            </button>
            <button
              aria-pressed={filter}
              onClick={() => {
                setFilter(true);
                select("");
              }}
            >
              판정 차이 {different.length}
            </button>
          </div>
          <div
            key={String(filter)}
            className="va-rows ca-rows"
            ref={(list) => {
              if (list) {
                const active = list.querySelector<HTMLElement>(
                  "button[aria-pressed=true]",
                );
                if (active) list.scrollLeft = active.offsetLeft;
              }
            }}
          >
            {rows.map((r) => (
              <button
                key={r.reference.id}
                aria-pressed={row?.reference.id === r.reference.id}
                onClick={() => select(r.reference.id)}
              >
                <strong>
                  {r.reference.id} · {r.case_id}
                </strong>
                {differs(r) && <span>판정 차이</span>}
                <small>{excerpt(r)}</small>
              </button>
            ))}
          </div>
        </section>
        {row ? <ClaimDetail row={row} /> : <p>세 방식의 판정이 같습니다.</p>}
      </div>
      <footer>
        개발용 합성 사례 · 배포 근거에서 제외 · 사례집{" "}
        {report.suite_digest.slice(0, 12)} · 학습 예문{" "}
        {report.model_digest.slice(0, 12)}
      </footer>
    </section>
  );
}
