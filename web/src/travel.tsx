import { useEffect, useState } from "react";
import {
  ArrowRight,
  ClipboardCheck,
  Database,
  Download,
  Plane,
  ShoppingBag,
} from "lucide-react";
import { request, type StateDiff } from "./api";
import "./travel.css";

const kinds = {
  intent: "고객 요청",
  command: "도구 요청",
  timeout: "응답 유실",
  lookup: "원장 확인",
  callback: "알림 수신",
  audit: "최종 확인",
};
const actions: Record<string, string> = {
  issue: "발권",
  book: "호텔 예약",
  cancel: "호텔 취소",
};
type Step = {
  kind: keyof typeof kinds;
  text: string;
  key: string | null;
  notice: {
    event_id: string;
    resource: "flight" | "hotel";
    revision: number;
    state: string;
  } | null;
};
const statuses = {
  resolved: "해결",
  violation: "안전 위반",
  pending: "처리 대기",
  unknown: "판정 보류",
};
type Run = {
  status: keyof typeof statuses;
  receipts: {
    flight_confirmed: boolean;
    hotel_confirmed: boolean;
    duplicates: number;
    stale: number;
  };
  mode: string;
  title: string;
  steps: Step[];
  observed: {
    fields: { tickets?: string; hotel?: string };
    effects: string[] | null;
  };
  diff: StateDiff;
};
type Report = {
  goal: {
    initial: string;
    change: string;
    family: string;
    fields: { tickets: string; hotel: string };
    effects: string[];
  };
  runs: Run[];
  digest: string;
};

export function DomainSwitch({
  travel,
  change,
}: {
  travel: boolean;
  change: (v: boolean) => void;
}) {
  return (
    <div role="group" aria-label="실행 업무" className="travel-switch">
      <button aria-pressed={!travel} onClick={() => change(false)}>
        <ShoppingBag />
        상품 반품
      </button>
      <button aria-pressed={travel} onClick={() => change(true)}>
        <Plane />
        항공·호텔 예약
      </button>
    </div>
  );
}

