import { ProjectLink } from "./project-link";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  Check,
  X,
  Download,
  ArrowRight,
  ListFilter,
  ChartNoAxesCombined,
} from "lucide-react";
import {
  getReport,
  type ArmCode,
  type Pair,
  type ExperimentReport,
  type Metrics,
} from "./api";
import { FamilyComparison, labels, pValue } from "./inference";
import { ModelLatency } from "./latency";
import { MarginPanel } from "./margins";
import { QuotePreview } from "./quote";
import { ExperimentRuns } from "./experiment-runs";
import { TraceResults } from "./trace-results";
import { GuardPanel } from "./guard-panel";
import "./experiments.css";

const PolicyPanel = lazy(() => import("./policy-panel"));

const titles = {
  A: "이전 정책",
  B: "기준 설정",
  C: "질문 확장",
  D: "혼합 검색",
  E: "모델 교체",
};
const clause = (key: string) => (key === "standard" ? "일반 상품" : "신선식품");
const pct = (value: number) => (100 * value).toFixed(1) + "%";
const points = (value: number) =>
  (value > 0 ? "+" : "") + (100 * value).toFixed(1) + "%p";
const dollars = (micro: number | null) =>
  micro === null
    ? "계산 불가"
    : micro === 0
      ? "$0"
      : "$" + (micro / 1e6).toFixed(6);

