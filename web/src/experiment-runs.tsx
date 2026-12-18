import { useEffect, useRef, useState } from "react";
import { ListChecks, Play, RefreshCw } from "lucide-react";
import { request, type Metrics, type PairedLatency } from "./api";
import { ms } from "./latency";
import { usd } from "./budget";
import "./experiment-runs.css";

const labels = {
  queued: "대기",
  running: "실행 중",
  retry: "재시도 대기",
  completed: "완료",
  failed: "실패",
  cancelled: "취소",
};
type Run = {
  experiment_id: string;
  capture: string;
  status: keyof typeof labels;
  held_microusd: number;
  charged_microusd: number | null;
  paired_latency: PairedLatency | null;
  comparison: null | { pairs: number; baseline: Metrics; candidate: Metrics };
};
type Ledger = {
  limit_microusd: number;
  reservation_microusd: number;
  available_microusd: number;
  items: Run[];
};
const url = "/v1/experiments/runs";

function Queue({ capture }: { capture: string }) {
  const [ledger, setLedger] = useState<Ledger>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const key = useRef("");
  const waiting = ledger?.items.some((r) => r.charged_microusd === null);
  useEffect(() => {
    if (busy) return;
    let disposed = false;
    let timer: number | undefined;
    async function load() {
      try {
        const result = await request<Ledger>(url);
        if (disposed) return;
        setLedger(result);
        if (result.items.some((r) => r.charged_microusd === null))
          timer = window.setTimeout(load, 2000);
      } catch (e) {
        if (!disposed) setError((e as Error).message);
      }
    }
    load();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
    };
  }, [busy, refresh]);

  async function submit(cancelId?: string) {
    if (!ledger || busy) return;
    setBusy(true);
    setError("");
    try {
      if (cancelId) {
        await request(url + "/" + cancelId + "/cancel", { method: "POST" });
      } else {
        // Preserve the key when a response is lost.
        key.current ||= crypto.randomUUID();
        await request("/v1/experiments", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": key.current,
          },
          body: JSON.stringify({
            mode: "recorded",
            pair: "BE",
            capture,
            cap_microusd: ledger.reservation_microusd,
          }),
        });
        key.current = "";
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="runs-panel">
      <p>
        저장된 B·E 검색 결과를 11건씩 3회 재채점합니다. 공용 가상 예산을 잠시
        예약하고 작업이 끝나면 전액을 반환합니다. 외부 모델은 호출하지 않습니다.
      </p>
      {ledger && (
        <>
          <div className="runs-stats">
            <div>
              공용 한도<b>{usd(ledger.limit_microusd)}</b>
            </div>
            <div>
              현재 잔액<b>{usd(ledger.available_microusd)}</b>
            </div>
            <div>
              작업당 예약<b>{usd(ledger.reservation_microusd)}</b>
            </div>
            <button
              className="runs-submit"
              disabled={busy}
              onClick={() => submit()}
            >
              <Play />
              재채점 요청
            </button>
          </div>
          <div className="runs-bar">
            <strong>최근 작업 · 최대 5건</strong>
            <button
              aria-label="작업 새로고침"
              disabled={busy}
              onClick={() => {
                setError("");
                setRefresh((n) => n + 1);
              }}
            >
              <RefreshCw />
              {waiting ? "자동 갱신 중" : "새로고침"}
            </button>
          </div>
          <div aria-live="polite">
            {ledger.items.length === 0 && <p>아직 요청한 실험이 없습니다.</p>}
            {ledger.items.map((run) => (
              <div className="runs-entry" key={run.experiment_id}>
                <span data-status={run.status}>{labels[run.status]}</span>
                <code title={run.experiment_id}>
                  {run.experiment_id.slice(0, 10)}
                </code>
                <div>
                  {run.capture !== capture && "이전 기록 · "}
                  {run.comparison ? (
                    <>
                      정답 수　B {run.comparison.baseline.successes}/
                      {run.comparison.pairs} · E{" "}
                      {run.comparison.candidate.successes}/
                      {run.comparison.pairs}
                      {run.paired_latency && (
                        <small>
                          검색 시간 차이 E − B · p50{" "}
                          {ms(run.paired_latency.p50_delta_us)} · p95{" "}
                          {ms(run.paired_latency.p95_delta_us)} · p99{" "}
                          {ms(run.paired_latency.p99_delta_us)}
                        </small>
                      )}
                    </>
                  ) : run.status === "failed" ? (
                    "기록 또는 워커 확인 필요"
                  ) : run.status === "cancelled" ? (
                    "예약 해제"
                  ) : (
                    "저장 기록 재채점"
                  )}
                </div>
                <b>
                  {run.charged_microusd === null
                    ? "예약 " + usd(run.held_microusd)
                    : "청구 " + usd(run.charged_microusd)}
                </b>
                {(run.status === "queued" || run.status === "retry") && (
                  <button
                    disabled={busy}
                    onClick={() => submit(run.experiment_id)}
                  >
                    취소
                  </button>
                )}
              </div>
            ))}
          </div>
        </>
      )}
      {error ? (
        <p role="alert">
          {error}{" "}
          {!ledger && (
            <button
              onClick={() => {
                setError("");
                setRefresh((n) => n + 1);
              }}
            >
              다시 조회
            </button>
          )}
        </p>
      ) : (
        !ledger && <p>예약 현황을 불러오는 중입니다.</p>
      )}
    </div>
  );
}

export function ExperimentRuns({ capture }: { capture: string }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="runs" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <ListChecks />
        재채점 대기열 <small>저장 기록 · B → E</small>
      </summary>
      {open && <Queue capture={capture} />}
    </details>
  );
}
