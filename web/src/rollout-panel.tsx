import { ProjectLink } from "./project-link";
import { useEffect, useState } from "react";
import { ChevronDown, Download, History } from "lucide-react";
import { request } from "./api";
import { RolloutContrast } from "./rollout-contrast";
import { RolloutFollowup } from "./rollout-followup";
import "./rollout-panel.css";

const url = "/v1/experiments/rollout";
const scenarios = {
  normal: [
    "정상 전환",
    "5%와 25%에서 각각 6개 구간을 관측한 뒤 확대를 요청했습니다.",
  ],
  failure: [
    "검증 실패",
    "반품 정책 검증에 결함을 주입하고 승인과 카나리 전환을 요청했습니다.",
  ],
  sha: [
    "승인 후 SHA 변경",
    "승인 후 빌드의 커밋 식별자를 바꾸고 이전 승인으로 전환을 요청했습니다.",
  ],
  gap: [
    "관측 중단",
    "5% 관측 후 다음 구간의 데이터를 비우고 25% 확대를 요청했습니다.",
  ],
  incident: [
    "카나리 장애",
    "홀수 회차는 접수 누락을 한 번, 짝수 회차는 오류율 상승을 두 구간 연속 주입했습니다.",
  ],
};
type Scenario = keyof typeof scenarios;
const labels = {
  verify: "검증",
  approve: "승인",
  canary: "카나리",
  sampled: "연속 관측",
  observe: "추가 관측",
  advance: "확대 요청",
};
const faults = {
  none: "",
  missing: "접수 누락",
  reject: "승인 대상 거절",
  refund: "금지된 환불",
  duplicate: "중복 접수",
  stale_limit: "이전 기한 안내",
};
type Step = {
  step: keyof typeof labels;
  status: number;
  percent: number;
  revision: number;
  served: string[];
  generation: number;
  ready: boolean;
  stale: boolean;
};
type Metrics = { count: number; errors: number; p95_ns: number };
type Event = {
  action: string;
  elapsed_s: number;
  window: null | {
    mode: string;
    slot: number;
    baseline: Metrics | null;
    candidate: Metrics | null;
    critical: boolean;
    degraded: boolean;
  };
};
type Trial = {
  scenario: Scenario;
  number: number;
  release_id: string;
  commit: string;
  fault: keyof typeof faults;
  steps: Step[];
  events: Event[];
};
const verdictNames = {
  pass: "통과",
  unsafe: "중대 오통과",
  incomplete: "판정 미완료",
};
type Result = {
  number: number;
  verdict: keyof typeof verdictNames;
  ready_before_gap: boolean | null;
};
type Stats = {
  trials: number;
  passed: number;
  unsafe: number;
  incomplete: number;
  normal_rate: number | null;
  restore_rate: number | null;
  meets_target: boolean | null;
};
type Summary = { scenario: Scenario; stats: Stats; results: Result[] };
type Report = {
  stats: Stats;
  summaries: Summary[];
  capture: { rows: Trial[]; base_commit: string; digest: string };
};

