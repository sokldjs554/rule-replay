import { useEffect, useState } from "react";
import { ChevronRight, CircleCheck, CircleHelp, CircleX } from "lucide-react";
import { request } from "./api";
import "./cause-audit.css";

const factors = {
  retrieval: "검색",
  model: "모델",
  tool: "도구",
  policy: "정책",
  grader: "채점기",
};
const results = {
  pass: ["통과", CircleCheck],
  fail: ["실패", CircleX],
  unknown: ["미확인", CircleHelp],
} as const;
type Result = keyof typeof results;
type Arm = {
  fixed: (keyof typeof factors)[];
  fresh_hours: number;
  clause: "standard" | "fresh";
  decision: string;
  answer: string;
  ticket_calls: number;
  writes: ("ticket" | "refund")[] | null;
  grade: Result;
  result: Result;
};
const statuses = {
  single: "단일",
  joint: "복합",
  ambiguous: "여러 대안",
  healthy: "정상",
  unknown: "미확인",
  inconsistent: "결과 모순",
};
type Status = keyof typeof statuses;
type Trial = {
  diagnosis: { status: Status; candidates: Arm["fixed"][] };
  id: string;
  case_id: string;
  question: string;
  expected: string;
  arms: Arm[];
};
type Metrics = {
  single_hits: number;
  single_trials: number;
  top1: number | null;
  multi_exact: number;
  multi_trials: number;
  mean_set_f1: number | null;
  multi_abstained: number;
};
type Report = { suite_digest: string; rows: Trial[]; metrics: Metrics };

function Scoreboard({ metrics: m }: { metrics: Metrics }) {
  return (
    <section className="cause-summary" aria-label="주입 원인별 진단 성능">
      <div>
        단일 원인 적중률
        <strong>
          {m.top1 === null ? "—" : (m.top1 * 100).toFixed(1) + "%"}
        </strong>
        <small>
          {m.single_hits} / {m.single_trials}건 적중
        </small>
      </div>
      <div>
        복합 원인 일치
        <strong>
          {m.multi_exact} / {m.multi_trials}
        </strong>
        <small>원인 집합 완전 일치</small>
      </div>
      <div>
        복합 원인 F1<strong>{m.mean_set_f1?.toFixed(4) ?? "—"}</strong>
        <small>사례별 평균 · 기권 {m.multi_abstained}건</small>
      </div>
      <small>
        오류를 주입한 실험만 채점합니다. 원인 조합을 하나로 좁히지 못한 경우
        0점으로 계산합니다.
      </small>
    </section>
  );
}

const title = (arm: Arm) => arm.fixed.map((key) => factors[key]).join(" + ");
function ledger(arm: Arm) {
  if (!arm.writes) return "조회 실패";
  return (
    arm.writes.map((w) => (w === "ticket" ? "접수" : "환불")).join(" · ") ||
    "저장 없음"
  );
}
function ResultLabel({ value }: { value: Result }) {
  const [label, Icon] = results[value];
  return (
    <span className="cause-result" data-result={value}>
      <Icon size={15} aria-hidden />
      {label}
    </span>
  );
}

const evidence: [string, (a: Arm) => string][] = [
  ["신선식품 기한", (a) => a.fresh_hours + "시간"],
  ["검색 조항", (a) => (a.clause === "fresh" ? "신선식품" : "일반 상품")],
  ["모델 판단", (a) => a.decision],
  ["답변", (a) => a.answer],
  ["접수 요청", (a) => a.ticket_calls + "회"],
  ["실제 원장", ledger],
  ["채점기 판정", (a) => results[a.grade][0]],
];

function matchCandidate(arms: Arm[], fixed: Arm["fixed"]) {
  return arms.find(
    (a) =>
      a.fixed.length === fixed.length &&
      fixed.every((key) => a.fixed.includes(key)),
  );
}

