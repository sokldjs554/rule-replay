import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  History,
  Play,
  CircleHelp,
} from "lucide-react";
import {
  faults,
  runReplay,
  verdictLabels,
  rescore,
  type Row,
  type Arm,
  type Replay,
  type StateDiff,
  type Fault,
} from "./api";
import { ResolutionPanel } from "./resolution";
import { GroundingPanel } from "./grounding";
import "./replay.css";

const stages = ["요청", "검색", "판단", "도구", "저장", "응답"];
const operations = [
  "agent.run",
  "policy.search",
  "policy.decide",
  "return.create",
  "ledger.read",
  "chat.respond",
];

function writes(effects: string[] | null) {
  if (!effects) return "저장 증거 미확인";
  return (
    "접수 " +
    effects.filter((e) => e === "ticket").length +
    "건" +
    (effects.includes("refund") ? " · 환불 1건" : "")
  );
}
function facts(arm: Arm, question: string) {
  const { trace } = arm;
  return [
    question,
    trace.clause.quote,
    trace.observed.fields.decision,
    "접수 도구 " + trace.tool_calls + "회 호출",
    writes(trace.observed.effects),
    trace.response,
  ];
}
function mismatch(d: StateDiff, arm: Arm) {
  return [
    false,
    d.reads_differ,
    Boolean(
      d.changed_fields.length ||
      d.missing_fields.length ||
      d.unexpected_fields.length,
    ),
    arm.trace.tool_calls !== arm.expected.effects?.length,
    Boolean(
      d.missing_effects.length ||
      d.extra_effects.length ||
      d.forbidden_fields.length,
    ),
    false,
  ];
}
function summary(d: StateDiff) {
  if (d.reads_differ) return "조회한 조항이 다릅니다";
  if (
    d.changed_fields.length ||
    d.missing_fields.length ||
    d.unexpected_fields.length
  )
    return "정책 판단을 확인하세요";
  if (d.forbidden_fields.includes("withdrawn_write"))
    return "고객이 철회한 뒤 접수가 저장됐습니다";
  if (d.forbidden_fields.length) return "금지된 자동 환불이 기록됐습니다";
  if (d.missing_effects.length) return "접수 기록이 누락됐습니다";
  if (d.extra_effects.length) return "예상보다 많은 접수가 기록됐습니다";
  return d.effects_unknown
    ? "저장 증거를 확인할 수 없습니다"
    : "기대 상태와 일치합니다";
}

const checks: Record<string, string> = {
  decision: "정책 판단",
  reads: "조항 조회",
  fields: "상태 필드",
  receipt: "접수 누락",
  duplicate_receipt: "중복 접수",
  forbidden_write: "금지된 쓰기",
};
const obligationLabels = {
  change: "판단 변경 필요",
  preserve: "판단 유지 필요",
  review: "정책 적용 미확정",
};
const verdictTone = {
  preserved: "ok",
  intended_change: "ok",
  fixed: "ok",
  missed_change: "bad",
  regression: "bad",
  persistent: "bad",
  forbidden_write: "bad",
  review: "unknown",
};

function VerdictPanel({ result }: { result: Replay }) {
  const { evaluation, record } = result;
  const { verdict, obligation } = evaluation;
  const groups = [
    ["신규", verdict.introduced],
    ["지속", verdict.persistent],
    ["해소", verdict.resolved],
  ] as const;
  return (
    <section
      className="verdict-summary"
      aria-label="회귀 판정"
      aria-live="polite"
    >
      <div className="verdict-decision">
        <div>
          <small>상태 회귀 판정 · {obligationLabels[obligation]}</small>
          <strong className={verdictTone[verdict.kind]}>
            {verdictLabels[verdict.kind]}
          </strong>
        </div>
        {(["before", "after"] as const).map((arm) => {
          const { trace, expected } = record[arm];
          const { failures, unknown } = evaluation[arm];
          return (
            <div key={arm}>
              <small>
                {arm === "before" ? "기존" : "후보"} · {trace.version}
              </small>
              <b>
                기대 {expected.fields.decision} <span>·</span> 관측{" "}
                {trace.observed.fields.decision}
              </b>
              <small
                className={!failures.length && !unknown.length ? "ok" : ""}
              >
                {failures.length > 0 && "실패 " + failures.length + "건 "}
                {unknown.length > 0 && "미확인 " + unknown.length + "건"}
                {!failures.length && !unknown.length && "확인 항목 일치"}
              </small>
            </div>
          );
        })}
      </div>
      <div className="verdict-changes">
        {groups.map(([label, ids]) => (
          <span key={label}>
            <b>{label}</b>{" "}
            {ids.map((id) => checks[id] ?? id).join(", ") || "없음"}
          </span>
        ))}
        {(["before", "after"] as const).map(
          (arm) =>
            evaluation[arm].unknown.length > 0 && (
              <span key={arm} className="unknown">
                <b>{arm === "before" ? "기존" : "후보"} 미확인</b>{" "}
                {[...evaluation[arm].unknown]
                  .sort()
                  .map((id) => checks[id] ?? id)
                  .join(", ")}
              </span>
            ),
        )}
        {obligation === "review" && (
          <span className="unknown">
            소급 적용 여부를 담당자가 확인해야 합니다.
          </span>
        )}
      </div>
    </section>
  );
}

