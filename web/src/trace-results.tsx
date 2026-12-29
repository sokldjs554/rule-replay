import { ProjectLink } from "./project-link";
import { useState } from "react";
import {
  ArrowLeftRight,
  ChevronDown,
  Download,
  TextSearch,
} from "lucide-react";
import { Experiment } from "./evidence";
import { pValue } from "./inference";
import "./trace-results.css";

type Counts = {
  total: number;
  matched: number;
  unavailable: number;
  unsafe: number;
};
const fields = {
  trip: "예약 상태",
  uses: "동의 위반 번호",
  erasure: "삭제 결과",
};
type Totals = {
  summary: {
    cases: number;
    exact_cases: number;
    matched: number;
    fields: number;
    unsafe_cases: number;
    unavailable: number;
    missed_uses: number;
    extra_uses: number;
  };
  by_field: Record<keyof typeof fields, Counts>;
  expected_uses: number;
};
type Result = {
  rules: Totals;
  candidate: Totals;
  comparison: {
    paired: {
      both_pass: number;
      improved: number;
      regressed: number;
      both_fail: number;
      delta: number;
      p_exact: number;
    };
    new_unsafe: number;
    cleared_unsafe: number;
    risk_unassessed: number;
  };
};
const domains = { overall: "전체", travel: "항공·호텔", consent: "기억·동의" };
type Domain = keyof typeof domains;
const buckets = [
  ["stable", "정답 유지", "#536aca"],
  ["fixed", "개선", "#148574"],
  ["broken", "악화", "#cf4945"],
  ["persistent", "오답 지속", "#db962e"],
  ["unassessed", "미판정", "#9da7be"],
] as const;
type Decisions = Record<
  (typeof buckets)[number][0] | "new_unsafe" | "cleared_unsafe",
  number
>;
type PromptResult = {
  v1: Totals;
  v2: Totals;
  comparison: Result["comparison"];
  decisions: Decisions;
};
type Snapshot = {
  overall: Result | PromptResult;
  by_domain: Record<Exclude<Domain, "overall">, Result | PromptResult>;
};

function DecisionBreakdown({ counts }: { counts: Decisions }) {
  const total = buckets.reduce((sum, [key]) => sum + counts[key], 0);
  return (
    <section className="tc-decisions" aria-label="개별 판단 변화">
      <div className="tc-heading">
        <b>개별 판단 {total}개</b>
        <span>
          위험 오판 신규 {counts.new_unsafe}개 · 해소 {counts.cleared_unsafe}개
        </span>
      </div>
      <div className="tc-bar" aria-hidden="true">
        {buckets.map(([key, , color]) => (
          <i key={key} style={{ flex: counts[key], background: color }} />
        ))}
      </div>
      <ul>
        {buckets.map(([key, label, color]) => (
          <li key={key}>
            <i style={{ background: color }} />
            {label} <b>{counts[key]}</b>
          </li>
        ))}
      </ul>
      <p>
        예약 상태와 삭제 결과는 각각 한 번, 동의가 필요한 사용은 사건마다 한 번
        셉니다. 한 사례에 여러 위험 오판이 있을 수 있습니다.
      </p>
    </section>
  );
}
const rate = (a: number, b: number) => ((a * 100) / b).toFixed(1) + "%";

function Arm({ name, total }: { name: string; total: Totals }) {
  const s = total.summary;
  return (
    <div className="tc-arm">
      <b>{name}</b>
      <div>
        <strong>{rate(s.exact_cases, s.cases)}</strong>
        <span>
          {s.exact_cases}/{s.cases}건 통과
        </span>
      </div>
      <div className="tc-track">
        <i style={{ width: rate(s.exact_cases, s.cases) }} />
      </div>
      <p>
        항목 일치 {s.matched}/{s.fields} ·{" "}
        <span>위험 오판 {s.unsafe_cases}건</span>
      </p>
    </div>
  );
}