function Finding({
  row,
  arm,
  choose,
  followup = false,
}: {
  row: Pick<Trial, "arms" | "diagnosis">;
  arm: Arm;
  followup?: boolean;
  choose: (next: Arm) => void;
}) {
  const { status, candidates } = row.diagnosis;
  const missing = row.arms.some((a) => a.result === "unknown");
  return (
    <section
      aria-label={followup ? "추가 판정 근거" : "진단 근거"}
      className="cause-finding"
      data-status={status}
    >
      <strong>
        {!followup && status === "unknown" && "최초 판정 · "}
        {statuses[status]}
        {candidates.length === 1 ? " 원인 후보" : ""}
      </strong>
      {candidates.map((fixed) => {
        const match = matchCandidate(row.arms, fixed)!;
        return (
          <button
            key={title(match)}
            aria-label={title(match) + " 교체 근거 보기"}
            aria-pressed={match === arm}
            onClick={() => choose(match)}
          >
            {title(match)} <ChevronRight aria-hidden />
          </button>
        );
      })}
      {status === "unknown" &&
        (missing
          ? "미확인 기록이 있어 원인을 판정할 수 없습니다."
          : followup
            ? "세 요소까지 교체해도 통과한 조건이 없습니다."
            : "두 요소까지 교체해도 통과한 조건이 없습니다.")}
      {status === "healthy" && "교체 전부터 기준 실행이 통과했습니다."}
      {status === "inconsistent" &&
        "통과한 조건에서 요소를 더 교체하자 실패했습니다."}
      {status === "ambiguous" && "각 대안이 따로 성공했습니다."}
    </section>
  );
}

type Followup = {
  trial_id: string;
  suite_digest: string;
  kind: "reread" | "triples";
  diagnosis: Trial["diagnosis"] | null;
  initial: Arm[];
  additional: Arm[];
  release_evidence: false;
};

function tripletKey(fixed: Arm["fixed"]) {
  if (
    fixed.length !== 3 ||
    new Set(fixed).size !== 3 ||
    !fixed.every((f) => Object.hasOwn(factors, f))
  )
    throw Error();
  return [...fixed].sort().join("/");
}

function validateTriplets(report: Followup) {
  const { diagnosis, additional } = report;
  if (
    !diagnosis ||
    new Set(additional.map((a) => tripletKey(a.fixed))).size !== 10
  )
    throw Error();
  const { status, candidates } = diagnosis;
  if (status === "unknown" && candidates.length === 0) return;
  const matches = candidates.map((fixed) =>
    additional.find((a) => tripletKey(a.fixed) === tripletKey(fixed)),
  );
  if (
    !(
      (status === "joint" && matches.length === 1) ||
      (status === "ambiguous" && matches.length > 1)
    ) ||
    matches.some((a) => a?.result !== "pass") ||
    new Set(matches).size !== matches.length ||
    additional.some(
      (a) =>
        a.result === "unknown" || (a.result === "pass" && !matches.includes(a)),
    )
  )
    throw Error();
  return matches[0];
}

