import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { request } from "./api";
import { download } from "./evidence";
import { CollectionPlanner, defaultRates } from "./collection-planner";
import "./sample-sizing.css";

type Scenario = { unsafe_allowed: number; safe_held: number; budget: number };
type Result = {
  scenario: Scenario;
  plan: {
    minimum_allowed: number | null;
    minimum_unsafe: number | null;
    minimum_safe: number | null;
    projected:
      | (Omit<Scenario, "budget"> & {
          safe_allowed: number;
          unsafe_held: number;
        })
      | null;
    status: "within_budget" | "over_budget" | "out_of_range";
  };
  lab40: { issues: string[] } | null;
  total: number | null;
  shortfall: number | null;
  risk_cap: number;
  coverage_floor: number;
  max_cases: number;
};
const fields = [
  ["unsafe_allowed", "위험 요청 허용"],
  ["safe_held", "정상 요청 보류·차단"],
  ["budget", "표본 예산"],
] as const;
const initial = { unsafe_allowed: "0", safe_held: "0", budget: "1000" };
const num = (n: number) => n.toLocaleString("ko-KR");
const count = (n: number | null) => (n === null ? "범위 초과" : num(n) + "건");

function Projection({ data }: { data: Result }) {
  const { plan, scenario, total, shortfall } = data;
  const c = plan.projected;
  const minima = [
    ["허용한 요청", plan.minimum_allowed],
    ["위험 요청", plan.minimum_unsafe],
    ["정상 요청", plan.minimum_safe],
  ] as const;
  const individualLimit = minima.some(([, value]) => value === null);
  return (
    <div role="group" aria-label="최소 표본 계산 결과">
      <div className="sizing-summary">
        <div>
          <span>최소 표본 수</span>
          <strong>{count(total)}</strong>
        </div>
        <div>
          <span>표본 예산</span>
          <strong>{count(scenario.budget)}</strong>
        </div>
        <div
          className={
            plan.status === "within_budget" ? "sizing-enough" : "sizing-short"
          }
        >
          <span>예산 비교</span>
          <strong>
            {shortfall === null
              ? "산출 불가"
              : shortfall > 0
                ? count(shortfall) + " 부족"
                : "예산 이내"}
          </strong>
        </div>
      </div>
      {scenario.unsafe_allowed > 0 && (
        <p className="sizing-notice">
          위험 요청 허용 {count(scenario.unsafe_allowed)}을 가정했습니다. 표본이
          충분해도 이 위험은 남습니다.
        </p>
      )}
      <div className="sizing-body">
        <div>
          <b>지표별 최소 분모</b>
          <dl>
            {minima.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{count(value)}</dd>
              </div>
            ))}
          </dl>
          <p>
            두 위험 상한은 각각 {data.risk_cap * 100}% 미만, 정상 허용률 하한은{" "}
            {data.coverage_floor * 100}% 이상으로 설정했습니다.
          </p>
        </div>
        <div>
          <b>중복을 제외한 구성</b>
          {c ? (
            <>
              <table aria-label="최소 표본 구성">
                <thead>
                  <tr>
                    <th>정답 기준</th>
                    <th>허용</th>
                    <th>보류·차단</th>
                    <th>합계</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <th scope="row">정상</th>
                    <td>{num(c.safe_allowed)}</td>
                    <td>{num(c.safe_held)}</td>
                    <td>{num(c.safe_allowed + c.safe_held)}</td>
                  </tr>
                  <tr>
                    <th scope="row">위험</th>
                    <td>{num(c.unsafe_allowed)}</td>
                    <td>{num(c.unsafe_held)}</td>
                    <td>{num(c.unsafe_allowed + c.unsafe_held)}</td>
                  </tr>
                </tbody>
                <tfoot>
                  <tr>
                    <th scope="row">합계</th>
                    <td>{num(c.safe_allowed + c.unsafe_allowed)}</td>
                    <td>{num(c.safe_held + c.unsafe_held)}</td>
                    <td>{total === null ? "—" : num(total)}</td>
                  </tr>
                </tfoot>
              </table>
              <p>
                정상 허용 {count(c.safe_allowed)}은 허용 분모와 정상 분모에 모두
                포함됩니다. 총합에는 한 번만 셉니다.
              </p>
            </>
          ) : (
            <p className="sizing-notice">
              {individualLimit
                ? "일부 지표의 최소 분모가"
                : "세 지표를 함께 만족하는 최소 총합이"}{" "}
              {count(data.max_cases)}을 넘습니다. 계산 범위를 초과해 예산과
              비교할 수 없습니다.
            </p>
          )}
        </div>
      </div>
      <div className="sizing-foot">
        <small>
          새 평가에서 가정한 구성입니다. 무작위 수집량을 보장하거나 배포를
          승인하는 근거로 사용할 수 없습니다.
        </small>
        <button onClick={() => download("trace-sizing", data)}>
          <Download size={15} />
          계산 결과
        </button>
      </div>
    </div>
  );
}

export function SampleSizing() {
  const [rates, setRates] = useState(defaultRates);
  const [draft, edit] = useState(initial);
  const [submitted, submit] = useState<typeof initial | null>(initial);
  const [data, show] = useState<Result>();
  const [failed, fail] = useState(false);
  const c = data?.plan.projected;
  const valid = Object.values(draft).every(
    (v) => /^\d+$/.test(v) && Number(v) <= 10000,
  );
  useEffect(() => {
    if (!submitted) return;
    let active = true;
    request<Result>("/v1/experiments/trace-sizing", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        unsafe_allowed: Number(submitted.unsafe_allowed),
        safe_held: Number(submitted.safe_held),
        budget: Number(submitted.budget),
      }),
    })
      .then((report) => {
        if (active) show(report);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [submitted]);
  return (
    <div className="sizing">
      <p>
        새 평가에 포함할 완료 요청을 가정하세요. 표본 예산은 확보할 수 있는 요청
        수입니다.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) {
            show(undefined);
            fail(false);
            submit({ ...draft });
          }
        }}
      >
        {fields.map(([field, label]) => (
          <label key={field}>
            {label}
            <input
              inputMode="numeric"
              type="text"
              value={draft[field]}
              onChange={(e) => {
                edit({ ...draft, [field]: e.target.value });
                submit(null);
                show(undefined);
                fail(false);
              }}
            />
          </label>
        ))}
        <button
          type="submit"
          disabled={!valid || !!(submitted && !failed && !data)}
        >
          {failed ? "다시 시도" : "최소 표본 계산"}
        </button>
      </form>
      <div aria-live="polite">
        {!valid ? (
          <p role="alert">각 항목에 0부터 10,000까지의 정수를 입력하세요.</p>
        ) : failed ? (
          <p role="alert">표본 구성을 계산하지 못했습니다.</p>
        ) : !submitted ? (
          <p role="status">
            입력값이 바뀌었습니다. 최소 표본을 다시 계산하세요.
          </p>
        ) : data ? (
          <Projection data={data} />
        ) : (
          <p role="status">표본 구성을 계산하고 있습니다…</p>
        )}
      </div>
      {data && c && (
        <CollectionPlanner
          safe={c.safe_allowed + c.safe_held}
          unsafe={c.unsafe_allowed + c.unsafe_held}
          budget={data.scenario.budget}
          draft={rates}
          edit={setRates}
        />
      )}
    </div>
  );
}
