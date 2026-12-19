import { useEffect, useState } from "react";
import {
  Activity,
  ChevronDown,
  Download,
  ArrowRight,
  ShieldCheck,
} from "lucide-react";
import { request } from "./api";
import "./recovery-panel.css";

const url = "/v1/experiments/recovery";
const faults = {
  crash: [
    "워커 종료",
    "접수 원장에 기록한 뒤 평가 결과를 커밋하기 전에 작업 프로세스를 종료했습니다.",
  ],
  disconnect: [
    "DB 연결 단절",
    "결과 저장 중 SQLite 연결을 끊고 다음 쿼리에서 트랜잭션 오류를 확인했습니다.",
  ],
  timeout: [
    "응답 시간 초과",
    "접수는 완료됐지만 응답이 오지 않아 소켓 대기 시간이 만료됐습니다.",
  ],
  duplicate: [
    "중복 콜백",
    "완료한 요청의 수신 ID를 다시 전달해 추가 접수가 차단되는지 확인했습니다.",
  ],
};
type Fault = keyof typeof faults;
const states = { running: "처리 중", retry: "재시도 대기", completed: "완료" };
type Trial = {
  fault: Fault;
  number: number;
  job: string;
  operation: string;
  detected_us: number;
  ready_us: number;
  checked_us: number;
  initial_state: keyof typeof states;
  state: keyof typeof states;
  attempts: number;
  initial_results: number;
  results: number;
  initial_tickets: number;
  tickets: number;
  stale_accepted: boolean;
};
type Report = {
  capture: {
    lease_s: number;
    timeout_ms: number;
    poll_ms: number;
    sqlite: string;
    digest: string;
    rows: Trial[];
  };
};
const ms = (v: number) =>
  (v / 1000).toLocaleString("ko-KR", {
    minimumFractionDigits: 3,
    maximumFractionDigits: 3,
  }) + " ms";

function Evidence({ trial: r }: { trial: Trial }) {
  const stages = [
    ["장애 주입", 0],
    ["탐지", r.detected_us],
    [r.fault === "duplicate" ? "기존 상태 확인" : "작업 재획득", r.ready_us],
    ["원장 대조 완료", r.checked_us],
  ] as const;
  const evidence = [
    ["대기열 상태", states[r.initial_state], states[r.state]],
    ["반품 접수", r.initial_tickets + "건", r.tickets + "건"],
    ["평가 결과", r.initial_results + "건", r.results + "건"],
  ];
  return (
    <div className="rc-evidence" aria-live="polite">
      <div className="rc-title">
        <b>
          {faults[r.fault][0]} · {r.number}회차
        </b>
        <small>장애 발생 이후 누적 시간</small>
      </div>
      <ol>
        {stages.map(([label, t]) => (
          <li key={label}>
            <span>{label}</span>
            <strong>{ms(t)}</strong>
          </li>
        ))}
      </ol>
      <div className="rc-ledger">
        <div>
          <b>
            <ShieldCheck size={17} />
            탐지 직후와 최종 원장
          </b>
          {evidence.map(([label, a, b]) => (
            <div className="rc-line" key={label}>
              <span>{label}</span>
              <span>{a}</span>
              <ArrowRight aria-label="에서" size={14} />
              <strong>{b}</strong>
            </div>
          ))}
        </div>
        <div>
          <b>작업 소유권 확인</b>
          <p>
            작업 획득 {r.attempts}회 · 이전 완료 신호{" "}
            {r.stale_accepted ? "수락" : "차단"}
          </p>
          <small>
            작업 ID · {r.job.slice(0, 12)}
            <br />
            접수 키 · {r.operation.slice(0, 12)}
          </small>
        </div>
      </div>
    </div>
  );
}

function Viewer({ capture: data }: Report) {
  const [fault, select] = useState<Fault>("crash");
  const [number, choose] = useState(1);
  const rows = data.rows.filter((r) => r.fault === fault);
  const peak = Math.max(1, ...rows.map((r) => r.checked_us));
  return (
    <>
      <p>
        합성 반품 요청 R10에 네 가지 장애를 각각 30회 주입했습니다. 저장된 실험
        기록을 조회하며 실제 작업에는 영향을 주지 않습니다.
      </p>
      <div role="group" aria-label="장애 종류" className="rc-faults">
        {(Object.keys(faults) as Fault[]).map((key) => (
          <button
            key={key}
            aria-pressed={key === fault}
            onClick={() => select(key)}
          >
            {faults[key][0]}
          </button>
        ))}
      </div>
      <p>{faults[fault][1]}</p>
      <div className="rc-title">
        <b>회차별 원장 확인 시간</b>
        <small>선택한 유형의 최댓값 {ms(peak)}</small>
      </div>
      <div className="rc-chart" role="group" aria-label="실험 회차">
        {rows.map((r) => (
          <button
            key={r.number}
            title={ms(r.checked_us)}
            aria-label={r.number + "회차 · " + ms(r.checked_us)}
            aria-pressed={r.number === number}
            onClick={() => choose(r.number)}
          >
            <span>
              <i style={{ height: (100 * r.checked_us) / peak + "%" }} />
            </span>
            {r.number}
          </button>
        ))}
      </div>
      <small>
        막대를 선택하면 해당 회차의 기록을 확인할 수 있습니다. 장애 종류를
        바꾸면 세로축의 기준도 바뀝니다.
      </small>
      <Evidence trial={rows[number - 1]} />
      <footer>
        <small>
          SQLite {data.sqlite} · 임대 {data.lease_s}초 · 소켓 제한{" "}
          {data.timeout_ms}ms · 재확인 {data.poll_ms}ms
          <br />
          로컬 모의 실험 · {data.digest.slice(0, 12)}
        </small>
        <a href={url + ".json"} download="rule-replay-recovery.json">
          <Download size={16} />
          전체 기록 JSON
        </a>
      </footer>
    </>
  );
}

function FetchRecovery() {
  const [report, setReport] = useState<Report>();
  const [failed, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    request<Report>(url)
      .then((data) => {
        if (active) setReport(data);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [attempt]);
  if (report) return <Viewer capture={report.capture} />;
  if (failed)
    return (
      <div role="alert">
        복구 기록을 불러올 수 없습니다.{" "}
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
  return <p role="status">복구 기록을 확인하고 있습니다…</p>;
}

export function RecoveryPanel() {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="rc-panel"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>
        <Activity size={19} />
        장애 복구 분석
        <ChevronDown size={18} />
      </summary>
      {open && (
        <div role="region" aria-label="장애 복구 분석">
          <FetchRecovery />
        </div>
      )}
    </details>
  );
}