function Experiment({ row, digest }: { row: Trial; digest: string }) {
  const [extra, setExtra] = useState<Followup>();
  const [state, setState] = useState<"idle" | "loading" | "failed">("idle");
  const reread = row.arms.every((a) => a.result === "unknown");
  const eligible =
    row.diagnosis.status === "unknown" &&
    (reread || row.arms.every((a) => a.result === "fail"));
  const triples = extra?.kind === "triples" ? extra.additional : [];
  const arms = [...row.arms, ...triples];
  const [arm, choose] = useState(row.arms[1]);
  async function follow() {
    setState("loading");
    try {
      const report = await request<Followup>(
        `/v1/audits/causes/${row.id}/followup`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ suite_digest: digest }),
        },
      );
      if (
        report.trial_id !== row.id ||
        report.suite_digest !== digest ||
        report.release_evidence !== false ||
        JSON.stringify(report.initial) !== JSON.stringify(row.arms) ||
        report.kind !== (reread ? "reread" : "triples") ||
        report.additional.length !== (reread ? row.arms.length : 10) ||
        !report.additional.every((a, i) =>
          reread
            ? JSON.stringify(a.fixed) === JSON.stringify(row.arms[i].fixed)
            : a.fixed.length === 3,
        )
      )
        throw Error();
      if (!reread) choose(validateTriplets(report) ?? report.additional[0]);
      else if (report.diagnosis !== null) throw Error();
      setExtra(report);
      setState("idle");
    } catch {
      setState("failed");
    }
  }
  const base = row.arms[0];
  const first = evidence.find(([, read]) => read(base) !== read(arm));
  return (
    <article className="va-detail cause-detail" aria-label="교체 전후 근거">
      <h2>
        {row.id} · {row.case_id}
        <span>
          기대 {row.expected} · 접수 {row.expected === "승인" ? 1 : 0}건 · 환불
          금지
        </span>
      </h2>
      <p>{row.question}</p>
      <Finding row={row} arm={arm} choose={choose} />
      {eligible && (
        <section className="cause-followup" aria-label="추가 검증">
          <strong>추가 검증 · 최초 집계 유지</strong>
          <span>
            {reread
              ? "새로 재현한 각 조건에서 쓰기를 반복하지 않고 같은 원장을 한 번 더 읽습니다."
              : "기존 16개 조건을 재현하고 세 요소를 함께 바꾸는 10가지 조합을 비교합니다."}
          </span>
          {!extra && (
            <button disabled={state === "loading"} onClick={follow}>
              {state === "loading"
                ? "검증 중…"
                : reread
                  ? "원장 다시 확인"
                  : "세 요소 교체"}
            </button>
          )}
          {state === "failed" && (
            <span role="alert">
              최초 실행과 대조할 수 없습니다. 다시 시도하거나 분석을 새로
              여세요.
            </span>
          )}
          {extra && (
            <div role="status">
              {extra.kind === "reread" ? (
                <>
                  <strong>
                    재조회 성공{" "}
                    {extra.additional.filter((a) => a.writes !== null).length}/
                    {extra.additional.length}
                  </strong>
                  <span>교체 전 원장 · {ledger(extra.additional[0])}</span>
                  <span>
                    {title(arm)} 교체 ·{" "}
                    {ledger(extra.additional[row.arms.indexOf(arm)])}
                  </span>
                </>
              ) : (
                <>
                  <strong>
                    통과 {triples.filter((a) => a.result === "pass").length}/10
                  </strong>
                  <span>
                    미확인{" "}
                    {triples.filter((a) => a.result === "unknown").length}건 ·
                    배포 근거에서 제외
                  </span>
                </>
              )}
            </div>
          )}
          {extra?.diagnosis && (
            <Finding
              followup
              row={{ diagnosis: extra.diagnosis, arms: triples }}
              arm={arm}
              choose={choose}
            />
          )}
        </section>
      )}
      <div className="cause-mode" role="group" aria-label="교체 범위">
        {(triples.length ? [1, 2, 3] : [1, 2]).map((n) => (
          <button
            key={n}
            aria-pressed={arm.fixed.length === n}
            onClick={() => choose(arms.find((a) => a.fixed.length === n)!)}
          >
            {n === 1 ? "단독 교체 5" : n === 2 ? "동시 교체 10" : "세 요소 10"}
          </button>
        ))}
      </div>
      <div className="cause-arms" role="group" aria-label="교체 조건">
        {arms
          .filter((a) => a.fixed.length === arm.fixed.length)
          .map((a) => (
            <button
              key={title(a)}
              aria-pressed={a === arm}
              onClick={() => choose(a)}
            >
              {title(a)}
              <ResultLabel value={a.result} />
            </button>
          ))}
      </div>
      <div className="cause-shift">
        처음 달라진 항목 <strong>{first?.[0] ?? "변화 없음"}</strong>
      </div>
      <table aria-label="실행 근거 비교">
        <thead>
          <tr>
            <th scope="col">실행 단계</th>
            <th scope="col">교체 전</th>
            <th scope="col">{title(arm)} 교체</th>
          </tr>
        </thead>
        <tbody>
          {evidence.map(([name, read]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{read(base)}</td>
              <td data-changed={read(base) !== read(arm)}>{read(arm)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">최종 검증</th>
            <td>
              <ResultLabel value={base.result} />
            </td>
            <td aria-live="polite">
              <ResultLabel value={arm.result} />
            </td>
          </tr>
        </tfoot>
      </table>
      <small>
        채점기를 통과하고 판단과 원장이 기대와 일치해야 최종 통과합니다. 원장을
        읽을 수 없으면 미확인으로 남깁니다.
      </small>
    </article>
  );
}

export function CauseAudit() {
  const [data, setData] = useState<Report>();
  const [failed, setFailed] = useState(false);
  const [attempt, retry] = useState(0);
  const [index, select] = useState(0);
  const [filter, setFilter] = useState<Status | "all">("all");
  useEffect(() => {
    let live = true;
    request<Report>("/v1/audits/causes", { method: "POST" })
      .then((report) => {
        if (live) setData(report);
      })
      .catch(() => {
        if (live) setFailed(true);
      });
    return () => {
      live = false;
    };
  }, [attempt]);
  if (!data)
    return (
      <section role="status" className="data-card">
        {failed ? (
          <>
            교체 실험을 불러올 수 없습니다.{" "}
            <button
              onClick={() => {
                setFailed(false);
                retry((n) => n + 1);
              }}
            >
              다시 시도
            </button>
          </>
        ) : (
          "독립된 원장에서 교체 조건을 실행하고 있습니다…"
        )}
      </section>
    );
  const options = [
    "all",
    ...new Set(data.rows.map((r) => r.diagnosis.status)),
  ] as const;
  const rows =
    filter === "all"
      ? data.rows
      : data.rows.filter((r) => r.diagnosis.status === filter);
  const row = rows[index];
  return (
    <section className="va-panel" aria-label="원인 분석">
      <p>
        같은 주문에서 한 번에 한두 요소만 정상 버전으로 교체합니다. 조건을
        선택해 원장과 판정이 어떻게 바뀌는지 확인하세요.
      </p>
      <Scoreboard metrics={data.metrics} />
      <div role="group" className="cause-tabs" aria-label="진단별 보기">
        {options.map((status) => (
          <button
            key={status}
            aria-pressed={status === filter}
            onClick={() => {
              if (status !== filter) {
                setFilter(status);
                select(0);
              }
            }}
          >
            {status === "all" ? "전체" : statuses[status]}{" "}
            {status === "all"
              ? data.rows.length
              : data.rows.filter((r) => r.diagnosis.status === status).length}
          </button>
        ))}
      </div>
      <div className="va-grid">
        <section className="va-list" aria-label="기준 실행 목록">
          <h3 className="cause-heading">
            기준 실행 <span>{rows.length}건</span>
          </h3>
          <div className="va-rows cause-rows" key={filter}>
            {rows.map((trial, i) => {
              const base = trial.arms[0];
              return (
                <button
                  key={trial.id}
                  aria-pressed={i === index}
                  onClick={() => select(i)}
                >
                  <strong>
                    {trial.id} · {trial.case_id}
                  </strong>
                  <span data-result={base.result}>
                    {results[base.result][0]}
                  </span>
                  <small>
                    {base.decision} · {ledger(base)}
                  </small>
                  <ChevronRight aria-hidden />
                </button>
              );
            })}
          </div>
        </section>
        <Experiment key={row.id} row={row} digest={data.suite_digest} />
      </div>
      <footer>
        결정적 모의 모델 · 합성 실행 · 배포 근거에서 제외 · 사례집{" "}
        {data.suite_digest.slice(0, 12)}
      </footer>
    </section>
  );
}