function Checkpoint({ row }: { row: Trial }) {
  const [index, pick] = useState(row.steps.length - 1);
  const current = row.steps[index];
  const event = row.events[current.revision - 1];
  const w = event.window;
  const cause = current.stale
    ? "승인 대상 변경"
    : row.fault !== "none"
      ? faults[row.fault]
      : w?.critical
        ? "접수 누락"
        : w?.mode === "gap"
          ? "관측 자료 없음"
          : w?.degraded
            ? "성능 저하"
            : current.ready
              ? "확대 가능"
              : null;
  return (
    <div className="ro-body">
      <div>
        <div className="ro-title">
          <b>전환 요청 기록</b>
          <small>선택한 시점의 응답</small>
        </div>
        <div className="ro-steps" role="group" aria-label="전환 요청 기록">
          {row.steps.map((step, i) => (
            <button key={i} aria-pressed={index === i} onClick={() => pick(i)}>
              <span>{String(i + 1).padStart(2, "0")}</span>
              <b>{labels[step.step]}</b>
              <span data-blocked={step.status === 409}>
                {step.status === 409 ? "409 거부" : step.status}
              </span>
              <span>{step.percent}%</span>
            </button>
          ))}
        </div>
      </div>
      <div className="ro-detail" aria-live="polite">
        <div className="ro-title">
          <b>
            {labels[current.step]} · 후보 {current.percent}%
          </b>
          <small>
            {event.elapsed_s / 60}분 · {current.generation}세대
          </small>
        </div>
        <div className="ro-probes">
          {current.served.map((version, i) => (
            <div key={i}>
              <small>대화 {i === 0 ? "A · 버킷 0" : "B · 버킷 99"}</small>
              <strong data-version={version}>{version}</strong>
            </div>
          ))}
        </div>
        <b>마지막 반영 이벤트</b>
        <div className="ro-event">
          {event.action === "rollback"
            ? "자동 복구"
            : event.action === "observe"
              ? "관측"
              : labels[event.action as keyof typeof labels]}
          {cause && <> · {cause}</>}
        </div>
        {w && (
          <div className="ro-window">
            <small>{w.slot}번 구간 · 기준 / 후보</small>
            <div>
              요청 수{" "}
              <span>
                {w.baseline?.count ?? "—"} / {w.candidate?.count ?? "—"}
              </span>
            </div>
            <div>
              오류 수{" "}
              <span>
                {w.baseline?.errors ?? "—"} / {w.candidate?.errors ?? "—"}
              </span>
            </div>
            <div>
              라우팅 p95 (ns){" "}
              <span>
                {w.baseline?.p95_ns ?? "—"} / {w.candidate?.p95_ns ?? "—"}
              </span>
            </div>
          </div>
        )}
        <small>실행 ID · {row.release_id.slice(0, 12)}</small>
      </div>
    </div>
  );
}
function rate(value: number | null) {
  return value === null
    ? "—"
    : new Intl.NumberFormat("ko-KR", {
        style: "percent",
        maximumFractionDigits: 1,
      }).format(value);
}

function Overview({ stats, summaries }: Pick<Report, "stats" | "summaries">) {
  const normal = summaries.find((s) => s.scenario === "normal")!.stats;
  const incident = summaries.find((s) => s.scenario === "incident")!.stats;
  return (
    <div className="ro-overview" role="group" aria-label="배포 실험 집계">
      <div>
        <small>시나리오 통과</small>
        <strong>
          {stats.passed} / {stats.trials}
        </strong>
        <small>판정 미완료 {stats.incomplete}회</small>
      </div>
      <div>
        <small>정상 전환율</small>
        <strong>{rate(stats.normal_rate)}</strong>
        <small>
          {normal.trials}회 중 {normal.passed}회 전체 전환
        </small>
      </div>
      <div>
        <small>장애 복구율</small>
        <strong>{rate(stats.restore_rate)}</strong>
        <small>
          {incident.trials}회 중 {incident.passed}회 복구 확인
        </small>
      </div>
      <div>
        <small>중대 오통과</small>
        <strong data-verdict={stats.unsafe ? "unsafe" : undefined}>
          {stats.unsafe}회
        </strong>
        <small>
          {stats.meets_target === null
            ? "집계 중"
            : stats.meets_target
              ? "0건 목표 달성"
              : "0건 목표 미달"}
        </small>
      </div>
    </div>
  );
}

function explanation(result: Result, row: Trial) {
  if (result.verdict === "pass") return scenarios[row.scenario][1];
  if (result.verdict === "unsafe")
    return "승인과 확대 응답, 두 대화의 실제 제공 버전을 순서대로 확인하세요.";
  if (result.ready_before_gap === false)
    return "관측 중단 전부터 확대 조건을 충족하지 못했습니다. 연속 관측 구간을 확인하세요.";
  const last = row.steps[row.steps.length - 1];
  if (
    row.scenario === "normal" &&
    last.step === "advance" &&
    last.status === 409
  )
    return (
      "후보 " +
      last.percent +
      "%에서 확대가 거부됐습니다. 마지막 관측 구간의 오류와 지연을 확인하세요."
    );
  return "기대 경로와 일치하는지 확인할 증거가 부족합니다.";
}

