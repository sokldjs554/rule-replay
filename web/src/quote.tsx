import { useState, type FormEvent } from "react";
import { Calculator, ChevronDown } from "lucide-react";
import { request } from "./api";
import "./quote.css";
import {
  BudgetInputs,
  BudgetResult,
  readBudget,
  usd,
  type Budget,
} from "./budget";

type Quote = {
  budget: Budget;
  cases: number;
  base_calls: number;
  max_calls: number;
  base_microusd: number;
  max_microusd: number;
  baseline_microusd: number;
  candidate_microusd: number;
};
function Prices({
  name,
  label,
  factor,
}: {
  name: string;
  label: string;
  factor: number;
}) {
  return (
    <div className="quote-rates">
      <b>{label}</b>
      {(["input", "output"] as const).map((key, i) => (
        <label key={key}>
          {i ? "출력" : "입력"} 단가
          <input
            aria-label={label + (i ? " 출력 단가" : " 입력 단가")}
            type="number"
            name={name + "_" + key}
            min="0"
            max="1000"
            step="0.001"
            defaultValue={factor * (i ? 4 : 1)}
            required
          />
        </label>
      ))}
    </div>
  );
}

export function QuotePreview({ cases }: { cases: number }) {
  const [quote, setQuote] = useState<Quote>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function clear() {
    setQuote(undefined);
    setError("");
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const value = (name: string) => Number(data.get(name));
    const rates = (name: string) => ({
      input_nusd: Math.round(value(name + "_input") * 1000),
      output_nusd: Math.round(value(name + "_output") * 1000),
    });
    clear();
    setBusy(true);
    try {
      setQuote(
        await request<Quote>("/v1/experiments/quote", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            budget: readBudget(data),
            repeats: value("repeats"),
            calls_per_run: value("calls"),
            retries: value("retries"),
            input_tokens: value("input"),
            output_tokens: value("output"),
            baseline: rates("baseline"),
            candidate: rates("candidate"),
          }),
        }),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="quote">
      <summary>
        <Calculator /> 실험 비용 미리 계산 <span>가상 단가</span>
        <ChevronDown />
      </summary>
      <form aria-label="실험 비용 견적" onSubmit={submit} onChange={clear}>
        <p>
          같은 {cases}건을 두 생성 모델로 처리한다고 가정합니다. 단가는 예시이며
          실제 API 호출이나 결제는 없습니다.
        </p>
        <fieldset disabled={busy}>
          <div className="quote-plan">
            <label>
              사례당 반복
              <select name="repeats">
                {[3, 5].map((n) => (
                  <option key={n} value={n}>
                    {n}회
                  </option>
                ))}
              </select>
            </label>
            <label>
              실행당 호출
              <select name="calls">
                {[1, 2, 3, 4].map((n) => (
                  <option key={n} value={n}>
                    {n}회
                  </option>
                ))}
              </select>
            </label>
            <label>
              호출당 재시도
              <select name="retries" defaultValue="1">
                {[0, 1, 2, 3].map((n) => (
                  <option key={n} value={n}>
                    {n}회
                  </option>
                ))}
              </select>
            </label>
            <label>
              입력 토큰 상한
              <input
                name="input"
                type="number"
                min="1"
                max="1000000"
                required
                defaultValue="1000"
              />
            </label>
            <label>
              출력 토큰 상한
              <input
                name="output"
                type="number"
                min="1"
                max="1000000"
                required
                defaultValue="250"
              />
            </label>
          </div>
          <div className="quote-pair">
            <Prices name="baseline" label="기준" factor={1} />
            <Prices name="candidate" label="후보" factor={2} />
          </div>
          <BudgetInputs onEdit={clear} />
          <div className="quote-submit">
            <small>
              토큰 상한은 호출 1회 기준입니다. 단가는 100만 토큰당 달러로
              입력하세요.
            </small>
            <button type="submit">{busy ? "계산 중…" : "비용 계산"}</button>
          </div>
        </fieldset>
        {error && <p role="alert">{error}</p>}
        {quote && (
          <div role="status">
            <div className="quote-summary">
              <div>
                재시도 없이 · {quote.base_calls}회
                <strong>{usd(quote.base_microusd)}</strong>
              </div>
              <div>
                재시도 포함 · 최대 {quote.max_calls}회
                <strong>{usd(quote.max_microusd)}</strong>
              </div>
              <div>
                모델별 상한
                <span>
                  기준 {usd(quote.baseline_microusd)} · 후보{" "}
                  {usd(quote.candidate_microusd)}
                </span>
              </div>
            </div>
            <BudgetResult budget={quote.budget} />
          </div>
        )}
      </form>
    </details>
  );
}
