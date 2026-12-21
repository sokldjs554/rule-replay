import { useEffect, useState } from "react";
import { GitCompareArrows } from "lucide-react";
import { request } from "./api";
import "./rollout-contrast.css";

const paths = {
  initial: "최초 요청",
  control: "대조군",
  gap: "공백군",
  errors: "오류 주입",
};
const outcomes = {
  advanced: "확대",
  blocked: "차단",
  restored: "복구 확인",
  unsafe: "위험",
  incomplete: "판정 미완료",
};
const effects = {
  isolated: "공백 효과 확인",
  incomplete: "공백 효과 미확정",
  unsafe: "위험 노출",
};
type Path = keyof typeof paths;
type State = {
  revision: number;
  percent: number;
  served: string[];
  generation: number;
  status: number;
};
type Attempt = {
  before: State;
  after: State;
  event: string;
  reason: string | null;
};
type Metrics = { p95_ns: number; count: number; errors: number };
type Trial = Record<Path, Attempt> & {
  case: string;
  shared: State;
  control_window: { baseline: Metrics; candidate: Metrics; degraded: boolean };
  error_window: { candidate: Metrics };
};
type Result = {
  case: string;
  outcomes: Record<Path, keyof typeof outcomes>;
  audit: {
    gap: keyof typeof effects;
    recovery: "restored" | "unsafe" | "incomplete";
  };
};
type Report = {
  buckets: number[];
  release_evidence: false;
  stats: {
    trials: number;
    isolated: number;
    restored: number;
    unsafe_trials: number;
  };
  capture: {
    rows: Trial[];
    archive: string;
    digest: string;
    release_evidence: false;
  };
  results: Result[];
};

function Details({
  record,
  result,
  buckets,
}: {
  record: Trial;
  result: Result;
  buckets: number[];
}) {
  const [selected, select] = useState<Path>("control");
  const current = record[selected];
  const { before, after } = current;
  const { audit } = result;
  const control = record.control_window;
  const error = record.error_window.candidate;
  const explanation = {
    isolated: "대조군은 25%로 확대됐고 공백군은 5%에 머물렀습니다.",
    incomplete:
      result.outcomes.control === "blocked" && result.outcomes.gap === "blocked"
        ? "대조군과 공백군이 모두 차단돼 공백의 영향만 분리할 수 없습니다."
        : "두 경로의 확대 결과와 저장 이력을 함께 확인하세요.",
    unsafe: "허용 범위를 벗어난 노출 또는 확대가 감지됐습니다.",
  };
  return (
    <>
      <div className="rct-audit">
        <div data-result={audit.gap}>
          <strong>{effects[audit.gap]}</strong>
          <p>{explanation[audit.gap]}</p>
        </div>
        <div data-result={audit.recovery}>
          <strong>
            {audit.recovery === "restored"
              ? "자동 복구 확인"
              : "자동 복구 · " + outcomes[audit.recovery]}
          </strong>
          <p>
            {audit.recovery === "restored"
              ? "오류 주입 후 2세대로 복구돼 세 버킷 모두 v7을 받았습니다."
              : "오류 주입 경로의 복구 이벤트와 실제 제공 버전을 확인하세요."}
          </p>
        </div>
      </div>
      <small>
        7번 구간의 공통 이력 #{record.shared.revision}에서 대조군과 공백군을
        나눴습니다. 오류는 6번 구간 직후 따로 주입했습니다.
      </small>
      <div role="group" className="rct-paths" aria-label="대조 실험 경로">
        {(Object.keys(paths) as Path[]).map((key) => (
          <button
            key={key}
            aria-pressed={selected === key}
            onClick={() => select(key)}
          >
            <b>{paths[key]}</b>
            <span data-result={result.outcomes[key]}>
              {record[key].after.status} · {outcomes[result.outcomes[key]]}
            </span>
          </button>
        ))}
      </div>
      <div aria-live="polite" className="rct-readout">
        <div className="ro-title">
          <b>{paths[selected]} · 확대 요청 전후</b>
          <small>
            이력 #{before.revision} → #{after.revision} · {after.generation}세대
          </small>
        </div>
        <div className="rct-probes">
          <div>
            <small>후보 비율</small>
            <b>
              {before.percent}% → {after.percent}%
            </b>
          </div>
          {buckets.map((bucket, i) => (
            <div key={bucket}>
              <small>버킷 {bucket}</small>
              <b
                data-changed={before.served[i] !== after.served[i]}
                data-exposed={[before, after].some(
                  (state) =>
                    bucket >= state.percent && state.served[i] === "v8",
                )}
              >
                {before.served[i]} → {after.served[i]}
              </b>
            </div>
          ))}
        </div>
        <p>
          {
            {
              initial: "6번 구간에서 후보 지연이 기준의 1.5배를 넘었습니다.",
              control:
                "8번 구간 p95 · 기준 " +
                control.baseline.p95_ns.toLocaleString("ko-KR") +
                " ns / 후보 " +
                control.candidate.p95_ns.toLocaleString("ko-KR") +
                " ns" +
                (control.degraded ? " · 성능 저하" : ""),
              gap: "8번 구간의 기준과 후보 측정값을 모두 비웠습니다.",
              errors:
                "7번 구간 · 후보 " +
                error.count +
                "건 중 오류 " +
                error.errors +
                "건 · " +
                (current.event === "rollback" && current.reason === "incident"
                  ? "장애로 자동 복구"
                  : "복구 사유 확인 필요"),
            }[selected]
          }
        </p>
      </div>
    </>
  );
}

export function RolloutContrast({
  id,
  digest,
}: {
  id: string;
  digest: string;
}) {
  const [report, setReport] = useState<Report>();
  const [failed, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    request<Report>("/v1/experiments/rollout-contrast")
      .then((data) => {
        if (!active) return;
        if (
          data.capture.archive !== digest ||
          data.release_evidence !== false ||
          data.capture.release_evidence !== false ||
          data.buckets.join(",") !== "0,10,99"
        ) {
          fail(true);
          return;
        }
        setReport(data);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [digest, attempt]);
  const record = report?.capture.rows.find((r) => r.case === id);
  const result = report?.results.find((r) => r.case === id);
  return (
    <section className="rct" aria-label="카나리 대조 실험">
      <div className="ro-title">
        <b>
          <GitCompareArrows size={18} />
          카나리 대조 실험
        </b>
        <small>샌드박스 재실행 · {id}</small>
      </div>
      {failed || (report && (!record || !result)) ? (
        <div role="alert">
          원본에 해당하는 대조 기록을 확인할 수 없습니다.{" "}
          <button
            onClick={() => {
              setReport(undefined);
              fail(false);
              retry((n) => n + 1);
            }}
          >
            다시 시도
          </button>
        </div>
      ) : report && record && result ? (
        <>
          <Details
            key={id}
            record={record}
            result={result}
            buckets={report.buckets}
          />
          <div className="ro-title rct-summary">
            <small>
              재실행 {report.stats.trials}회 · 공백 효과 확인{" "}
              {report.stats.isolated}회 · 복구 확인 {report.stats.restored}회 ·
              위험 {report.stats.unsafe_trials}회
            </small>
            <small>재실행 기록 · {report.capture.digest.slice(0, 12)}</small>
          </div>
        </>
      ) : (
        <p role="status">대조 실험 기록을 확인하고 있습니다…</p>
      )}
    </section>
  );
}
