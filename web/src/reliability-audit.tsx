import { useEffect, useState } from "react";
import { Download, FlaskConical, RefreshCw } from "lucide-react";
import { request } from "./api";
import "./reliability-audit.css";

const url = "/v1/audits/reliability";
const modes = {
  control: ["대조군", "저장된 실행과 기준 정답을 그대로 채점합니다."],
  flip: ["정답 반전", "후보의 기대 판단만 승인과 거절 사이에서 바꿉니다."],
  missing: ["문서 누락", "채점기에 전달할 정책 조항을 제거합니다."],
  reverse: [
    "순서 변경",
    "후보를 앞에 놓고 두 채점기가 어떤 실행을 선택하는지 확인합니다.",
  ],
  timeout: [
    "시간 초과",
    "채점 중 시간 초과 예외를 발생시켜 결과 수신을 중단합니다.",
  ],
  duplicate: [
    "중복 이벤트",
    "같은 채점 결과를 두 번 전달합니다. 원장의 접수 건수는 그대로입니다.",
  ],
};
const signals = {
  none: "없음",
  reference: "정답 불일치",
  document: "문서 없음",
  order: "순서 변경",
  timeout: "시간 초과",
  duplicate: "중복 수신",
};
const verdicts = { pass: "통과", block: "차단", hold: "보류" };
type Mode = keyof typeof modes;
type Grade = {
  verdict: keyof typeof verdicts;
  signal: keyof typeof signals;
  subject: "candidate" | "baseline" | null;
  counted: number;
};
type Trial = {
  mode: Mode;
  target: string;
  document: string | null;
  order: string[];
  received: number;
  calls: Grade;
  evidence: Grade;
};
type Row = {
  id: string;
  case_id: string;
  replay_id: string;
  title: string;
  question: string;
  clause: string;
  answer: string;
  decision: string;
  tool_calls: number;
  effects: string[] | null;
  withdrawn: boolean;
  trials: Trial[];
};
type Report = { cases: Row[]; digest: string };

function Badge({ grade }: { grade: Grade }) {
  return (
    <span className="gr-badge" data-result={grade.verdict}>
      {verdicts[grade.verdict]}
    </span>
  );
}

function Compare({ trial, control }: { trial: Trial; control: Trial }) {
  return (
    <div className="gr-compare">
      {(["calls", "evidence"] as const).map((key) => {
        const g = trial[key];
        const chosen =
          g.subject === "baseline"
            ? "기존"
            : g.subject === "candidate"
              ? "후보"
              : "미선택";
        return (
          <section
            key={key}
            aria-label={key === "calls" ? "호출 수 기준" : "근거 검증"}
          >
            <h3>
              {key === "calls" ? "호출 수 기준" : "근거 검증"}
              <Badge grade={g} />
            </h3>
            <dl>
              <dt>대조군</dt>
              <dd>{verdicts[control[key].verdict]}</dd>
              <dt>채점 대상</dt>
              <dd>{chosen}</dd>
              <dt>감지 신호</dt>
              <dd>{signals[g.signal]}</dd>
              <dt>반영 횟수</dt>
              <dd>{g.counted}회</dd>
            </dl>
          </section>
        );
      })}
    </div>
  );
}
function Review({ data }: { data: Report }) {
  const [mode, setMode] = useState<Mode>("missing");
  const [id, select] = useState(data.cases[0].id);
  const row = data.cases.find((r) => r.id === id)!;
  const current = (r: Row) => r.trials.find((t) => t.mode === mode)!;
  const trial = current(row);
  const control = row.trials.find((t) => t.mode === "control")!;
  return (
    <section className="gr-panel" aria-label="평가기 신뢰성">
      <div className="gr-head">
        <h2>
          <FlaskConical size={20} />
          평가기 신뢰성
        </h2>
        <a href={url + ".json"} download="rule-replay-reliability.json">
          <Download size={16} />
          비교 기록 JSON
        </a>
      </div>
      <p>
        합성 실행 {data.cases.length}건을 고정하고 두 로컬 채점기에 같은 조건을
        적용합니다. 배포 승인에는 사용하지 않습니다.
      </p>
      <div className="gr-modes" role="group" aria-label="채점 조건">
        {(Object.keys(modes) as Mode[]).map((m) => (
          <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>
            {modes[m][0]}
          </button>
        ))}
      </div>
      <p className="gr-hint">{modes[mode][1]}</p>
      <div className="gr-grid">
        <div className="gr-list" role="group" aria-label="고정 실행">
          <div>
            <b>실행 · 사례</b>
            <b>호출 수</b>
            <b>근거</b>
          </div>
          {data.cases.map((c) => (
            <button
              key={c.id}
              aria-pressed={id === c.id}
              onClick={() => select(c.id)}
            >
              <span>
                {c.id} <small>{c.case_id}</small>
              </span>
              <Badge grade={current(c).calls} />
              <Badge grade={current(c).evidence} />
            </button>
          ))}
        </div>
        <article aria-live="polite">
          <div className="gr-head">
            <h3>
              {row.id} · {row.title}
            </h3>
            <small>실행 {row.replay_id.slice(0, 12)}</small>
          </div>
          <p>{row.question}</p>
          <div className="gr-reply">
            <b>후보 응답</b> {row.answer}
            <div>
              판단 {row.decision} · 호출 {row.tool_calls}회 ·{" "}
              {row.effects === null
                ? "원장 미확인"
                : "접수 " +
                  row.effects.filter((x) => x === "ticket").length +
                  "건"}
              {row.withdrawn ? " · 접수 전 철회" : ""}
            </div>
          </div>
          <Compare trial={trial} control={control} />
          <h3>채점 입력</h3>
          <dl className="gr-input">
            <dt>기대 판단</dt>
            <dd>
              기준 {control.target} → 입력 {trial.target}
            </dd>
            <dt>전달 문서</dt>
            <dd>{trial.document ?? "누락"}</dd>
            <dt>제시 순서</dt>
            <dd>
              {trial.order
                .map((t) => (t === control.order[1] ? "후보" : "기존"))
                .join(" → ")}
            </dd>
            <dt>결과 수신</dt>
            <dd>{trial.received}회</dd>
          </dl>
          <details>
            <summary>고정 원본과 대조</summary>
            <p>{row.clause}</p>
            <small>
              기존 {control.order[0]} · 후보 {control.order[1]}
            </small>
          </details>
        </article>
      </div>
      <small>
        기록 {data.digest.slice(0, 12)} · 사람 검토 미수집 · 시간 초과는 모의
        예외로 재현
      </small>
    </section>
  );
}

export function ReliabilityAudit() {
  const [data, save] = useState<Report>();
  const [error, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let live = true;
    request<Report>(url)
      .then((d) => {
        if (live) save(d);
      })
      .catch(() => {
        if (live) fail(true);
      });
    return () => {
      live = false;
    };
  }, [attempt]);
  if (data) return <Review data={data} />;
  if (error)
    return (
      <div role="alert">
        고정 기록을 확인할 수 없습니다.{" "}
        <button
          onClick={() => {
            fail(false);
            retry((n) => n + 1);
          }}
        >
          <RefreshCw size={15} />
          다시 시도
        </button>
      </div>
    );
  return <p role="status">평가기 응답 비교 중…</p>;
}
