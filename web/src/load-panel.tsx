import { useEffect, useState } from "react";
import { ChevronDown, Download, Layers } from "lucide-react";
import { request } from "./api";
import "./load-panel.css";

const url = "/v1/experiments/load";
type Attempt = {
  client: number;
  sequence: number;
  start_us: number;
  response_us: number;
  worker_us: number;
  finish_us: number;
};
type Slice = {
  start_s: number;
  accepted: number;
  longest_wait: Attempt | null;
};
type Profile = {
  clients: number;
  mean_submit_us: number | null;
  mean_wait_us: number | null;
  mean_work_us: number | null;
  worker_busy_us: number;
  timeline: Slice[];
};
type Report = {
  info: {
    stages: { clients: number; db_peak: number; verified: number }[];
    seconds: number;
    workers: number;
    delay_ms: number;
    sqlite: string;
    digest: string;
  };
  profiles: Profile[];
  slice_seconds: number;
};
const count = (value: number) => value.toLocaleString("ko-KR");
const ms = (value: number | null) =>
  value === null
    ? "—"
    : (value / 1000).toLocaleString("ko-KR", {
        minimumFractionDigits: 3,
        maximumFractionDigits: 3,
      });
const wait = (row: Attempt) => row.worker_us - row.response_us;
const phases = ["접수 응답", "워커 대기", "워커 처리"];

function Breakdown({ values }: { values: number[] }) {
  const total = values.reduce((a, b) => a + b, 0);
  return (
    <>
      <div className="ld-track" aria-hidden>
        {values.map((value, i) => (
          <i key={i} style={{ flex: value }} />
        ))}
      </div>
      <dl className="ld-times">
        {values.map((value, i) => (
          <div key={i}>
            <dt>{phases[i]}</dt>
            <dd>{ms(value)} ms</dd>
          </div>
        ))}
        <div>
          <dt>전체</dt>
          <dd>{ms(total)} ms</dd>
        </div>
      </dl>
    </>
  );
}

function Timeline({ profile, step }: { profile: Profile; step: number }) {
  const slices = profile.timeline;
  const [choice, choose] = useState<number>();
  const current =
    slices.find((s) => s.start_s === choice) ??
    slices.reduce((a, b) =>
      b.longest_wait &&
      (!a.longest_wait || wait(b.longest_wait) > wait(a.longest_wait))
        ? b
        : a,
    );
  const max = Math.max(
    1,
    ...slices.map((s) => (s.longest_wait ? wait(s.longest_wait) : 0)),
  );
  const row = current.longest_wait;
  return (
    <div className="ld-layout">
      <div>
        <div className="ld-title">
          <b>구간별 최장 대기</b>
          <small>요청 시작 기준 · {step}초 단위</small>
        </div>
        <div role="group" aria-label="구간별 최장 대기" className="ld-chart">
          {slices.map((s) => {
            const value = s.longest_wait ? wait(s.longest_wait) : null;
            const title =
              s.start_s +
              "~" +
              (s.start_s + step) +
              "초 · " +
              ms(value) +
              " ms";
            return (
              <button
                key={s.start_s}
                disabled={!s.longest_wait}
                aria-pressed={current === s}
                aria-label={title}
                title={title}
                onClick={() => choose(s.start_s)}
              >
                <span>
                  <i style={{ height: (100 * (value ?? 0)) / max + "%" }} />
                </span>
                {s.start_s}
              </button>
            );
          })}
        </div>
        <small>
          가로축은 구간 시작 시각(초)입니다. 막대를 선택하면 해당 구간에서 가장
          오래 기다린 요청을 확인할 수 있습니다.
        </small>
      </div>
      <div className="ld-sample" aria-live="polite">
        {row ? (
          <>
            <small>
              {current.start_s}~{current.start_s + step}초 · 접수{" "}
              {count(current.accepted)}건 중 최장 대기
            </small>
            <strong>
              클라이언트 {row.client} · 요청 #{count(row.sequence)}
            </strong>
            <Breakdown
              values={[
                row.response_us - row.start_us,
                wait(row),
                row.finish_us - row.worker_us,
              ]}
            />
          </>
        ) : (
          <small>이 단계에 접수된 작업이 없습니다.</small>
        )}
      </div>
    </div>
  );
}