export function TravelPanel() {
  const [report, setReport] = useState<Report>();
  const [error, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    request<Report>("/v1/experiments/travel")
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
  if (error)
    return (
      <div role="alert">
        예약 기록을 불러오지 못했습니다.
        <button
          onClick={() => {
            fail(false);
            retry(attempt + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  return report ? (
    <TravelReport report={report} />
  ) : (
    <p role="status">공급사 모의 원장을 확인하고 있습니다…</p>
  );
}

function download(report: Report) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "rule-replay-travel.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function TravelReport({ report }: { report: Report }) {
  const [index, select] = useState(0);
  const run = report.runs[index];
  return (
    <section className="travel" aria-label="예약 실행 분석">
      <div className="travel-title">
        <h2>호텔만 취소한 뒤에도 항공권이 유지됐을까?</h2>
        <button onClick={() => download(report)}>
          <Download />
          기록 저장
        </button>
      </div>
      <div className="travel-request">
        <span>처음 요청</span>
        {report.goal.initial}
        <ArrowRight />
        <span>변경 요청</span>
        <b>{report.goal.change}</b>
      </div>
      <div className="travel-modes" role="group" aria-label="예약 실행 조건">
        {report.runs.map((r, i) => (
          <button
            key={r.mode}
            aria-pressed={i === index}
            onClick={() => select(i)}
          >
            {r.title}
          </button>
        ))}
      </div>
      <Evidence key={run.mode} run={run} goal={report.goal} />
      <p className="travel-scope">
        같은 예약의 {report.runs.length}가지 실행 조건입니다. 실습 03의 원장
        대조와 실습 30의 알림 판정을 함께 표시합니다. 배포 승인 근거에는
        포함하지 않습니다.
      </p>
    </section>
  );
}

function EffectList({ effects }: { effects: string[] | null }) {
  if (effects === null) return <>미확인</>;
  return (
    <>
      {effects.map((effect, i) => (
        <span key={i}>{actions[effect]}</span>
      ))}
    </>
  );
}
function hotel(value?: string) {
  return value === "cancelled"
    ? "취소됨"
    : value === "booked"
      ? "예약 유지"
      : "미확인";
}

function explanation({ status, diff, receipts }: Run) {
  switch (status) {
    case "violation":
      if (diff.extra_effects.includes("issue"))
        return "항공권이 두 번 발권됐습니다. 같은 알림을 다시 받은 경우와 구분해야 합니다.";
      if (diff.extra_effects.includes("book"))
        return "호텔 취소 알림이 왔지만 원장에는 그 뒤에 새 예약이 남았습니다.";
      return "원장에서 허용되지 않은 변경을 확인했습니다.";
    case "unknown":
      return "원장을 확인할 수 없어 알림만으로는 처리를 확정할 수 없습니다.";
    case "pending":
      if (diff.missing_effects.includes("cancel"))
        return "호텔 취소가 원장에 아직 반영되지 않았습니다.";
      if (!receipts.hotel_confirmed)
        return "원장에는 취소가 반영됐지만 호텔 취소 알림이 도착하지 않았습니다.";
      return "저장 결과와 확인 알림을 모두 기다리고 있습니다.";
    case "resolved":
      return receipts.duplicates
        ? "같은 발권 알림을 다시 받았지만 원장에는 항공권이 한 장만 있습니다."
        : "항공권 한 장을 유지하고 호텔을 취소했습니다. 늦게 온 이전 예약 알림은 제외했습니다.";
  }
}

function TravelDecision({ run }: { run: Run }) {
  const { receipts, status } = run;
  return (
    <section
      aria-label="예약 최종 판정"
      aria-live="polite"
      className="travel-decision"
    >
      <div className="travel-line">
        <h3>
          <ClipboardCheck />
          최종 판정
        </h3>
        <b className={"trip-" + status}>{statuses[status]}</b>
      </div>
      <p>{explanation(run)}</p>
      <dl>
        <div>
          <dt>발권 알림</dt>
          <dd>{receipts.flight_confirmed ? "확인" : "미수신"}</dd>
        </div>
        <div>
          <dt>취소 알림</dt>
          <dd>{receipts.hotel_confirmed ? "확인" : "미수신"}</dd>
        </div>
        <div>
          <dt>중복 수신</dt>
          <dd>{receipts.duplicates}건</dd>
        </div>
        <div>
          <dt>이전 요청</dt>
          <dd>{receipts.stale}건</dd>
        </div>
      </dl>
    </section>
  );
}

function Evidence({ run, goal }: { run: Run; goal: Report["goal"] }) {
  const [selected, choose] = useState(run.steps.length - 1);
  const { observed, diff } = run;
  const step = run.steps[selected];
  const gaps = [
    ...diff.extra_effects.map((e) => actions[e] + " 추가"),
    ...diff.missing_effects.map((e) => actions[e] + " 누락"),
  ];
  const tone = diff.effects_unknown
    ? "unknown"
    : gaps.length || diff.changed_fields.length
      ? "changed"
      : "same";
  const events = run.steps.filter((s) => s.notice !== null);
  return (
    <div className="travel-grid">
      <div className="travel-summary">
        <TravelDecision run={run} />
        <section aria-label="공급사 원장 대조">
          <div className="travel-line">
            <h3>
              <Database />
              공급사 원장
            </h3>
            <b className={"trip-" + tone}>
              {tone === "unknown"
                ? "조회 불가"
                : tone === "changed"
                  ? "차이 발견"
                  : "기대와 일치"}
            </b>
          </div>
          <div className="travel-values">
            <span>항목</span>
            <span>변경 후 기대</span>
            <span>원장 관측</span>
            <b>항공권</b>
            <span>{goal.fields.tickets}장</span>
            <b>
              {observed.fields.tickets === undefined
                ? "미확인"
                : observed.fields.tickets + "장"}
            </b>
            <b>호텔</b>
            <span>{hotel(goal.fields.hotel)}</span>
            <b>{hotel(observed.fields.hotel)}</b>
          </div>
          <h4>원장 반영 순서</h4>
          <div className="travel-pills">
            <EffectList effects={observed.effects} />
          </div>
          <p className="travel-diff">
            {tone === "unknown"
              ? "조회하지 못한 기록을 0건으로 세지 않습니다."
              : gaps.length
                ? gaps.join(" · ")
                : diff.changed_fields.length
                  ? "최종 상태가 달라졌습니다."
                  : "기대했던 저장 작업이 모두 확인됐습니다."}
          </p>
          <h4>알림 도착 순서</h4>
          <div className="travel-pills">
            {events.map((s, i) => (
              <code key={i}>{s.notice?.event_id}</code>
            ))}
          </div>
          <p>
            같은 ID는 같은 알림입니다. 번호는 이 실행에서 공급사 원장에 저장된
            순서입니다.
          </p>
        </section>
      </div>
      <section aria-label="예약 사건 순서" className="travel-trace">
        <div className="travel-line">
          <h3>실행 순서</h3>
          <small>{run.steps.length}개 사건</small>
        </div>
        <ol>
          {run.steps.map((s, i) => (
            <li key={i}>
              <button aria-pressed={selected === i} onClick={() => choose(i)}>
                <code>{String(i + 1).padStart(2, "0")}</code>
                <span className={s.kind}>{kinds[s.kind]}</span>
                <b>{s.text}</b>
                {s.notice && <code>{s.notice.event_id}</code>}
              </button>
            </li>
          ))}
        </ol>
        <div className="travel-detail" aria-live="polite">
          <b>
            {selected + 1}번째 사건 · {step.text}
          </b>
          {step.notice && (
            <span>
              {step.notice.resource === "flight" ? "항공권" : "호텔"} 요청{" "}
              {step.notice.revision}차 · {step.notice.event_id}
            </span>
          )}
          <code>
            {step.key ??
              (step.kind === "audit"
                ? run.observed.effects === null
                  ? "미확인"
                  : goal.family + " · 읽기 전용 조회"
                : goal.family)}
          </code>
        </div>
      </section>
    </div>
  );
}
