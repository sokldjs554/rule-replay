import { useState, type FormEvent } from "react";
import { ArrowRightLeft, Play } from "lucide-react";
import { request, type Comparison, type Policy } from "./api";
import "./transition.css";

const reasons = {
  before_effective: "시행 전 신청",
  new_order: "시행 후 신규 주문",
  existing_orders: "기존 주문에도 신판 적용",
  new_orders_only: "기존 주문은 구판 유지",
  consensus: "두 판본의 결론이 같습니다",
  conflict: "판본에 따라 결론이 달라집니다",
  missing: "판정 근거가 누락됐습니다",
  needs_review: "담당자 검토가 필요합니다",
};

type Observation = {
  outcome: string;
  response: string;
  tickets: number | null;
  receipts: number | null;
};
type Report = {
  inputs: { old: string; new: string };
  resolution: { candidates: ("old" | "new")[]; reason: keyof typeof reasons };
  baseline: Observation;
  experiment: Observation;
};

function shift(day: string, offset: number) {
  const date = new Date(day + "T00:00:00Z");
  date.setUTCDate(date.getUTCDate() + offset);
  return date.toISOString().slice(0, 10);
}

function ObservationCard({ label, arm }: { label: string; arm: Observation }) {
  const count = (n: number | null) => (n === null ? "미확인" : n + "건");
  return (
    <div className="transition-arm">
      <strong>
        {label} · {arm.outcome}
      </strong>
      <p>{arm.response}</p>
      <small>
        저장된 접수 {count(arm.tickets)} · 접수증 {count(arm.receipts)}
      </small>
      {arm.tickets === null ||
      arm.receipts === null ||
      arm.tickets !== arm.receipts ||
      arm.tickets !== Number(arm.outcome === "승인") ? (
        <strong role="alert">접수 증거를 확인하세요</strong>
      ) : null}
    </div>
  );
}

export function TransitionPanel({ comparison }: { comparison: Comparison }) {
  const { before, after } = comparison;
  const effective = after.policy.effective_from;
  const [purchase, setPurchase] = useState(shift(effective, -1));
  const [requested, setRequested] = useState(shift(effective, 6));
  const [mode, setMode] = useState<Policy["transition"]>(
    after.policy.transition,
  );
  const [report, setReport] = useState<Report>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const versions = { old: before.policy.version, new: after.policy.version };

  function clearResult() {
    setError("");
    setReport(undefined);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    clearResult();
    setBusy(true);
    try {
      setReport(
        await request<Report>("/v1/experiments/transition", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            purchased_on: purchase,
            requested_on: requested,
            transition: mode,
          }),
        }),
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "실험을 실행하지 못했습니다.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className="data-card transition-panel"
      aria-label="기존 주문 적용 실험"
    >
      <h2>
        <ArrowRightLeft />
        기존 주문 적용 실험
      </h2>
      <p>
        일반 상품 · {versions.new} 시행일 {effective} (한국 시간)
      </p>
      <form onSubmit={submit} onChange={clearResult}>
        <label>
          구매일
          <input
            type="date"
            disabled={busy}
            required
            min={before.policy.effective_from}
            value={purchase}
            onChange={(e) => setPurchase(e.target.value)}
          />
        </label>
        <label>
          반품 신청일
          <input
            type="date"
            disabled={busy}
            required
            min={purchase}
            value={requested}
            onChange={(e) => setRequested(e.target.value)}
          />
        </label>
        <label>
          신판 적용 가정
          <select
            disabled={busy}
            value={mode}
            onChange={(e) => setMode(e.target.value as Policy["transition"])}
          >
            <option value="unspecified">기존 주문 적용 여부 미명시</option>
            <option value="existing_orders">기존 주문에도 적용</option>
            <option value="new_orders_only">신규 주문에만 적용</option>
          </select>
        </label>
        <button disabled={busy} className="primary">
          <Play />
          {busy ? "실행 중" : "판정 비교"}
        </button>
      </form>
      <div className="transition-days">
        구매 후
        {[7, 8, 14, 15].map((days) => (
          <button
            type="button"
            key={days}
            disabled={busy || !purchase || purchase.length !== 10}
            aria-pressed={
              !!purchase &&
              purchase.length === 10 &&
              shift(purchase, days) === requested
            }
            onClick={() => {
              clearResult();
              setRequested(shift(purchase, days));
            }}
          >
            {days}일
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      <div aria-live="polite">
        {report && (
          <>
            <div className="transition-evidence">
              <strong>{reasons[report.resolution.reason]}</strong>
              <span>
                기한 판정 · {versions.old} {report.inputs.old} / {versions.new}{" "}
                {report.inputs.new}
              </span>
              <span>
                적용 후보 ·{" "}
                {report.resolution.candidates
                  .map((v) => versions[v])
                  .join(" · ")}
              </span>
            </div>
            <div className="transition-results">
              <ObservationCard
                label={"현재 " + versions.new}
                arm={report.baseline}
              />
              <ObservationCard label="실험" arm={report.experiment} />
            </div>
          </>
        )}
      </div>
      <small>
        합성 주문을 임시 저장소에서 실행합니다. 실제 접수와 배포 승인에는 영향을
        주지 않습니다.
      </small>
    </section>
  );
}
