import { useEffect, useState } from "react";
import { Activity, ChevronDown, Download } from "lucide-react";
import { request } from "./api";
import "./api-timing.css";

const url = "/v1/experiments/api-timing";
const labels = {
  submit_us: "평가 접수",
  status_us: "상태 조회",
  completion_us: "완료 확인까지",
};
type Metric = keyof typeof labels;
type Sample = Record<Metric, number> & { round: number; sequence: number };
type Bucket = {
  lower_us: number;
  upper_us: number | null;
  count: number;
  slowest: Sample | null;
};
type Report = {
  info: {
    rounds: number;
    count: number;
    warmup_seconds: number;
    sqlite: string;
    digest: string;
    os: string;
    machine: string;
  };
  series: { round_id: number; metric: Metric; buckets: Bucket[] }[];
};

const metrics = Object.keys(labels) as Metric[];
const ms = (us: number) => (us / 1000).toFixed(3) + " ms";
const format = (n: number) => n.toLocaleString("ko-KR");
function range(b: Bucket) {
  const lo = b.lower_us / 1000;
  return b.upper_us === null ? lo + " 이상" : lo + " – " + b.upper_us / 1000;
}

function Trace({ sample, metric }: { sample: Sample; metric: Metric }) {
  const middle = sample.completion_us - sample.submit_us - sample.status_us;
  return (
    <div className="at-proof" aria-live="polite">
      <small>선택 구간에서 가장 느린 요청</small>
      <strong>
        {sample.round}회차 · #{format(sample.sequence)}
      </strong>
      <div className="at-stack" aria-hidden>
        <i style={{ flex: sample.submit_us }} />
        <i style={{ flex: middle }} />
        <i style={{ flex: sample.status_us }} />
      </div>
      <dl>
        <div>
          <dt>평가 접수</dt>
          <dd data-active={metric === "submit_us"}>{ms(sample.submit_us)}</dd>
        </div>
        <div>
          <dt>처리 및 전환</dt>
          <dd>{ms(middle)}</dd>
        </div>
        <div>
          <dt>상태 조회</dt>
          <dd data-active={metric === "status_us"}>{ms(sample.status_us)}</dd>
        </div>
        <div>
          <dt>완료 확인까지</dt>
          <dd data-active={metric === "completion_us"}>
            {ms(sample.completion_us)}
          </dd>
        </div>
      </dl>
      <small>
        처리 및 전환은 전체 시간에서 두 HTTP 요청 시간을 뺀 값입니다. 워커
        실행과 클라이언트 처리 시간을 포함합니다.
      </small>
    </div>
  );
}

function Distribution({ report }: { report: Report }) {
  const [round, chooseRound] = useState(1);
  const [metric, chooseMetric] = useState<Metric>("submit_us");
  const [lower, chooseBucket] = useState<number>();
  const { info, series } = report;
  const bins = series.find(
    (s) => s.round_id === round && s.metric === metric,
  )!.buckets;
  const current =
    bins.find((b) => b.lower_us === lower && b.count) ??
    bins.reduce((prev, b) => (b.count > prev.count ? b : prev));
  return (
    <>
      <div className="at-controls">
        <div role="group" aria-label="측정 항목">
          {metrics.map((m) => (
            <button
              key={m}
              aria-pressed={m === metric}
              onClick={() => {
                chooseMetric(m);
                chooseBucket(undefined);
              }}
            >
              {labels[m]}
            </button>
          ))}
        </div>
        <select
          aria-label="API 측정 회차"
          value={round}
          onChange={(e) => {
            chooseRound(Number(e.target.value));
            chooseBucket(undefined);
          }}
        >
          {Array.from({ length: info.rounds }, (_, i) => (
            <option key={i} value={i + 1}>
              {i + 1}회차
            </option>
          ))}
        </select>
      </div>
      <p>
        합성 주문 R10을 한 번에 한 건씩 처리했습니다. 매 회차{" "}
        {info.warmup_seconds}초 예열 후 {format(info.count)}건을 측정했습니다.
        외부 모델 호출은 없습니다.
      </p>
      <div className="at-layout">
        <div>
          <div className="at-heading">
            <b>{labels[metric]} 분포</b>
            <small>단위 ms · {format(info.count)}건</small>
          </div>
          <div
            role="group"
            aria-label="시간 구간별 요청 수"
            className="at-bars"
          >
            {bins.map((b) => (
              <button
                key={b.lower_us}
                disabled={!b.count}
                aria-pressed={b === current}
                onClick={() => chooseBucket(b.lower_us)}
              >
                <span>{range(b)}</span>
                <span aria-hidden>
                  <i style={{ width: (100 * b.count) / info.count + "%" }} />
                </span>
                <b>{format(b.count)}건</b>
              </button>
            ))}
          </div>
          <small>
            구간 시작값은 포함하고 끝값은 제외합니다. 막대를 눌러 실제 요청
            시간을 확인하세요.
          </small>
        </div>
        {current.slowest && <Trace sample={current.slowest} metric={metric} />}
      </div>
      <footer>
        <small>
          로컬 HTTP · {info.os} {info.machine} · SQLite {info.sqlite} ·{" "}
          {info.digest.slice(0, 12)}
        </small>
        <a href={url + ".csv"} download="rule-replay-api-timing.csv">
          <Download size={16} /> 전체 회차 CSV
        </a>
      </footer>
    </>
  );
}

function LoadTiming() {
  const [data, setData] = useState<Report>();
  const [failed, setFailed] = useState(false);
  const [retry, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    request<Report>(url)
      .then((report) => {
        if (active) setData(report);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [retry]);
  if (data) return <Distribution report={data} />;
  if (failed)
    return (
      <div role="alert">
        측정 기록을 불러올 수 없습니다.{" "}
        <button
          onClick={() => {
            setFailed(false);
            refresh((n) => n + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  return <p role="status">측정 기록을 불러오고 있습니다…</p>;
}

export function ApiTiming() {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="at-panel"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        <Activity size={19} />
        평가 API 응답 시간
        <ChevronDown size={18} />
      </summary>
      {open && (
        <div role="region" aria-label="평가 응답 시간 분석">
          <LoadTiming />
        </div>
      )}
    </details>
  );
}
