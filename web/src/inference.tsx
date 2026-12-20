import { ArrowDownRight } from "lucide-react";
import type { ExperimentReport, Pair } from "./api";
import "./inference.css";

export const labels = {
  BE: "모델",
  AB: "정책",
  BC: "프롬프트",
  BD: "검색 방식",
};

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
  const { families, pairs } = report.inference;
  const [left, right] = pairs[pair];
  return (
    <details className="inference">
      <summary>
        네 가지 비교 근거 <span>주문군 {families.length}개 · 보정 전</span>
      </summary>
      <section aria-label="다중 비교 근거">
        <div className="inference-pairs">
          {(Object.keys(pairs) as Pair[]).map((key) => {
            const result = report.paired_families[key];
            return (
              <button
                key={key}
                aria-pressed={key === pair}
                onClick={() => change(key)}
              >
                <b>
                  {labels[key]} <code>{pairs[key].join(" → ")}</code>
                </b>
                <strong>
                  p ={" "}
                  {result.p_exact?.toLocaleString("ko-KR", {
                    maximumSignificantDigits: 4,
                  }) ?? "계산 불가"}
                </strong>
                <span>
                  개선 {result.improved} · 회귀 {result.regressed}
                </span>
              </button>
            );
          })}
        </div>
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
      </section>
    </details>
  );
}
