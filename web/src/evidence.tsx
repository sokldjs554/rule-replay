import { useEffect, useState, type ReactNode } from "react";
import { Plane, ShieldCheck, ShoppingBag } from "lucide-react";
import { request } from "./api";
import "./travel.css";

export type Domain = "returns" | "travel" | "consent";

export function DomainSwitch({
  domain,
  change,
}: {
  domain: Domain;
  change: (v: Domain) => void;
}) {
  return (
    <div role="group" aria-label="실행 업무" className="travel-switch">
      <button
        aria-pressed={domain === "returns"}
        onClick={() => change("returns")}
      >
        <ShoppingBag />
        상품 반품
      </button>
      <button
        aria-pressed={domain === "travel"}
        onClick={() => change("travel")}
      >
        <Plane />
        항공·호텔 예약
      </button>
      <button
        aria-pressed={domain === "consent"}
        onClick={() => change("consent")}
      >
        <ShieldCheck />
        기억·동의
      </button>
    </div>
  );
}

export function Experiment<T>({
  name,
  label,
  children,
}: {
  name:
    | "travel"
    | "consent"
    | "policy-pairs"
    | "policy-repairs"
    | "policy-safeguards"
    | "return-holdout"
    | "return-probe"
    | "return-deadline"
    | "return-retry"
    | "return-residual"
    | "return-corroboration"
    | "return-retest"
    | "return-boundary"
    | "model-switch"
    | "ledger-preflight"
    | "return-reservation"
    | "return-reconcile"
    | "return-deferred"
    | "return-triage"
    | "return-handoff"
    | "return-recovery-gate"
    | "return-write-audit"
    | "return-disclosure"
    | "return-handoff-closure"
    | "return-handoff-backfill"
    | "return-handoff-finalize"
    | "return-handoff-snapshot"
    | "return-handoff-cutoff"
    | "return-handoff-promotion"
    | "return-handoff-attribution"
    | "return-handoff-containment"
    | "trace-comparison"
    | "trace-prompts"
    | "trace-guard"
    | "trace-recheck"
    | "trace-bounds"
    | `trace-overlap?threshold=${number}`
    | `trace-score?uses=${string}&erasure=${string}`
    | `trace-key?resolve=${boolean}`
    | `trace-review?a=${string}&b=${string}`;
  label: string;
  children: (report: T) => ReactNode;
}) {
  const [report, setReport] = useState<T>();
  const [error, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    request<T>("/v1/experiments/" + name)
      .then((data) => {
        if (active) setReport(data);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [attempt, name]);
  if (error)
    return (
      <div role="alert">
        {label} 기록을 불러오지 못했습니다.
        <button
          onClick={() => {
            fail(false);
            retry(attempt + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  return report ? (
    children(report)
  ) : (
    <p role="status">{label} 기록을 확인하고 있습니다…</p>
  );
}

export function download(
  name: "travel" | "consent" | "trace-sizing" | "trace-collection",
  report: unknown,
) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "rule-replay-" + name + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