function Explorer({ report }: { report: Report }) {
  const { info, profiles } = report;
  const [level, select] = useState(20);
  const current = profiles.find((p) => p.clients === level)!;
  const stage = info.stages.find((s) => s.clients === level)!;
  const values = [
    current.mean_submit_us,
    current.mean_wait_us,
    current.mean_work_us,
  ];
  const busy = (100 * current.worker_busy_us) / (info.seconds * 1_000_000);
  return (
    <>
      <p>
        클라이언트마다 한 번에 한 건씩 요청했습니다. 워커 {info.workers}개가
        모의 모델 대기 {info.delay_ms}ms와 실제 채점을 처리했습니다. 선택한
        단계의 시간은 로컬 측정값입니다.
      </p>
      <div className="ld-title">
        <b>동시 클라이언트</b>
        <small>평균 워커 대기 · ms</small>
      </div>
      <div role="group" aria-label="동시 클라이언트" className="ld-levels">
        {profiles.map((p) => (
          <button
            key={p.clients}
            aria-label={"클라이언트 " + p.clients + "개"}
            aria-pressed={p.clients === level}
            onClick={() => select(p.clients)}
          >
            <b>{p.clients}개</b>
            <span>{ms(p.mean_wait_us)}</span>
          </button>
        ))}
      </div>
      <div className="ld-metrics">
        <div>
          <small>DB 완료 대조</small>
          <b>{count(stage.verified)}건</b>
        </div>
        <div>
          <small>최대 DB 연결</small>
          <b>{stage.db_peak}개</b>
        </div>
        <div>
          <small>워커 점유율</small>
          <b>{busy.toFixed(1)}%</b>
        </div>
      </div>
      <small>
        완료 대조에는 {info.seconds}초 이후 마친 작업도 포함합니다. 점유율은
        측정 시간 안에 워커가 작업을 맡고 있던 비율입니다.
      </small>
      {values.every((v): v is number => v !== null) && (
        <div className="ld-means">
          <b>접수된 작업당 평균 시간</b>
          <Breakdown values={values} />
          <small>
            워커 대기는 202 응답 수신부터 워커 실행 시작까지입니다. 워커
            처리에는 모의 모델 대기가 포함됩니다.
          </small>
        </div>
      )}
      <Timeline key={level} profile={current} step={report.slice_seconds} />
      <footer>
        <small>
          로컬 HTTP · SQLite {info.sqlite} · {info.digest.slice(0, 12)}
        </small>
        <a download="rule-replay-load.csv" href={url + ".csv"}>
          <Download size={16} />
          전체 단계 CSV
        </a>
      </footer>
    </>
  );
}

function FetchLoad() {
  const [data, setData] = useState<Report>();
  const [error, setError] = useState(false);
  const [revision, retry] = useState(0);
  useEffect(() => {
    let active = true;
    request<Report>(url)
      .then((result) => {
        if (active) setData(result);
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
    };
  }, [revision]);
  if (data) return <Explorer report={data} />;
  if (error)
    return (
      <div role="alert">
        부하 기록을 불러올 수 없습니다.{" "}
        <button
          onClick={() => {
            setError(false);
            retry((n) => n + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  return <p role="status">부하 기록을 확인하고 있습니다…</p>;
}

export function LoadPanel() {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="ld-panel"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        <Layers size={19} />
        동시 요청 분석
        <ChevronDown size={18} />
      </summary>
      {open && (
        <div role="region" aria-label="동시 요청 분석">
          <FetchLoad />
        </div>
      )}
    </details>
  );
}
