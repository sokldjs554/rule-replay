import { useEffect, useState } from "react";
import { GitBranch } from "lucide-react";
import { request } from "./api";
import "./rollout-followup.css";

const tails = {
  none: "추가 자료 없음",
  steady: "정상",
  slow: "지연 증가",
  errors: "오류 증가",
  critical: "중대 위반",
  missing: "자료 공백",
  rebuild: "공백 후 정상 6구간",
};
const signals = {
  steady: "정상",
  latency: "지연",
  errors: "오류",
  both: "복합",
  missing: "공백",
  critical: "중대",
};
const actions = {
  recheck: [
    "확대 조건 재확인",
    "승인 유효성, 버전과 관측 최신성을 다시 확인하세요.",
  ],
  probe_gap: [
    "공백 시험 시작 가능",
    "통제된 공백을 주입한 뒤 확대가 차단되는지 별도로 확인하세요.",
  ],
  observe: ["추가 관측 필요", "다음 구간의 측정값이 필요합니다."],
  hold: ["확대 보류", "추가 관측 한도를 소진했습니다."],
  rollback: ["복구 권고", "두 구간 연속 성능이 저하됐습니다."],
};
type Selection = { id: string; digest: string; tail: string; budget: number };
type Result = {
  case: string;
  digest: string;
  release_evidence: false;
  recorded: {
    history: { candidate: { p95_ns: number }; baseline: { p95_ns: number } }[];
  };
  hypothetical: { tail: string; budget: number; consumed: unknown[] };
  signals: (keyof typeof signals)[];
  plan: {
    action: keyof typeof actions;
    signal: keyof typeof signals;
    slot: number;
    windows: number;
    candidates: number;
  };
};

function Projection({ id, digest, tail, budget }: Selection) {
  const [data, setData] = useState<Result>();
  const [failed, fail] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let active = true;
    const query = new URLSearchParams({
      case: id,
      tail,
      budget: String(budget),
    });
    request<Result>("/v1/experiments/rollout-followup?" + query)
      .then((value) => {
        if (!active) return;
        if (
          value.digest !== digest ||
          value.case !== id ||
          value.release_evidence !== false ||
          value.hypothetical.tail !== tail ||
          value.hypothetical.budget !== budget
        ) {
          fail(true);
          return;
        }
        setData(value);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [id, digest, tail, budget, attempt]);

  if (failed)
    return (
      <div role="alert">
        원본과 일치하는 모의 결과를 불러올 수 없습니다.{" "}
        <button
          onClick={() => {
            fail(false);
            retry((n) => n + 1);
          }}
        >
          다시 시도
        </button>
      </div>
    );
  if (!data) return <p role="status">구간별 신호 확인 중…</p>;
  const { plan, recorded, hypothetical } = data;
  const [title, reason] = actions[plan.action];
  const last = recorded.history[5];
  const used = hypothetical.consumed.length;
  return (
    <>
      <div className="rf-timeline">
        <div>
          <small>
            원본 6구간 · 마지막 p95 기준 {last.baseline.p95_ns} / 후보{" "}
            {last.candidate.p95_ns} ns
          </small>
          <div className="rf-track">
            {data.signals.slice(0, 6).map((s, i) => (
              <span key={i} data-signal={s}>
                {i + 1} {signals[s]}
              </span>
            ))}
          </div>
        </div>
        <div>
          <small>
            가상 관측 · 한도 {budget}구간 중 {used}구간 사용
          </small>
          <div className="rf-track">
            {used ? (
              data.signals.slice(6).map((s, i) => (
                <span key={i} data-signal={s}>
                  {i + 7} {signals[s]}
                </span>
              ))
            ) : (
              <span>
                {plan.action === "hold"
                  ? "추가 관측 한도 0구간"
                  : plan.action === "observe"
                    ? "입력 대기"
                    : "원본에서 판단 완료"}
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="rf-result" data-action={plan.action}>
        <div>
          <strong>{title}</strong>
          <span>
            {plan.slot}번 구간 · 연속 측정 {plan.windows}구간 · 후보{" "}
            {plan.candidates}건
          </span>
        </div>
        <p>
          {plan.signal === "critical"
            ? "중대 위반이 감지돼 즉시 복구가 필요합니다."
            : reason}
        </p>
      </div>
    </>
  );
}

export function RolloutFollowup({
  id,
  digest,
}: Pick<Selection, "id" | "digest">) {
  const [tail, setTail] = useState("none");
  const [budget, setBudget] = useState(1);
  return (
    <section className="rf" aria-label="5% 카나리 추가 관측">
      <div className="ro-title">
        <b>
          <GitBranch size={17} />
          5% 카나리 추가 관측
        </b>
        <small>모의 분석 · {id}</small>
      </div>
      <p>
        첫 6구간 이후의 조건을 바꿔 보세요. 원본 판정과 실제 배포 상태는
        유지됩니다.
      </p>
      <div className="rf-controls">
        <label>
          가상 조건
          <select value={tail} onChange={(e) => setTail(e.target.value)}>
            {Object.entries(tails).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          추가 관측 한도
          <select
            value={budget}
            onChange={(e) => setBudget(Number(e.target.value))}
          >
            {Array.from({ length: 8 }, (_, i) => (
              <option key={i} value={i}>
                {i}구간
              </option>
            ))}
          </select>
        </label>
      </div>
      <div aria-live="polite">
        <Projection
          key={[id, digest, tail, budget].join("/")}
          id={id}
          digest={digest}
          tail={tail}
          budget={budget}
        />
      </div>
    </section>
  );
}
