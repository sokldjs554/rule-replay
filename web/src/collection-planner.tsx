import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { request } from "./api";
import { download } from "./evidence";

export const defaultRates = { low: "40", high: "60", target: "95" };
type Rates = typeof defaultRates;
type Props = {
  safe: number;
  unsafe: number;
  budget: number;
  draft: Rates;
  edit: (next: Rates) => void;
};
type Report = {
  plan: {
    status: "within_budget" | "over_budget" | "out_of_range" | "impossible";
    minimum: number | null;
    at_budget: number;
    at_minimum: number | null;
    previous: number | null;
  };
  study: { budget: number; target_pct: number };
  max_cases: number;
  shortfall: number | null;
};

const fields = [
  ["low", "위험 비율 하한 (%)"],
  ["high", "위험 비율 상한 (%)"],
  ["target", "목표 확보 확률 (%)"],
] as const;

const count = (n: number) => n.toLocaleString("ko-KR") + "건";
function percent(p: number) {
  if (p > 0 && p < 0.000001) return "<0.0001%";
  if (p < 1 && p > 0.999999) return ">99.9999%";
  const nearest = Math.round(p * 100);
  const distance = Math.abs(p * 100 - nearest);
  return (
    (p * 100).toLocaleString("ko-KR", {
      maximumFractionDigits: distance > 1e-8 && distance < 0.005 ? 6 : 2,
      minimumFractionDigits: 2,
    }) + "%"
  );
}

function Summary({ report }: { report: Report }) {
  const { plan, study, shortfall } = report;
  const impossible = plan.status === "impossible";
  const { minimum, previous, at_minimum } = plan;
  return (
    <div role="group" aria-label="무작위 수집 결과">
      <div className="sizing-summary">
        <div>
          <span>최소 수집량</span>
          <strong>
            {minimum === null
              ? impossible
                ? "달성 불가"
                : "범위 초과"
              : count(minimum)}
          </strong>
        </div>
        <div>
          <span>예산 내 확보 확률</span>
          <strong>{percent(plan.at_budget)}</strong>
        </div>
        <div className={shortfall === 0 ? "sizing-enough" : "sizing-short"}>
          <span>예산 비교</span>
          <strong>
            {shortfall === null
              ? "산출 불가"
              : shortfall
                ? count(shortfall) + " 부족"
                : "예산 이내"}
          </strong>
        </div>
      </div>
      {minimum !== null && at_minimum !== null ? (
        <div className="collection-chart">
          <b>수집량별 최저 확보 확률</b>
          <span>목표 {study.target_pct}%</span>
          {(
            [
              [study.budget, plan.at_budget, "예산"],
              [minimum - 1, previous, "최소 직전"],
              [minimum, at_minimum, "최소"],
            ] as const
          ).map(
            ([n, value, label]) =>
              value !== null && (
                <div key={label}>
                  <span>
                    {label} {count(n)}
                  </span>
                  <div aria-hidden="true">
                    <i style={{ width: value * 100 + "%" }} />
                    <em style={{ left: study.target_pct + "%" }} />
                  </div>
                  <b>{percent(value)}</b>
                </div>
              ),
          )}
        </div>
      ) : (
        <p className="sizing-notice">
          {impossible
            ? "가정한 범위에 정상 또는 위험 요청이 전혀 없는 경우가 포함됩니다. 수집량을 늘려도 목표를 보장할 수 없습니다."
            : count(report.max_cases) +
              "까지 수집해도 목표 확률에 도달하지 못합니다."}
        </p>
      )}
      <div className="sizing-foot">
        <small>
          위험 비율이 일정하고 요청이 독립적일 때의 가상 계산입니다. 두 집단의
          수량만 확인하며 실제 오판과 배포 안전성은 별도 검증이 필요합니다.
        </small>
        <button onClick={() => download("trace-collection", report)}>
          <Download size={15} />
          수집 계획 저장
        </button>
      </div>
    </div>
  );
}

export function CollectionPlanner({
  safe,
  unsafe,
  budget,
  draft,
  edit,
}: Props) {
  const [submitted, submit] = useState<Rates | null>(null);
  const [report, show] = useState<Report>();
  const [failed, fail] = useState(false);
  const valid =
    [draft.low, draft.high].every(
      (v) => /^\d+(\.\d{1,4})?$/.test(v) && Number(v) <= 100,
    ) &&
    Number(draft.low) <= Number(draft.high) &&
    /^\d+$/.test(draft.target) &&
    Number(draft.target) >= 1 &&
    Number(draft.target) <= 99;
  useEffect(() => {
    if (!submitted) return;
    let active = true;
    request<Report>("/v1/experiments/trace-collection", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        quota: { safe, unsafe },
        budget,
        low: Number(submitted.low) / 100,
        high: Number(submitted.high) / 100,
        target_pct: Number(submitted.target),
      }),
    })
      .then((r) => {
        if (active) show(r);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [submitted, safe, unsafe, budget]);
  const pending = !!submitted && !report && !failed;
  return (
    <section className="collection" aria-label="무작위 수집 계획">
      <b>무작위 수집 계획</b>
      <p>
        정상 {count(safe)}과 위험 {count(unsafe)}을 각각 확보하려면 몇 건이
        필요할까요? 위 표본 예산 {count(budget)}을 적용합니다. 위험 비율이
        고정이면 하한과 상한을 같게 입력하세요.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (valid && !pending) {
            fail(false);
            show(undefined);
            submit({ ...draft });
          }
        }}
      >
        {fields.map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              type="text"
              inputMode={key === "target" ? "numeric" : "decimal"}
              value={draft[key]}
              onChange={(e) => {
                edit({ ...draft, [key]: e.target.value });
                submit(null);
                show(undefined);
                fail(false);
              }}
            />
          </label>
        ))}
        <button disabled={!valid || pending}>
          {failed ? "다시 시도" : "수집량 계산"}
        </button>
      </form>
      <div aria-live="polite">
        {!valid ? (
          <p role="alert">
            위험 비율은 0~100%에서 하한이 상한 이하가 되도록 소수 넷째 자리까지,
            목표는 1~99의 정수로 입력하세요.
          </p>
        ) : failed ? (
          <p role="alert">수집량을 계산하지 못했습니다.</p>
        ) : pending ? (
          <p role="status">수집량을 계산하고 있습니다…</p>
        ) : report ? (
          <Summary report={report} />
        ) : null}
      </div>
    </section>
  );
}
