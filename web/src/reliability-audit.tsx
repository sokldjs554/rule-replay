import { ProjectLink } from "./project-link";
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
const methods = { calls: "호출 수 기준", evidence: "근거 검증" };
type Method = keyof typeof methods;
type Result = {
  id: string;
  mode: Mode;
  detected: boolean | null;
  unsupported: boolean;
};
type Summary = {
  method: Method;
  stats: {
    trials: number;
    mutations: number;
    detected: number;
    unsupported: number;
    detection_rate: number | null;
    abstention_rate: number;
    human_pairs: number;
    human_agreement: number | null;
    meets_target: boolean | null;
  };
  results: Result[];
};
type Report = { cases: Row[]; digest: string; summaries: Summary[] };
const problems = { missed: "미검출", unsupported: "근거 없는 통과" };
type Filter = { method: Method; problem: keyof typeof problems };
const percent = new Intl.NumberFormat("ko-KR", {
  style: "percent",
  maximumFractionDigits: 1,
});

function issues(data: Report, filter: Filter | null) {
  if (!filter) return null;
  return data.summaries
    .find((s) => s.method === filter.method)!
    .results.filter((r) =>
      filter.problem === "missed" ? r.detected === false : r.unsupported,
    );
}

function Metrics({
  summaries,
  filter,
  onFilter,
}: {
  summaries: Summary[];
  filter: Filter | null;
  onFilter: (f: Filter | null) => void;
}) {
  return (
    <div className="gr-metrics" role="group" aria-label="채점기별 전체 집계">
      {summaries.map(({ method, stats }) => {
        const counts = {
          missed: stats.mutations - stats.detected,
          unsupported: stats.unsupported,
        };
        return (
          <div
            className="gr-score"
            key={method}
            role="group"
            aria-label={methods[method]}
          >
            <div className="gr-head">
              <h3>{methods[method]}</h3>
              <span
                className="gr-badge"
                data-result={stats.meets_target === true ? "pass" : undefined}
              >
                {stats.meets_target === null
                  ? "부분 표본"
                  : stats.meets_target
                    ? "목표 달성"
                    : "목표 미달"}
              </span>
            </div>
            <div className="gr-rates">
              <div>
                <small>변이 검출률</small>
                <strong>
                  {stats.detection_rate === null
                    ? "—"
                    : percent.format(stats.detection_rate)}
                </strong>
                <small>
                  {stats.detected} / {stats.mutations}건
                </small>
              </div>
              <div>
                <small>보류율</small>
                <strong>{percent.format(stats.abstention_rate)}</strong>
                <small>
                  {Math.round(stats.abstention_rate * stats.trials)} /{" "}
                  {stats.trials}건
                </small>
              </div>
              <div>
                <small>사람 일치도</small>
                <strong>
                  {stats.human_agreement === null
                    ? "미측정"
                    : percent.format(stats.human_agreement)}
                </strong>
                <small>검토 {stats.human_pairs}건</small>
              </div>
            </div>
            <div className="gr-actions">
              {(Object.keys(problems) as (keyof typeof problems)[]).map(
                (problem) => {
                  const active =
                    filter?.method === method && filter.problem === problem;
                  return (
                    <button
                      key={problem}
                      disabled={!counts[problem]}
                      aria-pressed={active}
                      onClick={() =>
                        onFilter(active ? null : { method, problem })
                      }
                    >
                      {problems[problem]} {counts[problem]}건
                    </button>
                  );
                },
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Badge({ grade }: { grade: Grade }) {
  return (
    <span className="gr-badge" data-result={grade.verdict}>
      {verdicts[grade.verdict]}
    </span>
  );
}

function Compare({
  trial,
  control,
  summaries,
  id,
}: {
  trial: Trial;
  control: Trial;
  summaries: Summary[];
  id: string;
}) {
  return (
    <div className="gr-compare">
      {(["calls", "evidence"] as const).map((key) => {
        const g = trial[key];
        const result = summaries
          .find((s) => s.method === key)!
          .results.find((r) => r.id === id && r.mode === trial.mode)!;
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
              <dt>변이 검출</dt>
              <dd>
                {result.detected === null
                  ? "대조군 제외"
                  : result.detected
                    ? "검출"
                    : "미검출"}
              </dd>
              <dt>대조군</dt>
              <dd>{verdicts[control[key].verdict]}</dd>
              <dt>채점 대상</dt>
              <dd>{chosen}</dd>
              <dt>감지 신호</dt>
              <dd>{signals[g.signal]}</dd>
              <dt>반영 횟수</dt>
              <dd>{g.counted}회</dd>
            </dl>
            {result.unsupported && <b className="gr-flag">근거 없는 통과</b>}
          </section>
        );
      })}
    </div>
  );
}
function Review({ data }: { data: Report }) {
  const [mode, setMode] = useState<Mode>("missing");
  const [id, select] = useState(data.cases[0].id);
  const [filter, setFilter] = useState<Filter | null>(null);
  const matches = issues(data, filter);
  const visible = matches
    ? data.cases.filter((c) =>
        matches.some((r) => r.mode === mode && r.id === c.id),
      )
    : data.cases;
  const row = visible.find((c) => c.id === id) ?? visible[0];
  function changeFilter(next: Filter | null) {
    const group = issues(data, next);
    const keep =
      group?.find((r) => r.mode === mode && r.id === row.id) ??
      group?.find((r) => r.mode === mode) ??
      group?.[0];
    setMode(keep?.mode ?? mode);
    select(keep?.id ?? row.id);
    setFilter(next);
  }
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
        <ProjectLink
          href={url + ".json"}
          download="rule-replay-reliability.json"
        >
          <Download size={16} />
          비교 기록 JSON
        </ProjectLink>
      </div>
      <p>
        합성 실행 {data.cases.length}건을 고정하고 두 로컬 채점기에 같은 조건을
        적용합니다. 배포 승인에는 사용하지 않습니다.
      </p>
      <Metrics
        summaries={data.summaries}
        filter={filter}
        onFilter={changeFilter}
      />
      <div className="gr-guide">
        {filter ? (
          <>
            <b>
              {methods[filter.method]} · {problems[filter.problem]}{" "}
              {matches?.length}건
            </b>
            <button onClick={() => changeFilter(null)}>전체 보기</button>
          </>
        ) : (
          <span>
            모든 변이를 검출하고 근거 없는 통과가 0건이면 목표를 달성합니다.
            건수를 선택해 해당 실행을 확인하세요.
          </span>
        )}
      </div>
      <div className="gr-modes" role="group" aria-label="채점 조건">
        {(Object.keys(modes) as Mode[]).map((m) => (
          <button
            key={m}
            disabled={matches !== null && !matches.some((r) => r.mode === m)}
            aria-pressed={mode === m}
            onClick={() => setMode(m)}
          >
            {modes[m][0]}
            {matches && " " + matches.filter((r) => r.mode === m).length}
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
          {visible.map((c) => (
            <button
              key={c.id}
              aria-pressed={row.id === c.id}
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
          <Compare
            trial={trial}
            control={control}
            summaries={data.summaries}
            id={row.id}
          />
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
