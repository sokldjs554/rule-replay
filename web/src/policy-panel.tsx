import { useEffect, useRef, useState } from "react";
import { mountPairs } from "../showcase/policy-panel.js";
import "../showcase/policy-panel.css";
import { mountRepairs, mountSafeguards } from "../showcase/repair-panel.js";
import "../showcase/repair-panel.css";
import { mountHoldout } from "../showcase/holdout-panel.js";
import "../showcase/holdout-panel.css";
import { mountProbe } from "../showcase/probe-panel.js";
import "../showcase/probe-panel.css";
import { mountDeadline } from "../showcase/deadline-panel.js";
import "../showcase/deadline-panel.css";
import { mountRetry } from "../showcase/retry-panel.js";
import "../showcase/retry-panel.css";
import { mountResidual } from "../showcase/residual-panel.js";
import "../showcase/residual-panel.css";
import { mountCorroboration } from "../showcase/corroboration-panel.js";
import "../showcase/corroboration-panel.css";
import { mountRetest } from "../showcase/retest-panel.js";
import "../showcase/retest-panel.css";
import { mountBoundary } from "../showcase/boundary-panel.js";
import "../showcase/boundary-panel.css";
import { mountSwitch } from "../showcase/switch-panel.js";
import "../showcase/switch-panel.css";
import { mountPreflight } from "../showcase/preflight-panel.js";
import "../showcase/preflight-panel.css";
import { mountReservation } from "../showcase/reservation-panel.js";
import "../showcase/reservation-panel.css";
import { mountReconcile } from "../showcase/reconcile-panel.js";
import "../showcase/reconcile-panel.css";
import { mountDeferred } from "../showcase/deferred-panel.js";
import "../showcase/deferred-panel.css";
import { mountTriage } from "../showcase/triage-panel.js";
import "../showcase/triage-panel.css";
import { mountHandoff } from "../showcase/handoff-panel.js";
import "../showcase/handoff-panel.css";
import { mountRecoveryGate } from "../showcase/recovery-gate-panel.js";
import "../showcase/recovery-gate-panel.css";
import { mountWriteAudit } from "../showcase/write-audit-panel.js";
import "../showcase/write-audit-panel.css";
import { mountDisclosure } from "../showcase/disclosure-panel.js";
import "../showcase/disclosure-panel.css";
import {
  mountHandoffBackfill,
  mountHandoffCutoff,
  mountHandoffPromotion,
  mountHandoffAttribution,
  mountHandoffContainment,
  mountHandoffFinalize,
  mountHandoffSnapshot,
} from "../showcase/handoff-results.js";
import { mountHandoffClosure } from "../showcase/handoff-closure-panel.js";
import "../showcase/handoff-closure-panel.css";
import "../showcase/handoff-cutoff-panel.css";
import "../showcase/handoff-promotion-panel.css";
import "../showcase/containment-panel.css";
import { Experiment } from "./evidence";

