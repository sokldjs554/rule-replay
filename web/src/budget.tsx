import { useState, useRef } from "react";
import { CircleCheck, CircleAlert, Plus, X } from "lucide-react";
import "./budget.css";

export type Budget = {
  spent: number;
  reserved: number;
  available: number;
  shortfall: number;
  allowed: boolean;
};

export const usd = (micro: number) =>
  (micro / 1e6).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 6,
  });

// Parse decimal user input without rounding a small outstanding balance to zero.
function micro(value: FormDataEntryValue | null) {
  if (
    typeof value !== "string" ||
    !/^(?:\d{1,7}(?:\.\d{0,6})?|\.\d{1,6})$/.test(value)
  )
    throw Error("금액은 0 이상의 달러로 소수점 여섯째 자리까지 입력하세요.");
  const [whole, fraction = ""] = value.split(".");
  const amount = Number(whole) * 1_000_000 + Number(fraction.padEnd(6, "0"));
  if (amount > 1e12) throw Error("금액은 항목당 100만 달러까지 입력하세요.");
  return amount;
}

export function readBudget(data: FormData) {
  const limit = micro(data.get("limit"));
  const events = data.getAll("job").flatMap((job) => {
    const charge = data.get("settle-" + job);
    const reserve = {
      job,
      kind: "reserve",
      amount: micro(data.get("reserve-" + job)),
    };
    return charge === ""
      ? [reserve]
      : [reserve, { job, kind: "settle", amount: micro(charge) }];
  });
  return { limit, events };
}

export function BudgetInputs({ onEdit }: { onEdit: () => void }) {
  const [jobs, setJobs] = useState([1, 2]);
  const next = useRef(3);
  return (
    <section className="budget-history" aria-label="가상 예산과 이전 작업">
      <div className="budget-top">
        <label>
          총예산 ($)
          <input name="limit" inputMode="decimal" defaultValue="1" required />
        </label>
        <button
          type="button"
          disabled={jobs.length >= 500}
          onClick={() => {
            const id = next.current++;
            setJobs([...jobs, id]);
            onEdit();
          }}
        >
          <Plus /> 이전 작업 추가
        </button>
      </div>
      {jobs.length > 0 && (
        <>
          <small>
            확정 청구액을 비우면 예약액 전부를 유지합니다. 무료로 확정됐다면 0을
            입력하세요.
          </small>
          <div className="budget-row budget-keys" aria-hidden="true">
            <span>이전 작업</span>
            <span>예약액 ($)</span>
            <span>확정 청구액 ($)</span>
          </div>
          {jobs.map((id) => (
            <div key={id} className="budget-row">
              <span>작업 {id}</span>
              <input type="hidden" name="job" value={id} />
              <input
                name={"reserve-" + id}
                aria-label={"작업 " + id + " 예약액"}
                inputMode="decimal"
                required
                defaultValue={id === 1 ? "0.50" : id === 2 ? "0.40" : ""}
              />
              <input
                name={"settle-" + id}
                aria-label={"작업 " + id + " 확정 청구액"}
                inputMode="decimal"
                placeholder="정산 대기"
                defaultValue={id === 1 ? "0.25" : ""}
              />
              <button
                aria-label={"작업 " + id + " 삭제"}
                type="button"
                onClick={() => {
                  setJobs(jobs.filter((key) => key !== id));
                  onEdit();
                }}
              >
                <X />
              </button>
            </div>
          ))}
        </>
      )}
    </section>
  );
}

export function BudgetResult({ budget }: { budget: Budget }) {
  const Icon = budget.allowed ? CircleCheck : CircleAlert;
  return (
    <section
      className="budget-decision"
      aria-label="예산 판단"
      data-allowed={budget.allowed}
    >
      <strong>
        <Icon />
        {budget.allowed ? "예산 내 실행 가능" : usd(budget.shortfall) + " 부족"}
      </strong>
      <dl>
        {(
          [
            ["확정 청구", budget.spent],
            ["정산 대기", budget.reserved],
            ["현재 잔액", budget.available],
          ] as const
        ).map(([label, amount]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{usd(amount)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