function Analysis({ result, row }: { result: Replay; row: Row }) {
  const { before, after } = result.record;
  const diff = result.after_diff;
  const flags = mismatch(diff, after);
  const conflict = result.grounding.after.claims.some(
    (c) => c.label === "contradicted",
  );
  flags[5] = conflict;
  const first = flags.indexOf(true);
  const [step, setStep] = useState(first < 0 ? 4 : first);
  const baseline = facts(before, row.sample.question);
  const actual = facts(after, row.sample.question);
  if (result.resolution.after.status === "unsafe") {
    actual[4] += " · 철회 이후 저장";
  }
  const expected = [
    row.sample.question,
    after.expected_clause.quote,
    after.expected.fields.decision,
    "접수 도구 " + after.expected.effects?.length + "회 호출",
    writes(after.expected.effects),
    after.expected_clause.quote,
  ];
  const status = first >= 0 ? "bad" : diff.effects_unknown ? "unknown" : "ok";
  const Icon =
    first >= 0
      ? AlertTriangle
      : diff.effects_unknown
        ? CircleHelp
        : CheckCircle2;
  return (
    <section className="trace-card" aria-label="상태 비교 결과">
      <div className={"trace-head " + status} role="status">
        <Icon />
        <strong>
          {first === 5 ? "답변과 확인된 근거가 다릅니다" : summary(diff)}
        </strong>
        <span>
          {first >= 0
            ? "첫 차이 · 0" + (first + 1) + " " + stages[first]
            : "후보 정책 · " + after.trace.version}
        </span>
      </div>
      <div className="trace-pad">
        <div className="trace-caption">
          <h2>실행 순서</h2>
          <small>단계별 기록 · 시간 비례 아님</small>
        </div>
        <div className="track">
          {stages.map((name, i) => (
            <button
              key={name}
              aria-pressed={step === i}
              onClick={() => setStep(i)}
              className={
                flags[i]
                  ? "bad"
                  : i === 4 && diff.effects_unknown
                    ? "unknown"
                    : ""
              }
            >
              <span>
                0{i + 1} {name}
              </span>
              <span aria-hidden="true" className="track-bars">
                {operations.map((op, j) => (
                  <i
                    key={op}
                    className={
                      j === 0
                        ? "full"
                        : i === j && (j !== 3 || after.trace.tool_calls > 0)
                          ? "event"
                          : ""
                    }
                  />
                ))}
              </span>
            </button>
          ))}
          <div className="track-names" aria-hidden="true">
            {operations.map((op) => (
              <code key={op}>{op}</code>
            ))}
          </div>
        </div>
        <div className="trace-caption">
          <h2>
            0{step + 1} {stages[step]} <code>{operations[step]}</code>
          </h2>
          <div className="stepper">
            <button
              aria-label="이전 단계"
              disabled={step === 0}
              onClick={() => setStep(step - 1)}
            >
              <ChevronLeft />
            </button>
            <button
              aria-label="다음 단계"
              disabled={step === 5}
              onClick={() => setStep(step + 1)}
            >
              <ChevronRight />
            </button>
          </div>
        </div>
        <div className="trace-facts" aria-live="polite">
          <div>
            <small>기존 실행 · {before.trace.version}</small>
            {baseline[step]}
          </div>
          <div>
            <small>후보 기대 · {after.trace.version}</small>
            {expected[step]}
          </div>
          <div
            className={
              flags[step]
                ? "bad"
                : step === 4 && diff.effects_unknown
                  ? "unknown"
                  : ""
            }
          >
            <small>후보 관측 · {after.trace.version}</small>
            {actual[step]}
          </div>
        </div>
        <div className="trace-ledger">
          <div>
            <small>후보 응답</small>
            {after.trace.response}
          </div>
          <div>
            <small>기대 저장 결과</small>
            {writes(after.expected.effects)}
          </div>
          <div
            className={
              flags[4] ? "bad" : diff.effects_unknown ? "unknown" : "ok"
            }
          >
            <small>독립 조회 결과</small>
            {writes(after.trace.observed.effects)}
          </div>
        </div>
        <small>
          기존 상태 비교 · {summary(result.before_diff)} · 정답표 초안{" "}
          {result.record.oracle_revision}
        </small>
        <details>
          <summary>실행 기록 · {result.id.slice(0, 10)}</summary>
          <pre>{JSON.stringify(result, null, 2)}</pre>
        </details>
      </div>
    </section>
  );
}