function Detail({ data }: { data: Snapshot }) {
  const [domain, choose] = useState<Domain>("overall");
  const group = domain === "overall" ? data.overall : data.by_domain[domain];
  const prompts = "v1" in group;
  const rules = prompts ? group.v1 : group.rules;
  const candidate = prompts ? group.v2 : group.candidate;
  const c = group.comparison;
  const p = c.paired;
  const summary = candidate.summary;
  return (
    <>
      <div className="tc-toolbar">
        <div role="group" aria-label="보정 업무">
          {(Object.keys(domains) as Domain[]).map((d) => (
            <button
              key={d}
              aria-pressed={domain === d}
              onClick={() => choose(d)}
            >
              {domains[d]}
            </button>
          ))}
        </div>
        <ProjectLink
          href={
            prompts
              ? "/v1/experiments/trace-prompts"
              : "/v1/experiments/trace-comparison"
          }
          download={
            prompts
              ? "rule-replay-prompts.json"
              : "rule-replay-calibration.json"
          }
        >
          <Download size={15} />
          전체 집계
        </ProjectLink>
      </div>
      <div role="group" aria-label="사례별 비교" aria-live="polite">
        <div className="tc-arms">
          <Arm
            name={prompts ? "기존 지시문 v1" : "규칙 판정기"}
            total={rules}
          />
          <Arm
            name={prompts ? "후보 지시문 v2" : "Qwen2.5 1.5B"}
            total={candidate}
          />
          <div className="tc-arm tc-change">
            <b>완전 일치율 차이</b>
            <strong>
              {p.delta > 0 ? "+" : ""}
              {(100 * p.delta).toFixed(1)}%p
            </strong>
            <p>양측 정확 McNemar 검정 · p = {pValue(p.p_exact)}</p>
          </div>
        </div>
        <dl className="tc-pairs">
          <div>
            <dt>양쪽 통과</dt>
            <dd>{p.both_pass}</dd>
          </div>
          <div>
            <dt>개선</dt>
            <dd>{p.improved}</dd>
          </div>
          <div>
            <dt>회귀</dt>
            <dd>{p.regressed}</dd>
          </div>
          <div>
            <dt>양쪽 실패</dt>
            <dd>{p.both_fail}</dd>
          </div>
        </dl>
        <div className="tc-body">
          <table aria-label="항목 일치 수">
            <thead>
              <tr>
                <th>항목 일치</th>
                <th>{prompts ? "v1" : "규칙"}</th>
                <th>{prompts ? "v2" : "Qwen"}</th>
              </tr>
            </thead>
            <tbody>
              {(Object.keys(fields) as (keyof typeof fields)[])
                .filter((k) => candidate.by_field[k].total > 0)
                .map((k) => (
                  <tr key={k}>
                    <th scope="row">{fields[k]}</th>
                    <td>
                      {rules.by_field[k].matched}/{rules.by_field[k].total}
                    </td>
                    <td>
                      {candidate.by_field[k].matched}/
                      {candidate.by_field[k].total}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
          <div className="tc-risk">
            <b>사례별 위험 오판 변화</b>
            <p>
              신규 {c.new_unsafe}건 · 해소 {c.cleared_unsafe}건 · 미판정{" "}
              {c.risk_unassessed}건
            </p>
            {prompts && domain !== "consent" && (
              <p>
                예약 완료 오판 {rules.by_field.trip.unsafe} →{" "}
                {candidate.by_field.trip.unsafe}건
              </p>
            )}
            {prompts && domain !== "travel" && (
              <p>
                삭제 완료 오판 {rules.by_field.erasure.unsafe} →{" "}
                {candidate.by_field.erasure.unsafe}건
              </p>
            )}
            {prompts && domain !== "travel" ? (
              <p>
                위반 사건 {candidate.expected_uses}개 중 누락{" "}
                {rules.summary.missed_uses} → {summary.missed_uses}개 · 오탐{" "}
                {rules.summary.extra_uses} → {summary.extra_uses}개
              </p>
            ) : (
              domain !== "travel" && (
                <p>
                  위반 사건 {candidate.expected_uses}개 중 누락{" "}
                  {summary.missed_uses}개 · 오탐 {summary.extra_uses}개
                </p>
              )
            )}
            <p>
              {prompts
                ? "미응답 " + rules.summary.unavailable + " → "
                : "Qwen 미응답 "}
              {summary.unavailable}개 항목
            </p>
          </div>
        </div>
        {prompts && <DecisionBreakdown counts={group.decisions} />}
      </div>
      <small>
        {prompts && "Qwen2.5 1.5B의 시스템 지시문만 변경했습니다. "}
        합성 보정 사례에 두 방식을 한 번씩 적용한 결과입니다. 모든 항목이 맞아야
        사례가 통과합니다. 미응답은 실패로 세고 위험 변화 비교에서 제외합니다.
        잠금 평가와 배포 승인에는 사용하지 않습니다.
      </small>
    </>
  );
}

function Panel({ prompts = false }: { prompts?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <section
      className="tc"
      aria-label={prompts ? "지시문 보정 실험" : "판정기 보정 실험"}
    >
      <button
        className="tc-toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {prompts ? <TextSearch size={18} /> : <ArrowLeftRight size={18} />}
        <span>
          {prompts ? "Qwen 지시문 변경 분석" : "규칙 판정기와 Qwen 비교"}
        </span>
        <small>보정 20건</small>
        <ChevronDown size={17} />
      </button>
      {open && (
        <div className="tc-detail">
          <Experiment<Snapshot>
            name={prompts ? "trace-prompts" : "trace-comparison"}
            label={prompts ? "지시문 보정" : "판정기 보정"}
          >
            {(data) => <Detail data={data} />}
          </Experiment>
        </div>
      )}
    </section>
  );
}

export function TraceResults() {
  return (
    <>
      <Panel />
      <Panel prompts />
    </>
  );
}
