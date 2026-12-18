import { useState } from "react";
import { BookOpenCheck } from "lucide-react";
import type { AnswerClaim, Replay } from "./api";
import "./grounding.css";

export const labels = {
  supported: ["근거 일치", "ok"],
  contradicted: ["모순", "bad"],
  insufficient: ["근거 부족", "unknown"],
  unknown: ["미확인", "unknown"],
  non_factual: ["사실 주장 없음", "neutral"],
};
export const reasons: Record<string, string> = {
  rule_retrieved: "실행 당시 조회한 적용 조항과 일치합니다.",
  rule_conflict: "기한, 단위 또는 인용한 판본이 적용 조항과 다릅니다.",
  rule_not_retrieved: "적용 조항이 검색 결과에 없습니다.",
  rule_unavailable: "적용할 조항을 확인하지 못했습니다.",
  search_unavailable: "검색 기록을 확인하지 못했습니다.",
  effect_and_receipt: "저장 결과와 답변 시점의 확정 영수증을 확인했습니다.",
  effect_absent: "해당 작업의 저장 기록이 0건입니다.",
  no_matching_receipt:
    "저장 기록은 있지만 이 주문과 작업에 맞는 확정 영수증이 없습니다.",
  effects_unavailable: "저장 결과를 조회하지 못했습니다.",
  receipts_unavailable: "영수증 수집 기록이 없습니다.",
  courtesy: "인사말은 사실 검증에서 제외합니다.",
  unrecognized_claim:
    "현재 지원하는 기한·완료 문장에 해당하지 않아 검토가 필요합니다.",
};

function ClaimRow({
  claim,
  text,
  quote,
}: {
  claim: AnswerClaim;
  text: string;
  quote: string;
}) {
  const [label, tone] = labels[claim.label];
  return (
    <li>
      <span className={"claim-tag " + tone}>{label}</span>
      <div>
        <b>{text}</b>
        <small>{reasons[claim.reason_code] ?? claim.reason_code}</small>
        {claim.kind === "limit" && claim.label === "contradicted" && (
          <p>적용 조항 · {quote}</p>
        )}
        {claim.source_ids.length > 0 && (
          <div className="proof-ids">
            {claim.source_ids.map((id) => (
              <code key={id}>{id}</code>
            ))}
          </div>
        )}
      </div>
    </li>
  );
}

export function GroundingPanel({ result }: { result: Replay }) {
  const [arm, setArm] = useState<"before" | "after">("after");
  const { trace, expected_clause } = result.record[arm];
  const chars = Array.from(trace.response);
  return (
    <section className="answer-check" aria-label="답변 근거 검증">
      <div className="answer-title">
        <h2>
          <BookOpenCheck />
          답변 근거
        </h2>
        <div role="group" aria-label="답변 판본">
          {(["before", "after"] as const).map((k) => (
            <button key={k} aria-pressed={arm === k} onClick={() => setArm(k)}>
              {k === "before" ? "기존" : "후보"} ·{" "}
              {result.record[k].trace.version}
              {result.grounding[k].claims.some(
                (c) => c.label === "contradicted",
              ) && <span className="claim-alert">모순</span>}
            </button>
          ))}
        </div>
      </div>
      <ul aria-live="polite">
        {result.grounding[arm].claims.map((c) => (
          <ClaimRow
            key={c.start}
            claim={c}
            text={chars.slice(c.start, c.end).join("")}
            quote={expected_clause.quote}
          />
        ))}
      </ul>
    </section>
  );
}