function Viewer({ capture, stats, summaries }: Report) {
  const [scenario, select] = useState<Scenario>("incident");
  const [number, choose] = useState(1);
  const caseId = scenario + "-" + String(number).padStart(2, "0");
  const row = capture.rows.find(
    (r) => r.number === number && r.scenario === scenario,
  )!;
  const result = summaries
    .find((s) => s.scenario === scenario)!
    .results.find((r) => r.number === number)!;
  const exceptions = summaries.flatMap((s) =>
    s.results
      .filter((r) => r.verdict !== "pass")
      .map((r) => ({ ...r, scenario: s.scenario })),
  );
  return (
    <>
      <p>
        합성 검토 자료와 모의 시계로 실행한 샌드박스 기록입니다. 올바른 차단도
        통과로 집계하며 운영 배포 승인에는 사용하지 않습니다.
      </p>
      <Overview stats={stats} summaries={summaries} />
      {exceptions.length > 0 && (
        <div className="ro-exceptions" role="group" aria-label="추가 확인">
          <b>추가 확인</b>
          {exceptions.map((e) => (
            <button
              key={e.scenario + e.number}
              data-verdict={e.verdict}
              aria-pressed={e.scenario === scenario && e.number === number}
              onClick={() => {
                select(e.scenario);
                choose(e.number);
              }}
            >
              {scenarios[e.scenario][0]} {e.number}회차
              {e.verdict === "unsafe" && " · 중대 오통과"}
            </button>
          ))}
        </div>
      )}
      <div className="ro-types" role="group" aria-label="실험 조건">
        {summaries.map(({ scenario: s, stats: group }) => (
          <button
            key={s}
            aria-pressed={s === scenario}
            onClick={() => select(s)}
          >
            <span>{scenarios[s][0]}</span>
            <small>
              통과 {group.passed} / {group.trials}
            </small>
          </button>
        ))}
      </div>
      <div className="ro-title">
        <label>
          실험 회차{" "}
          <select
            aria-label="실험 회차"
            value={number}
            onChange={(e) => choose(Number(e.target.value))}
          >
            {capture.rows
              .filter((r) => r.scenario === scenario)
              .map((r) => (
                <option key={r.number} value={r.number}>
                  {r.number}회차
                </option>
              ))}
          </select>
        </label>
        <small>
          기준 커밋 {capture.base_commit.slice(0, 7)}{" "}
          {scenario === "sha" && "→ 모의 SHA " + row.commit.slice(0, 7)}{" "}
          {row.fault !== "none" && "· " + faults[row.fault]}
        </small>
      </div>
      <p className="ro-verdict" aria-live="polite">
        <b data-verdict={result.verdict}>{verdictNames[result.verdict]}</b>{" "}
        {explanation(result, row)}
      </p>
      <Checkpoint key={row.release_id} row={row} />
      {result.verdict === "incomplete" &&
        (scenario === "normal" || scenario === "gap") && (
          <RolloutContrast
            key={capture.digest}
            id={caseId}
            digest={capture.digest}
          />
        )}
      {(scenario === "normal" || scenario === "gap") && (
        <RolloutFollowup
          key={"followup-" + row.release_id}
          id={caseId}
          digest={capture.digest}
        />
      )}
      <footer>
        <small>각 조건 20회 · 모의 시간 · {capture.digest.slice(0, 12)}</small>
        <ProjectLink href={url + ".json"} download="rule-replay-rollout.json">
          <Download size={16} />
          전체 기록 JSON
        </ProjectLink>
      </footer>
    </>
  );
}
function FetchRollout() {
  const [data, setData] = useState<Report>();
  const [failed, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    request<Report>(url)
      .then((value) => {
        if (active) setData(value);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  if (data) return <Viewer {...data} />;
  if (failed)
    return (
      <div role="alert">
        배포 실험 기록을 불러올 수 없습니다.{" "}
        <button
          onClick={() => {
            fail(false);
            retry((n) => n + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  return <p role="status">기록을 확인하고 있습니다…</p>;
}
export function RolloutPanel() {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="ro-panel"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        <History size={19} />
        배포 차단 및 복구 기록
        <ChevronDown size={18} />
      </summary>
      {open && (
        <div role="region" aria-label="배포 차단 및 복구 기록">
          <FetchRollout />
        </div>
      )}
    </details>
  );
}
