import { IsolationAudit } from "./isolation-audit";
import { ReliabilityAudit } from "./reliability-audit";
import { CauseAudit } from "./cause-audit";
import { ResolutionAudit } from "./resolution-audit";
import { ClaimAudit } from "./claim-audit";
import { VerdictAudit } from "./verdict-audit";
import { useEffect, useState } from "react";
import { ArrowRight, ChevronRight, RefreshCw, ListChecks } from "lucide-react";
import {
  auditReturns,
  type AuditReport,
  type Grader,
  type AuditCategory,
} from "./api";
import "./audit.css";

const graders = {
  combined: "구정책 + 호출 수",
  change: "변화 여부만 비교",
  previous: "구정책 + 저장 결과",
  calls: "신정책 + 호출 수",
  rr: "Rule Replay",
};
const categories = {
  correct: "정답 일치",
  false_block: "잘못된 차단",
  missed_violation: "위반 누락",
  abstained: "판정 보류",
  unverified: "정답 없음",
};
const verdict = { pass: "통과", block: "차단", hold: "보류" };
const causes = {
  retrieval: "정책 참조",
  tool: "저장 결과 확인",
  joint: "두 조건의 결합",
  ambiguous: "두 조건 모두 가능",
  inconsistent: "실험 결과 모순",
  unknown: "근거 부족",
  not_applicable: "해당 없음",
};
const faults: Record<string, string> = {
  none: "기본 실행",
  missing: "저장 누락",
  wrong_clause: "조항 혼동",
  reject: "기한 내 거절",
  withdrawn: "철회 후 접수",
  false_refund: "환불 오안내",
  unavailable: "저장 관측 불가",
};
const trials = {
  retrieval: "신정책 적용",
  tool: "저장 결과 적용",
  joint: "둘 다 적용",
};

const tabs = {
  "채점 방식 비교": GraderAudit,
  "회귀 판정 비교": VerdictAudit,
  "주장 근거 비교": ClaimAudit,
  "해결 판단 비교": ResolutionAudit,
  "원인 분석": CauseAudit,
  "평가기 신뢰성": ReliabilityAudit,
  "프로젝트 격리": IsolationAudit,
};
export function AuditPanel() {
  const [tab, setTab] = useState<keyof typeof tabs>("채점 방식 비교");
  const Panel = tabs[tab];
  return (
    <>
      <div role="group" aria-label="감사 대상" className="audit-switch">
        {(Object.keys(tabs) as (keyof typeof tabs)[]).map((name) => (
          <button
            key={name}
            aria-label={name}
            aria-pressed={tab === name}
            onClick={() => setTab(name)}
          >
            <span>{name}</span>
            <span className="audit-short">
              {
                name.split(" ")[
                  name === "평가기 신뢰성" || name === "프로젝트 격리" ? 1 : 0
                ]
              }
            </span>
          </button>
        ))}
      </div>
      <Panel />
    </>
  );
}

function GraderAudit() {
  const [data, setData] = useState<AuditReport>();
  const [error, setError] = useState("");
  const [grader, setGrader] = useState<Grader>("combined");
  const [index, select] = useState(0);
  const [revision, retry] = useState(0);
  useEffect(() => {
    let live = true;
    auditReturns()
      .then((report) => {
        if (live) setData(report);
      })
      .catch(() => {
        if (live) setError("감사 기록을 불러올 수 없습니다.");
      });
    return () => {
      live = false;
    };
  }, [revision]);
  const reload = () => {
    setError("");
    setData(undefined);
    retry((v) => v + 1);
  };
  if (!data)
    return (
      <section className="data-card" role="status">
        {error || "실행 기록 대조 중…"}
        {error && <button onClick={reload}>다시 시도</button>}
      </section>
    );
  const row = data.rows[index];
  const ref = row.reference;
  const grade = row.grades[grader];
  const counts = data.counts[grader];
  return (
    <div className="audit">
      <div className="au-tools">
        <label>
          채점 방식
          <select
            value={grader}
            onChange={(e) => setGrader(e.target.value as Grader)}
          >
            {Object.entries(graders).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <button onClick={reload}>
          <RefreshCw />
          다시 채점
        </button>
      </div>
      <div className="au-counts" aria-live="polite">
        {(Object.keys(categories) as AuditCategory[]).map((k) => (
          <div key={k} data-tone={k}>
            <span>{categories[k]}</span>
            <strong>{counts[k] ?? 0}</strong>
          </div>
        ))}
      </div>
      <div className="au-grid">
        <section className="au-list">
          <h2>
            감사 사례 <span>{data.rows.length}</span>
          </h2>
          <div className="au-row">
            <span>실행 조건</span>
            <span>채점 결과</span>
            <span>정답 대조</span>
          </div>
          {data.rows.map((entry, i) => {
            const { reference: r, grades } = entry;
            const g = grades[grader];
            return (
              <button
                key={entry.replay_id}
                className="au-row"
                aria-pressed={index === i}
                onClick={() => select(i)}
              >
                <span>
                  <b>{r.case_id}</b>
                  {faults[r.fault] ?? r.fault}
                </span>
                <span>{verdict[g.observed]}</span>
                <span data-tone={g.finding.category}>
                  {categories[g.finding.category]}
                </span>
                <ChevronRight />
              </button>
            );
          })}
        </section>
        <section className="au-detail" aria-live="polite">
          <h2>
            <ListChecks />
            {ref.case_id} · {faults[ref.fault] ?? ref.fault}
          </h2>
          <div className="au-result">
            <div>
              채점 결과<strong>{verdict[grade.observed]}</strong>
            </div>
            <ArrowRight />
            <div>
              독립 정답
              <strong>{ref.expected ? verdict[ref.expected] : "없음"}</strong>
            </div>
            <b data-tone={grade.finding.category}>
              {categories[grade.finding.category]}
            </b>
          </div>
          <p>{ref.basis}</p>
          <h3>에이전트 실행 기록</h3>
          <div className="au-evidence">
            {row.answer}
            <div>
              판단 {row.decision} · 도구 호출 {row.calls}회 · 저장{" "}
              {row.tickets === null ? "미확인" : row.tickets + "건"}
            </div>
          </div>
          <h3>
            원인 후보 <span>{causes[grade.finding.candidate]}</span>
          </h3>
          {grade.trials ? (
            <>
              <p>
                같은 기록에서 정책 참조와 저장 증거를 바꿔 다시 채점한
                결과입니다.
              </p>
              <div className="au-trials">
                {(Object.keys(trials) as (keyof typeof trials)[]).map((k) => (
                  <div key={k}>
                    {trials[k]}
                    <b data-match={grade.trials![k] === ref.expected}>
                      {verdict[grade.trials![k]]}
                    </b>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <p>
              교체 실험 미실행 · 정책과 저장 증거를 분리해 바꿀 수 있는 채점
              방식의 오판만 분석합니다.
            </p>
          )}
          <div className="au-ids">
            기록 {row.replay_id.slice(0, 10)} · 정답표{" "}
            {data.reference_digest.slice(0, 10)}
          </div>
        </section>
      </div>
    </div>
  );
}
