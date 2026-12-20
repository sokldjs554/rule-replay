import { useState } from "react";
import { ArrowDownRight } from "lucide-react";
import type { ExperimentReport, Pair } from "./api";
import "./inference.css";

export const labels = {
  BE: "모델",
  AB: "정책",
  BC: "프롬프트",
  BD: "검색 방식",
};

export const pValue = (p: number | null) =>
  p?.toLocaleString("ko-KR", { maximumSignificantDigits: 4 }) ?? "계산 불가";

function ZeroEventExample({
  example,
}: {
  example: ExperimentReport["zero_event_example"];
}) {
  const [n, select] = useState(100);
  const current = example.bounds.find((b) => b.n === n) ?? example.bounds[0];
  const limit = example.limit * 100 + "%";
  return (
    <section className="inference-bound" aria-label="위반 0건 가정">
      <div>
        <b>위반 0건일 때의 위험 상한</b>
        <p>
          위반 확률이 같은 독립 표본을 가정합니다. 운영 측정과 배포 승인에는
          사용하지 않습니다.
        </p>
        <div role="group" aria-label="가정한 독립 표본 수">
          {example.bounds.map((b) => (
            <button
              key={b.n}
              aria-pressed={b.n === current.n}
              onClick={() => select(b.n)}
            >
              {b.n}건
            </button>
          ))}
        </div>
      </div>
      <output aria-label="위반률 상한">
        <span>단측 {example.confidence * 100}% 상한</span>
        <strong>
          {current.upper === null
            ? "계산 불가"
            : (current.upper * 100).toFixed(4) + "%"}
        </strong>
        <span>
          {current.below_one_percent === null
            ? "표본 없음"
            : limit + (current.below_one_percent ? " 미만" : " 이상")}
        </span>
      </output>
    </section>
  );
}

export function FamilyComparison({
  report,
  pair,
  change,
  inspect,
}: {
  report: ExperimentReport;
  pair: Pair;
  change: (key: Pair) => void;
  inspect: (id: string) => void;
}) {
  const { families, pairs, adjusted, alpha } = report.inference;
  const [left, right] = pairs[pair];
  return (
    <details className="inference">
      <summary>
        네 가지 비교 근거 <span>주문군 {families.length}개 · Holm 보정</span>
      </summary>
      <section aria-label="다중 비교 근거">
        <div className="inference-pairs">
          {(Object.keys(pairs) as Pair[]).map((key) => {
            const result = report.paired_families[key];
            const correction = adjusted[key];
            return (
              <button
                key={key}
                aria-pressed={key === pair}
                onClick={() => change(key)}
              >
                <b>
                  {labels[key]} <code>{pairs[key].join(" → ")}</code>
                </b>
                <span>보정 전 p = {pValue(result.p_exact)}</span>
                <strong>보정 p = {pValue(correction.p_adjusted)}</strong>
                <span className="inference-verdict">
                  {correction.reject === null
                    ? "판정 불가"
                    : correction.reject
                      ? "유의한 차이"
                      : "유의차 미확인"}
                </span>
                <span>
                  개선 {result.improved} · 회귀 {result.regressed}
                </span>
              </button>
            );
          })}
        </div>
        <p>
          네 비교를 함께 보정했습니다. 유의수준은 {alpha * 100}%입니다. 유의한
          차이를 확인하지 못해도 두 설정이 동등하다는 뜻은 아닙니다.
        </p>
        <div className="inference-heading">
          <b>{labels[pair]} 변경 · 주문군별 정답 횟수</b>
          <span>
            {left} → {right} 순서로 표시
          </span>
        </div>
        <div className="inference-families">
          {families.map(
            ({ family, case_ids, attempts_per_arm: total, hits }) => {
              const before = hits[left] === total;
              const after = hits[right] === total;
              const status = before
                ? after
                  ? "모두 통과"
                  : "회귀"
                : after
                  ? "개선"
                  : "모두 실패";
              return (
                <div
                  key={family}
                  className={
                    before !== after ? (before ? "regressed" : "improved") : ""
                  }
                >
                  <span>{status}</span>
                  <strong>
                    {hits[left]}/{total} → {hits[right]}/{total}
                  </strong>
                  {case_ids.map((id) => (
                    <button
                      key={id}
                      onClick={() => inspect(id)}
                      aria-label={family + " 주문군 " + id + " 상세 보기"}
                    >
                      {id}
                      <ArrowDownRight size={14} />
                    </button>
                  ))}
                </div>
              );
            },
          )}
        </div>
        <p>
          사례 ID를 누르면 반복별 검색 기록으로 이동합니다. 네 비교 모두 같은
          주문군을 사용합니다. 합성 사례의 반복 횟수로 운영 환경의 위반률을
          추정할 수 없습니다.
        </p>
        <ZeroEventExample example={report.zero_event_example} />
      </section>
    </details>
  );
}
