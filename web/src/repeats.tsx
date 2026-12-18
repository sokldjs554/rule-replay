import { useState } from "react";
import {
  ChevronDown,
  Play,
  Repeat2,
  CircleCheck,
  CircleAlert,
  CircleHelp,
} from "lucide-react";
import { faults, request } from "./api";
import "./repeats.css";

const choices = [
  "none",
  "missing",
  "duplicate",
  "reject",
  "unavailable",
] as const;
type Scenario = (typeof choices)[number];
type Attempt = {
  repeat: number;
  decision: string;
  response: string;
  calls: number;
  tickets: number | null;
  status: "pass" | "fail" | "unknown";
};
const labels = { pass: "통과", fail: "실패", unknown: "미확인" };

type Report = {
  runs: Attempt[];
  consistency: {
    cases: number;
    all_pass: number;
    failed: number;
    incomplete: number;
    pass_k: number | null;
    comparable: number;
    flips: number;
    flip_rate: number | null;
  };
};

const percent = (rate: number | null) =>
  rate === null
    ? "계산 불가"
    : (rate * 100).toLocaleString("ko-KR", { maximumFractionDigits: 1 }) + "%";

function Summary({ report }: { report: Report }) {
  const { consistency: stats, runs } = report;
  const status = stats.failed ? "fail" : stats.incomplete ? "unknown" : "pass";
  const Icon = { fail: CircleAlert, unknown: CircleHelp, pass: CircleCheck }[
    status
  ];
  const rounds = (kind: Attempt["status"]) =>
    runs
      .filter((row) => row.status === kind)
      .map((row) => row.repeat)
      .join("·");
  const note = [
    stats.all_pass ? "모든 회차에서 판정과 접수 기록이 일치했습니다." : "",
    stats.failed ? rounds("fail") + "회차 검증 실패" : "",
    rounds("unknown") ? rounds("unknown") + "회차 저장 증거 미확인" : "",
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <section
      className="repeat-stats"
      aria-label="반복 일관성"
      aria-live="polite"
    >
      <dl>
        <div>
          <dt>전체 회차 통과율</dt>
          <dd>{percent(stats.pass_k)}</dd>
          <small>
            {stats.all_pass}/{stats.cases}개 사례가 {runs.length}회 모두 통과
          </small>
        </div>
        <div>
          <dt>판정 전환율</dt>
          <dd>{percent(stats.flip_rate)}</dd>
          <small>
            연속 {stats.comparable}쌍 중 {stats.flips}쌍에서 판정 변경
          </small>
        </div>
      </dl>
      <p data-state={status}>
        <Icon />
        {note}
      </p>
    </section>
  );
}

export function RepeatPreview() {
  const [plan, setPlan] = useState<Scenario[]>(["none", "missing", "none"]);
  const [report, setReport] = useState<Report>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function edit(next: Scenario[]) {
    setPlan(next);
    setReport(undefined);
    setError("");
  }
  async function run() {
    setBusy(true);
    setError("");
    setReport(undefined);
    try {
      const result = await request<Report>("/v1/experiments/repeats", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ faults: plan }),
      });
      setReport(result);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="repeat-preview">
      <summary>
        <Repeat2 />
        <strong>반복 검증</strong>
        <span>R10 · 합성 주문</span>
        <ChevronDown />
      </summary>
      <div className="repeat-inside">
        <p>
          같은 주문을 회차마다 새로 실행해 v8의 승인 답변과 접수 내역을
          대조합니다. 정상이라면 한 건이 접수됩니다.
        </p>
        <div className="repeat-bar">
          <div role="group" aria-label="반복 횟수">
            {[3, 5].map((n) => (
              <button
                key={n}
                disabled={busy}
                aria-pressed={n === plan.length}
                onClick={() =>
                  n !== plan.length &&
                  edit(
                    n === 3
                      ? plan.slice(0, 3)
                      : [...plan.slice(0, 3), "none", "none"],
                  )
                }
              >
                {n}회
              </button>
            ))}
          </div>
          <button className="primary" disabled={busy} onClick={run}>
            <Play />
            {busy ? "실행 중…" : "반복 실행"}
          </button>
        </div>
        {report && <Summary report={report} />}
        <ol aria-label="회차별 검증 결과" aria-live="polite" aria-busy={busy}>
          {plan.map((fault, i) => {
            const row = report?.runs[i];
            return (
              <li key={i} data-result={row?.status}>
                <label>
                  {i + 1}회
                  <select
                    aria-label={String(i + 1) + "회 조건"}
                    disabled={busy}
                    value={fault}
                    onChange={(e) =>
                      edit(
                        plan.map((x, j) =>
                          i === j ? (e.target.value as Scenario) : x,
                        ),
                      )
                    }
                  >
                    {choices.map((c) => (
                      <option key={c} value={c}>
                        {faults[c]}
                      </option>
                    ))}
                  </select>
                </label>
                {row ? (
                  <>
                    <div className="repeat-message">
                      <b>{row.decision}</b> {row.response}
                    </div>
                    <div className="repeat-count">
                      호출 {row.calls}회 · 접수{" "}
                      {row.tickets === null ? "미확인" : row.tickets + "건"}
                    </div>
                    <strong>{labels[row.status]}</strong>
                  </>
                ) : (
                  <span>{busy ? "확인 중" : "실행 대기"}</span>
                )}
              </li>
            );
          })}
        </ol>
        {error && <p role="alert">{error}</p>}
        <small>
          각 회차는 독립된 모의 원장을 사용합니다. 배포 판정과 승인 이력은
          유지됩니다.
        </small>
      </div>
    </details>
  );
}