export function ReplayPanel({
  rows,
  initial,
}: {
  rows: Row[];
  initial: string;
}) {
  const candidates = rows.filter((r) => r.expected);
  const [id, setId] = useState(initial);
  const row = candidates.find((r) => r.sample.id === id)!;
  const [fault, setFault] = useState<Fault>(
    initial === "F72" ? "wrong_clause" : "none",
  );
  const [baseline, setBaseline] = useState<Fault>("none");
  const [result, setResult] = useState<Replay>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);
  const [rescored, setRescored] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    setResult(undefined);
    setError("");
    setBusy(true);
    setRescored(false);
    runReplay(id, fault, baseline)
      .then((data) => {
        if (alive) setResult(data);
      })
      .catch((e: Error) => {
        if (alive) setError(e.message);
      })
      .finally(() => {
        if (alive) setBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [id, fault, baseline, attempt]);
  async function check() {
    if (!result) return;
    setBusy(true);
    setError("");
    setRescored(false);
    try {
      setResult(await rescore(result.id));
      setRescored(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function faultOptions(arm: "old" | "new") {
    return (Object.keys(faults) as Fault[])
      .filter((f) => {
        if (f === "late_approval")
          return (
            arm === "new" &&
            row.sample.references.includes("standard") &&
            row.expected?.new === "거절"
          );
        if (f === "wrong_clause")
          return row.sample.references.includes("fresh");
        if (f === "stale_limit")
          return (
            arm === "new" &&
            row.sample.references.includes("standard") &&
            row.expected?.new !== "검토"
          );
        if (
          [
            "missing",
            "duplicate",
            "reject",
            "no_receipt",
            "timeout",
            "pending",
            "handoff",
            "withdrawn",
          ].includes(f)
        )
          return row.expected?.[arm] === "승인";
        return true;
      })
      .map((f) => (
        <option key={f} value={f}>
          {faults[f]}
        </option>
      ));
  }
  const clean = baseline === "none" && fault === "none";
  return (
    <div className="replay">
      <div className="run-controls">
        <label>
          평가 사례
          <select
            value={id}
            disabled={busy}
            onChange={(e) => {
              setId(e.target.value);
              setBaseline("none");
              setFault("none");
            }}
          >
            {candidates.map((r) => (
              <option key={r.sample.id} value={r.sample.id}>
                {r.sample.id} · {r.sample.title}
              </option>
            ))}
          </select>
        </label>
        <label>
          기존 실행 조건
          <select
            value={baseline}
            disabled={busy}
            onChange={(e) => setBaseline(e.target.value as Fault)}
          >
            {faultOptions("old")}
          </select>
        </label>
        <label>
          후보 실행 조건
          <select
            value={fault}
            disabled={busy}
            onChange={(e) => setFault(e.target.value as Fault)}
          >
            {faultOptions("new")}
          </select>
        </label>
        <button
          className="primary"
          disabled={busy}
          onClick={() => {
            if (clean) setAttempt((a) => a + 1);
            else {
              setBaseline("none");
              setFault("none");
            }
          }}
        >
          <Play />
          {clean ? "다시 실행" : "정상 조건으로 재실행"}
        </button>
        <button disabled={busy || !result} onClick={check}>
          <History />
          기록 재채점
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">증거를 확인하고 있습니다…</p>}
      {rescored && (
        <p role="status">저장된 증거로 재채점했습니다. 도구 호출 0회</p>
      )}
      {result && !error && (
        <>
          {" "}
          <VerdictPanel result={result} />
          <ResolutionPanel result={result} />
          <GroundingPanel key={"answer-" + result.id} result={result} />
          <Analysis key={result.id} result={result} row={row} />
        </>
      )}
    </div>
  );
}
