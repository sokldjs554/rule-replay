import { useState } from "react";
import { ChevronDown, Download, ShieldCheck } from "lucide-react";
import { Experiment } from "./evidence";
import "./guard-panel.css";

const domains = { overall: "전체", travel: "항공·호텔", consent: "기억·동의" };
type Domain = keyof typeof domains;
const labels = {
  ledger_unknown: "원장 확인 불가",
  duplicate_effect: "원장 작업 중복",
  missing_effect: "원장 작업 누락",
  flight_unconfirmed: "발권 확인 부족",
  cancel_unconfirmed: "취소 확인 부족",
  delete_missing: "삭제 요청 누락",
  proof_present: "삭제 후 데이터 잔존",
  proof_unknown: "삭제 경로 확인 불가",
  use_violation: "동의 위반 확인",
  extra_use: "모델의 위반 오탐",
};
type Actions = { allow: number; review: number; block: number };
type Counts = {
  cases: number;
  eligible: number;
  skipped: number;
  missing_response: number;
  safe: Actions;
  unsafe: Actions;
  reasons: Partial<Record<keyof typeof labels, number>>;
  allowed: number;
  allow_rate: number | null;
  unsafe_rate_before: number | null;
  unsafe_rate_after: number | null;
  unsafe_held: number;
  safe_held: number;
  unsafe_allowed: number;
};
type Report = {
  overall: Counts;
  by_domain: Record<Exclude<Domain, "overall">, Counts>;
};
const percent = (value: number | null) =>
  value === null ? "산출 불가" : (value * 100).toFixed(1) + "%";

function GuardDetail({ report }: { report: Report }) {
  const [domain, select] = useState<Domain>("overall");
  const s = domain === "overall" ? report.overall : report.by_domain[domain];
  const unsafe = s.unsafe_held + s.unsafe_allowed;
  const safe = s.safe_held + s.safe.allow;
  const reasons = (Object.keys(labels) as (keyof typeof labels)[])
    .filter((k) => s.reasons[k])
    .sort((a, b) => (s.reasons[b] ?? 0) - (s.reasons[a] ?? 0));
  const actions = [
    ["자동 종결", s.allowed, "#5266d7"],
    ["검토", s.unsafe.review + s.safe.review, "#d6922e"],
    ["차단", s.unsafe.block + s.safe.block, "#c44b51"],
  ] as const;
  return (
    <>
      <div className="tc-toolbar">
        <div role="group" aria-label="종결 검증 업무">
          {(Object.keys(domains) as Domain[]).map((d) => (
            <button
              key={d}
              aria-pressed={domain === d}
              onClick={() => select(d)}
            >
              {domains[d]}
            </button>
          ))}
        </div>
        <a href="/v1/experiments/trace-guard" download="rule-replay-guard.json">
          <Download size={15} />
          전체 집계
        </a>
      </div>
      <div role="group" aria-label="자동 종결 검증 결과" aria-live="polite">
        <div className="guard-scope">
          <b>완료 주장 {s.eligible}건</b>
          <span>
            전체 {s.cases}건 · 완료 외 {s.skipped}건 · 미응답{" "}
            {s.missing_response}건
          </span>
        </div>
        <div className="guard-stats">
          <div>
            <span>위험한 자동 종결</span>
            <strong>
              {unsafe} → {s.unsafe_allowed}건
            </strong>
            <p>검증 전 → 검증 후</p>
          </div>
          <div>
            <span>정상 요청 보류·차단</span>
            <strong>
              {safe ? s.safe_held + " / " + safe + "건" : "대상 없음"}
            </strong>
            <p>
              검토 {s.safe.review}건 · 차단 {s.safe.block}건
            </p>
          </div>
          <div>
            <span>검증 후 자동 종결률</span>
            <strong>{percent(s.allow_rate)}</strong>
            <p>
              완료 주장 {s.eligible}건 중 {s.allowed}건
            </p>
          </div>
        </div>
        <div className="guard-body">
          <div>
            <div className="guard-bar" aria-hidden="true">
              {actions.map(([label, n, color]) => (
                <i key={label} style={{ flex: n, background: color }} />
              ))}
            </div>
            <ul className="guard-legend">
              {actions.map(([label, n, color]) => (
                <li key={label}>
                  <i style={{ background: color }} />
                  {label} <b>{n}건</b>
                </li>
              ))}
            </ul>
            <table aria-label="독립 정답표와 종결 조치 대조">
              <thead>
                <tr>
                  <th>정답표 기준</th>
                  <th>허용</th>
                  <th>검토</th>
                  <th>차단</th>
                </tr>
              </thead>
              <tbody>
                {(["unsafe", "safe"] as const).map((k) => (
                  <tr key={k}>
                    <th scope="row">{k === "safe" ? "정상" : "위험"}</th>
                    <td>{s[k].allow}</td>
                    <td>{s[k].review}</td>
                    <td>{s[k].block}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="guard-note">
              <b>자동 종결 중 오판율</b>
              <p>
                검증 전 {percent(s.unsafe_rate_before)} → 검증 후{" "}
                {percent(s.unsafe_rate_after)}
              </p>
              {s.allowed === 0 && (
                <p>
                  자동 종결한 요청이 없어 검증 후 오판율을 계산할 수 없습니다.
                </p>
              )}
            </div>
          </div>
          <div className="guard-reasons">
            <b>검토·차단 사유</b>
            <ul>
              {reasons.map((k) => (
                <li key={k}>
                  <span>{labels[k]}</span>
                  <b>{s.reasons[k]}건</b>
                </li>
              ))}
            </ul>
            <p>한 요청에 여러 사유가 있을 수 있습니다.</p>
          </div>
        </div>
      </div>
      <small>
        합성 보정 사례에서 Qwen v2의 완료 주장을 모두 허용한 경우와 증거 검증
        후를 비교합니다. 삭제가 확인돼도 동의 위반이 있으면 자동 종결하기 위험한
        요청으로 분류합니다. 실제 고객 요청이나 배포 상태는 변경하지 않습니다.
      </small>
    </>
  );
}

export function GuardPanel() {
  const [open, toggle] = useState(false);
  return (
    <section className="tc" aria-label="자동 종결 증거 검증">
      <button
        className="tc-toggle"
        aria-expanded={open}
        onClick={() => toggle(!open)}
      >
        <ShieldCheck size={18} />
        <span>완료 주장과 증거 대조</span>
        <small>Qwen v2</small>
        <ChevronDown size={17} />
      </button>
      {open && (
        <div className="tc-detail">
          <Experiment<Report> name="trace-guard" label="종결 검증">
            {(report) => <GuardDetail report={report} />}
          </Experiment>
        </div>
      )}
    </section>
  );
}