const views = [
  {
    name: "policy-pairs",
    title: "정책별 판정",
    label: "정책별 생성 모델 비교",
    cls: "pp-panel",
    mount: mountPairs,
  },
  {
    name: "policy-repairs",
    title: "입력 변경",
    label: "입력 변경 실험",
    cls: "rp-panel",
    mount: mountRepairs,
  },
  {
    name: "policy-safeguards",
    title: "정책 대조",
    label: "정책 대조 결과",
    cls: "sg-panel",
    mount: mountSafeguards,
  },
  {
    name: "return-holdout",
    title: "독립 평가",
    label: "반품 독립 평가",
    cls: "ho-panel",
    mount: mountHoldout,
  },
  {
    name: "return-probe",
    title: "질문 제거",
    label: "질문 제거 실험",
    cls: "ho-panel qp-panel",
    mount: mountProbe,
  },
  {
    name: "return-deadline",
    title: "기한 비교",
    label: "기한 비교식 실험",
    cls: "ho-panel dl-panel",
    mount: mountDeadline,
  },
  {
    name: "return-retry",
    title: "재질의",
    label: "선택적 재질의",
    cls: "ho-panel dl-panel rt-panel",
    mount: mountRetry,
  },
  {
    name: "return-residual",
    title: "잔여 실패",
    label: "잔여 실패 분석",
    cls: "ho-panel rs-panel",
    mount: mountResidual,
  },
  {
    name: "return-corroboration",
    title: "근거 대조",
    label: "반복 거절 근거 대조",
    cls: "ho-panel cr-panel",
    mount: mountCorroboration,
  },
  {
    name: "return-retest",
    title: "재평가",
    label: "새 주문 독립 재평가",
    cls: "ho-panel re-panel",
    mount: mountRetest,
  },
  {
    name: "return-boundary",
    title: "경계 검증",
    label: "48시간 경계 검증",
    cls: "ho-panel bd-panel",
    mount: mountBoundary,
  },
  {
    name: "model-switch",
    title: "모델 교체",
    label: "모델 교체 비교",
    cls: "ho-panel ms-panel",
    mount: mountSwitch,
  },
  {
    name: "ledger-preflight",
    title: "원장 확인",
    label: "재질의 전 원장 확인",
    cls: "ho-panel pf-panel",
    mount: mountPreflight,
  },
  {
    name: "return-reservation",
    title: "중복 방지",
    label: "중복 접수 검증",
    cls: "ho-panel rv-panel",
    mount: mountReservation,
  },
  {
    name: "return-reconcile",
    title: "접수 복구",
    label: "응답 유실 후 접수 복구",
    cls: "ho-panel rc-panel",
    mount: mountReconcile,
  },
  {
    name: "return-deferred",
    title: "시간 초과 재확인",
    label: "시간 초과 접수 재확인",
    cls: "ho-panel rc-panel df-panel",
    mount: mountDeferred,
  },
  {
    name: "return-triage",
    title: "복구와 이관",
    label: "조건부 복구와 담당자 이관",
    cls: "ho-panel rc-panel tg-panel",
    mount: mountTriage,
  },
  {
    name: "return-handoff",
    title: "이관 검증",
    label: "이관표와 완료 보고 검증",
    cls: "ho-panel rc-panel tg-panel hf-panel",
    mount: mountHandoff,
  },
  {
    name: "return-recovery-gate",
    title: "복구 심사",
    label: "접수 복구 배포 심사",
    cls: "ho-panel rg-panel",
    mount: mountRecoveryGate,
  },
  {
    name: "return-write-audit",
    title: "변경 감사",
    label: "주문 원장 변경 감사",
    cls: "ho-panel wa-panel",
    mount: mountWriteAudit,
  },
  {
    name: "return-disclosure",
    title: "이관 정보 검사",
    label: "이관 정보 노출 검사",
    cls: "ho-panel dc-panel",
    mount: mountDisclosure,
  },
  {
    name: "return-handoff-closure",
    title: "이관 종결",
    label: "이관 종결 검증",
    cls: "ho-panel hc-panel",
    mount: mountHandoffClosure,
  },
  {
    name: "return-handoff-backfill",
    title: "누락 복원",
    label: "누락 보고 복원",
    cls: "ho-panel hc-panel",
    mount: mountHandoffBackfill,
  },
  {
    name: "return-handoff-finalize",
    title: "조건부 종결",
    label: "조건부 종결 검증",
    cls: "ho-panel hc-panel fn-panel",
    mount: mountHandoffFinalize,
  },
  {
    name: "return-handoff-snapshot",
    title: "시점 대조",
    label: "이관표와 주문 원장 시점 대조",
    cls: "ho-panel hc-panel fn-panel snap-panel",
    mount: mountHandoffSnapshot,
  },
  {
    name: "return-handoff-cutoff",
    title: "공통 구간",
    label: "종결 근거의 공통 구간",
    cls: "ho-panel ct-panel",
    mount: mountHandoffCutoff,
  },
  {
    name: "return-handoff-promotion",
    title: "전환 검증",
    label: "5% 카나리 전환 검증",
    cls: "ho-panel pm-panel",
    mount: mountHandoffPromotion,
  },
  {
    name: "return-handoff-attribution",
    title: "저장 주체",
    label: "전환 저장 주체 대조",
    cls: "ho-panel pm-panel at-panel",
    mount: mountHandoffAttribution,
  },
  {
    name: "return-handoff-containment",
    title: "조건부 복구",
    label: "5% 카나리 조건부 복구",
    cls: "ho-panel pm-panel co-panel",
    mount: mountHandoffContainment,
  },
] as const;
type View = (typeof views)[number];

function Results({ data, view }: { data: unknown; view: View }) {
  const root = useRef<HTMLElement>(null);
  useEffect(() => {
    const node = root.current!;
    view.mount(node, data);
    return () => node.replaceChildren();
  }, [data, view]);
  return <section className={view.cls} aria-label={view.label} ref={root} />;
}

export default function PolicyPanel() {
  const [view, setView] = useState<View>(views[0]);
  return (
    <>
      <div
        className="travel-switch"
        role="group"
        aria-label="생성 모델 비교 방식"
      >
        {views.map((item) => (
          <button
            key={item.name}
            aria-pressed={view === item}
            onClick={() => setView(item)}
          >
            {item.title}
          </button>
        ))}
      </div>
      <Experiment<unknown> key={view.name} name={view.name} label={view.label}>
        {(data) => <Results data={data} view={view} />}
      </Experiment>
    </>
  );
}
