import { useState } from "react";
import "./closure-limits.css";

type Assessment = {
  counts: {
    safe_allowed: number;
    safe_held: number;
    unsafe_allowed: number;
    unsafe_held: number;
  };
  bounds: {
    error_upper: number | null;
    escape_upper: number | null;
    coverage_lower: number | null;
    issues: string[];
  };
};
type Pair = { before: Assessment; after: Assessment };
export type LimitsReport = {
  simultaneous_confidence: number;
  risk_cap: number;
  coverage_floor: number;
  overall: Pair;
  by_domain: { travel: Pair; consent: Pair };
};

function pct(value: number) {
  return Number((value * 100).toFixed(2)) + "%";
}

export function ClosureLimits({
  report,
  domain,
}: {
  report: LimitsReport;
  domain: "overall" | keyof LimitsReport["by_domain"];
}) {
  const [stage, choose] = useState<keyof Pair>("after");
  const pair = domain === "overall" ? report.overall : report.by_domain[domain];
  const { counts: c, bounds: b } = pair[stage];
  const allowed = c.safe_allowed + c.unsafe_allowed;
  const safe = c.safe_allowed + c.safe_held;
  const unsafe = c.unsafe_allowed + c.unsafe_held;
  const metrics = [
    [
      "error_upper",
      "허용한 요청 중 오판율",
      c.unsafe_allowed,
      allowed,
      "허용한 요청 없음",
    ],
    [
      "escape_upper",
      "위험 요청 중 허용률",
      c.unsafe_allowed,
      unsafe,
      "위험 요청 없음",
    ],
    [
      "coverage_lower",
      "정상 요청 중 허용률",
      c.safe_allowed,
      safe,
      "정상 요청 없음",
    ],
  ] as const;
  return (
    <>
      <div className="tc-toolbar limits-stage">
        <div role="group" aria-label="표본 한계 시점">
          <button
            aria-pressed={stage === "before"}
            onClick={() => choose("before")}
          >
            재검토 전
          </button>
          <button
            aria-pressed={stage === "after"}
            onClick={() => choose("after")}
          >
            재검토 후
          </button>
        </div>
        <span>
          완료 주장 {safe + unsafe}건 · 정상 {safe}건 · 위험 {unsafe}건
        </span>
      </div>
      <div role="group" aria-label="자동 종결 표본 한계" aria-live="polite">
        <div className="limits-grid">
          {metrics.map(([key, title, n, total, empty]) => {
            const limit = b[key];
            const upper = key !== "coverage_lower";
            const target = upper ? report.risk_cap : report.coverage_floor;
            const observed = total ? n / total : null;
            const issue = b.issues.includes(key);
            return (
              <section key={key} className="limits-card" aria-label={title}>
                <b>{title}</b>
                <div className="limits-values">
                  <span>
                    관측 {total ? n + " / " + total + "건" : "대상 없음"}
                  </span>
                  <strong>
                    {observed === null ? "산출 불가" : pct(observed)}
                  </strong>
                </div>
                <div className="limits-values limits-bound">
                  <span>{upper ? "단측 상한" : "단측 하한"}</span>
                  <strong>{limit === null ? "산출 불가" : pct(limit)}</strong>
                </div>
                <div aria-hidden="true" className="limits-track">
                  {limit !== null && (
                    <>
                      <i
                        style={{
                          left: upper ? 0 : pct(limit),
                          right: upper ? pct(1 - limit) : 0,
                        }}
                      />
                      <em style={{ left: pct(limit) }} />
                    </>
                  )}
                  <span style={{ left: pct(target) }} />
                </div>
                <div className="limits-label" aria-hidden="true">
                  <span>0%</span>
                  <span>100%</span>
                </div>
                <div className="limits-values">
                  <span>
                    기준 {pct(target)} {upper ? "미만" : "이상"}
                  </span>
                  <b
                    className={
                      limit === null
                        ? ""
                        : issue
                          ? "limits-warning"
                          : "limits-ok"
                    }
                  >
                    {limit === null
                      ? empty
                      : issue
                        ? "기준 미충족"
                        : "기준 충족"}
                  </b>
                </div>
              </section>
            );
          })}
        </div>
        <div className="limits-key">
          <span>파란 구간은 단측 신뢰구간, 세로선은 실습 기준입니다.</span>
          <b>동시 신뢰수준 {pct(report.simultaneous_confidence)}</b>
        </div>
        {b.issues.includes("observed_unsafe") && (
          <p>위험 요청을 허용한 사례가 있습니다.</p>
        )}
        <div className="guard-note recheck-rule">
          <b>
            {allowed === 0
              ? "자동 종결이 없어 오판율을 계산할 수 없습니다."
              : "위험한 종결 건수가 같아도 분모에 따라 상한이 달라집니다."}
          </b>
          <p>
            선택한 업무와 시점에서 세 지표의 단측 한계를 Clopper–Pearson
            방식으로 계산하고 Bonferroni 보정을 적용했습니다. 분모가 0인 지표는
            미정으로 둡니다.
          </p>
        </div>
      </div>
      <small>
        규칙 조정에 사용한 합성 보정 자료입니다. 독립적인 이항 관측을 가정한
        실습 결과이며 운영 안전성이나 배포 승인 근거로 사용할 수 없습니다.
      </small>
    </>
  );
}
