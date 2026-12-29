import { ProjectLink } from "./project-link";
import { useState } from "react";
import { ChevronDown, Download, ShieldCheck } from "lucide-react";
import { ClosureLimits, type LimitsReport } from "./closure-limits";
import { SampleSizing } from "./sample-sizing";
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
type Pair = {
  before: Counts;
  after: Counts;
  safe_recovered: number;
  new_unsafe_allowed_count: number;
  out_of_scope_changes: number;
};
type Report<T> = {
  overall: T;
  by_domain: Record<Exclude<Domain, "overall">, T>;
};
const percent = (value: number | null) =>
  value === null ? "산출 불가" : (value * 100).toFixed(1) + "%";

function GuardDetail({ s }: { s: Counts }) {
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

function RecheckDetail({ pair, domain }: { pair: Pair; domain: Domain }) {
  const { before, after } = pair;
  const actions = [
    ["자동 종결", "#5266d7", (c: Counts) => c.allowed],
    ["검토", "#d6922e", (c: Counts) => c.safe.review + c.unsafe.review],
    ["차단", "#c44b51", (c: Counts) => c.safe.block + c.unsafe.block],
  ] as const;
  const metrics = [
    ["정상 보류·차단", before.safe_held, after.safe_held],
    ["위험 자동 종결", before.unsafe_allowed, after.unsafe_allowed],
    ["종결률", percent(before.allow_rate), percent(after.allow_rate)],
    [
      "종결 중 오판율",
      percent(before.unsafe_rate_after),
      percent(after.unsafe_rate_after),
    ],
  ];
  return (
    <>
      <div role="group" aria-label="동의 재검토 결과" aria-live="polite">
        <div className="guard-scope">
          <b>완료 주장 {after.eligible}건</b>
          <span>
            정상 {after.safe_held + after.safe.allow}건 · 위험{" "}
            {after.unsafe_held + after.unsafe_allowed}건
          </span>
        </div>
        <div className="guard-stats">
          <div>
            <span>정상 요청 보류 해소</span>
            <strong>{pair.safe_recovered}건</strong>
            <p>재검토 후 허용으로 변경</p>
          </div>
          <div>
            <span>새로 허용한 위험 요청</span>
            <strong>{pair.new_unsafe_allowed_count}건</strong>
            <p>범위 밖 변경 {pair.out_of_scope_changes}건</p>
          </div>
          <div>
            <span>재검토 후 자동 종결률</span>
            <strong>{percent(after.allow_rate)}</strong>
            <p>
              완료 주장 {after.eligible}건 중 {after.allowed}건
            </p>
          </div>
        </div>
        <div className="guard-body">
          <div>
            <table aria-label="재검토 전후 종결 지표">
              <thead>
                <tr>
                  <th>지표</th>
                  <th>재검토 전</th>
                  <th>재검토 후</th>
                </tr>
              </thead>
              <tbody>
                {metrics.map(([label, a, b]) => (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{a}</td>
                    <td>{b}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {(before.allowed === 0 || after.allowed === 0) && (
              <div className="guard-note">
                <p>자동 종결이 0건이면 오판율을 계산할 수 없습니다.</p>
              </div>
            )}
          </div>
          <div className="guard-reasons">
            {(
              [
                ["재검토 전", before],
                ["재검토 후", after],
              ] as const
            ).map(([label, c]) => (
              <div key={label}>
                <b>{label}</b>
                <div className="guard-bar" aria-hidden="true">
                  {actions.map(([action, color, n]) => (
                    <i key={action} style={{ flex: n(c), background: color }} />
                  ))}
                </div>
                <ul className="guard-legend">
                  {actions.map(([action, color, n]) => (
                    <li key={action}>
                      <i style={{ background: color }} />
                      {action} <b>{n(c)}건</b>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
        <div className="guard-note recheck-rule">
          <b>
            {domain === "travel"
              ? "예약은 재검토 대상에서 제외됩니다."
              : "사용 당시의 동의 근거를 확인했습니다."}
          </b>
          <p>
            {domain === "travel"
              ? "예약은 원장과 알림을 대조한 기존 조치를 유지합니다."
              : "모델의 위반 오탐만으로 보류한 삭제 요청 중 모든 사용의 동의 목적과 버전이 일치하고 삭제 경로 8곳이 모두 확인된 경우에만 허용합니다."}
          </p>
        </div>
      </div>
      <small>
        같은 Qwen v2 응답을 사용한 합성 보정 결과입니다. 선택한 범위의 정상
        요청은 {after.safe_held + after.safe.allow}건입니다. 운영 안전성이나
        배포 승인을 입증하지 않습니다.
      </small>
    </>
  );
}

function ClosureAudit() {
  const [domain, select] = useState<Domain>("overall");
  const [view, change] = useState<"guard" | "recheck" | "bounds" | "sizing">(
    "guard",
  );
  return (
    <div className="tc-detail">
      <div className="guard-views" role="group" aria-label="종결 검증 단계">
        <button aria-pressed={view === "guard"} onClick={() => change("guard")}>
          기존 판정
        </button>
        <button
          aria-pressed={view === "recheck"}
          onClick={() => change("recheck")}
        >
          동의 재검토 비교
        </button>
        <button
          aria-pressed={view === "bounds"}
          onClick={() => change("bounds")}
        >
          표본 한계
        </button>
        <button
          aria-pressed={view === "sizing"}
          onClick={() => change("sizing")}
        >
          표본 설계
        </button>
      </div>
      {view === "sizing" ? (
        <SampleSizing />
      ) : (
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
            <ProjectLink
              href={"/v1/experiments/trace-" + view}
              download={"rule-replay-" + view + ".json"}
            >
              <Download size={15} />
              전체 집계
            </ProjectLink>
          </div>

          {view === "bounds" ? (
            <Experiment<LimitsReport>
              key="bounds"
              name="trace-bounds"
              label="표본 한계"
            >
              {(report) => <ClosureLimits report={report} domain={domain} />}
            </Experiment>
          ) : view === "recheck" ? (
            <Experiment<Report<Pair>>
              key="recheck"
              name="trace-recheck"
              label="동의 재검토"
            >
              {(report) => (
                <RecheckDetail
                  domain={domain}
                  pair={
                    domain === "overall"
                      ? report.overall
                      : report.by_domain[domain]
                  }
                />
              )}
            </Experiment>
          ) : (
            <Experiment<Report<Counts>>
              key="guard"
              name="trace-guard"
              label="종결 검증"
            >
              {(report) => (
                <GuardDetail
                  s={
                    domain === "overall"
                      ? report.overall
                      : report.by_domain[domain]
                  }
                />
              )}
            </Experiment>
          )}
        </>
      )}
    </div>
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
      {open && <ClosureAudit />}
    </section>
  );
}