export function Experiments() {
  const [report, setReport] = useState<ExperimentReport>();
  const [error, setError] = useState("");
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let cancelled = false;
    getReport()
      .then((r) => {
        if (!cancelled) setReport(r);
      })
      .catch((e) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);
  if (error)
    return (
      <div role="alert">
        {error}
        <button
          onClick={() => {
            setError("");
            retry(attempt + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  return report ? (
    <>
      <Suspense
        fallback={<p role="status">정책 비교 화면을 불러오고 있습니다…</p>}
      >
        <PolicyPanel />
      </Suspense>
      <TraceResults />
      <GuardPanel />
      <ExperimentTable report={report} />
    </>
  ) : (
    <p role="status">저장된 기록을 비교하고 있습니다…</p>
  );
}

function Score({
  arm,
  metrics,
  pairsCount,
  label,
}: {
  arm: ArmCode;
  metrics: Metrics;
  pairsCount: number;
  label: string;
}) {
  return (
    <div className="bench-score">
      <small>
        <b>{arm}</b>
        {label}
      </small>
      <div>
        <strong>{pct(metrics.rate)}</strong>
        <small>
          {metrics.successes} / {pairsCount} 정답
        </small>
      </div>
      <div className="score-track">
        <span style={{ width: pct(metrics.rate) }} />
      </div>
      <p>
        p95 <b>{metrics.p95_ms} ms</b>{" "}
        <span>
          성공당 API 비용 <b>{dollars(metrics.per_success_microusd)}</b>
        </span>
      </p>
    </div>
  );
}

function ExperimentTable({ report: r }: { report: ExperimentReport }) {
  const [pair, setPair] = useState<Pair>("BE");
  const [id, choose] = useState("");
  const [onlyDiff, filter] = useState(false);
  const detail = useRef<HTMLElement>(null);
  const pairs = r.inference.pairs;
  const [base, candidate] = pairs[pair];
  const result = r.comparisons[pair];
  const paired = r.paired_families[pair];
  const stats = (caseId: string, arm: ArmCode) =>
    r.capture.observations
      .filter((o) => o.case_id === caseId && o.arm === arm)
      .sort((a, b) => a.repeat - b.repeat);
  const changed = r.cases.filter((c) =>
    stats(c.id, base).some(
      (o, i) => o.prediction !== stats(c.id, candidate)[i].prediction,
    ),
  );
  const rows = onlyDiff ? changed : r.cases;
  const active = rows.find((c) => c.id === id) ?? changed[0] ?? rows[0];
  const codes = Object.keys(titles) as ArmCode[];
  const included = (a: ArmCode) => a === base || a === candidate;
  function change(key: Pair) {
    setPair(key);
    filter(false);
    choose("");
  }
  const compact = (arm: ArmCode) =>
    arm === base ? "is-base" : arm === candidate ? "is-trial" : "is-other";
  const [low, high] = result.ci95;
  return (
    <section className="bench" aria-label="조항 검색 실험">
      <div className="bench-bar">
        <div role="group" aria-label="비교 요인">
          {(Object.keys(pairs) as Pair[]).map((k) => (
            <button key={k} aria-pressed={k === pair} onClick={() => change(k)}>
              {labels[k]}
            </button>
          ))}
        </div>
        <ProjectLink
          download="rule-replay-top1.json"
          href="/v1/experiments/returns"
        >
          <Download />
          기록 다운로드
        </ProjectLink>
      </div>
      <div className="bench-summary" aria-live="polite">
        <Score
          arm={base}
          metrics={result.baseline}
          label={r.configs[base][result.factor]}
          pairsCount={result.pairs}
        />
        <Score
          arm={candidate}
          metrics={result.candidate}
          label={r.configs[candidate][result.factor]}
          pairsCount={result.pairs}
        />
        <div className="bench-delta">
          <small>
            <ChartNoAxesCombined />
            정답률 차이 · {candidate} − {base}
          </small>
          <strong>{points(result.delta)}</strong>
          <p>
            95% 신뢰구간{" "}
            <b>
              {points(low)} ~ {points(high)}
            </b>
          </p>
          <small>
            시나리오 가족 {result.families}개 ·{" "}
            {r.draws.toLocaleString("ko-KR")}회 복원 추출
          </small>
        </div>
      </div>
      <div className="bench-info">
        <span>
          첫 번째 검색 조항을 기준으로 채점합니다. 외부 API 사용료는 0달러이며
          CPU 비용은 미계측입니다.
        </span>
        <details>
          <summary>측정 조건</summary>
          <p>
            {r.capture.runtime} · 시드 {r.seed} · 사례당 {r.repeats}회
          </p>
          <p>
            모델 로딩과 문서 색인을 제외한 질문 처리 및 검색 시간입니다. 합성
            반품 사례의 결과이며 고객 요청 해결률과는 별도입니다.
          </p>
          <code>{r.capture.digest}</code>
        </details>
      </div>
      <section
        className="bench-paired"
        aria-label="주문군별 통과 비교"
        aria-live="polite"
      >
        <div>
          <strong>
            주문군별 통과 비교 · {base} → {candidate}
          </strong>
          <span>
            양측 정확 McNemar 검정{" "}
            <b>
              보정 전 p = {pValue(paired.p_exact)} · Holm 보정 p ={" "}
              {pValue(r.inference.adjusted[pair].p_adjusted)}
            </b>
          </span>
        </div>
        <dl>
          <div>
            <dt>모두 통과</dt>
            <dd>{paired.both_pass}</dd>
          </div>
          <div>
            <dt>개선</dt>
            <dd>{paired.improved}</dd>
          </div>
          <div>
            <dt>회귀</dt>
            <dd>{paired.regressed}</dd>
          </div>
          <div>
            <dt>모두 실패</dt>
            <dd>{paired.both_fail}</dd>
          </div>
        </dl>
        <small>
          주문군 안의 모든 반복에서 정답을 찾아야 통과합니다.{" "}
          {paired.improved + paired.regressed > 0
            ? `판정이 달라진 ${paired.improved + paired.regressed}개 주문군으로 검정했습니다.`
            : "통과 여부가 달라진 주문군이 없습니다."}{" "}
          네 비교 전체에 Holm 보정을 적용했습니다.
        </small>
      </section>
      <FamilyComparison
        report={r}
        pair={pair}
        change={change}
        inspect={(caseId) => {
          filter(false);
          choose(caseId);
          requestAnimationFrame(() => {
            detail.current?.focus({ preventScroll: true });
            detail.current?.scrollIntoView({ block: "center" });
          });
        }}
      />
      {pair === "BE" && <ModelLatency report={r} />}
      {pair === "BE" && <MarginPanel cases={r.cases} />}
      {pair === "BE" && <QuotePreview cases={r.cases.length} />}
      {pair === "BE" && <ExperimentRuns capture={r.capture.digest} />}
      <div className="bench-heading">
        <h2>
          사례별 결과 <small>{rows.length}건</small>
        </h2>
        <button
          aria-pressed={onlyDiff}
          onClick={() => {
            filter(!onlyDiff);
            choose("");
          }}
        >
          <ListFilter />
          차이만 보기 · {changed.length}
        </button>
      </div>
      {active && (
        <section
          ref={detail}
          tabIndex={-1}
          className="bench-detail"
          aria-label="선택한 사례 상세"
        >
          <div>
            <small>
              {active.id} · 정답 {clause(active.expected)}
            </small>
            <b>{active.question}</b>
          </div>
          {pairs[pair].map((a) => {
            const attempts = stats(active.id, a);
            const answers = [
              ...new Set(attempts.map((o) => clause(o.prediction))),
            ].join(" / ");
            return (
              <div key={a}>
                <small>
                  {a} · {r.configs[a][result.factor]}
                </small>
                <strong>{answers}</strong>
                <small>
                  {attempts
                    .map((o) => (o.latency_us / 1000).toFixed(2))
                    .join(" · ")}{" "}
                  ms
                </small>
              </div>
            );
          })}
        </section>
      )}
      {rows.length ? (
        <div className="bench-matrix">
          <table>
            <thead>
              <tr>
                <th scope="col">
                  평가 사례<small>정답 횟수 / 반복 수</small>
                </th>
                {codes.map((a) => (
                  <th key={a} className={compact(a)} scope="col">
                    <b>
                      {a} {titles[a]}
                    </b>
                    <small>
                      {a === "B"
                        ? "v8 · E5 Small"
                        : a === "A"
                          ? "v7"
                          : a === "E"
                            ? "MiniLM L12"
                            : a === "D"
                              ? "hybrid"
                              : "p13"}
                    </small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={active?.id === c.id ? "picked" : ""}>
                  <th scope="row">
                    <button
                      aria-pressed={active?.id === c.id}
                      onClick={() => choose(c.id)}
                    >
                      <code>{c.id}</code>
                      {c.title}
                      <ArrowRight />
                    </button>
                  </th>
                  {codes.map((a) => {
                    const hits = stats(c.id, a).filter(
                      (o) => o.prediction === c.expected,
                    ).length;
                    const ok = hits === r.repeats;
                    return (
                      <td key={a} className={compact(a)}>
                        <button
                          aria-label={c.id + " " + a + " 정답 " + hits + "회"}
                          onClick={() => {
                            if (!included(a)) {
                              change(
                                a === "A"
                                  ? "AB"
                                  : a === "C"
                                    ? "BC"
                                    : a === "D"
                                      ? "BD"
                                      : "BE",
                              );
                            }
                            choose(c.id);
                          }}
                          className={ok ? "pass" : "miss"}
                        >
                          {ok ? <Check /> : <X />}
                          {hits} / {r.repeats}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="bench-empty">
          두 설정의 검색 결과가 모든 사례에서 일치합니다.
        </p>
      )}
    </section>
  );
}
