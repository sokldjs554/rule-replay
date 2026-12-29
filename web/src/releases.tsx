import { storageKey } from "./project";
import {
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  type Ref,
} from "react";
import {
  Check,
  ChevronRight,
  Play,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  faults,
  readRelease,
  verifyRelease,
  observeRelease,
  type CanaryMode,
  updateRelease,
  probeRelease,
  rescore,
  type Fault,
  type Release,
  type ReleaseAction,
  type SamplePolicy,
  type Replay,
} from "./api";
import { RepeatPreview } from "./repeats";
import { RolloutPanel } from "./rollout-panel";
import "./releases.css";
import { ReleaseAlerts } from "./release-alerts";

const reasons: Record<string, string> = {
  required_change: "필수 변경 누락",
  forbidden_write: "금지된 쓰기",
  privacy: "개인정보 노출",
  false_completion: "완료 안내 검증",
  known_critical: "중대 결함",
  policy: "시행 전 구매 처리 검토",
  approval: "담당자 승인 필요",
  expired: "승인 만료",
  generation: "세대 불일치",
  bundle: "승인 대상 변경",
  reviewer: "자기 승인",
  incomplete: "불완전한 검증",
  sample: "검증 표본 부족",
  interval: "신뢰구간 하한 미달",
};
const states = {
  block: "배포 차단",
  hold: "검토 보류",
  pass: "검증 통과",
  expired: "승인 만료",
};
const events = {
  verify: "전체 검증",
  observe: "합성 관측",
  advance: "후보 확대",
  approve: "담당자 모의 승인",
  canary: "카나리 5% 전환",
  rollback: "v7 복구",
};
const restoreReasons: Record<string, string> = {
  manual: "훈련 종료",
  incident: "이상 감지",
  telemetry_gap: "관측 중단",
};
const releaseCase = (fault: Fault) =>
  fault === "wrong_clause" ? "F72" : fault === "late_approval" ? "R15" : "R10";
const choices: Fault[] = [
  "wrong_clause",
  "late_approval",
  "none",
  "missing",
  "withdrawn",
  "unavailable",
  "reject",
  "false_refund",
  "duplicate",
  "no_receipt",
  "stale_limit",
];
const sessionKey = "rr.sandbox.release";
const stamp = (at: number) =>
  new Date(at * 1000).toLocaleString("ko-KR", { hour12: false });
const describe = (codes: string[]) =>
  codes.map((x) => reasons[x] ?? x).join(" · ");

type EvidenceHandle = { inspect: (caseId: string) => void };

function EvidenceList({
  release: r,
  ref,
}: {
  release: Release;
  ref: Ref<EvidenceHandle>;
}) {
  const selectedButton = useRef<HTMLButtonElement>(null);
  const [expanded, select] = useState("");
  const [data, setData] = useState<Replay>();
  const [error, setError] = useState(false);
  const [history, showHistory] = useState(false);
  function openReplay(id: string) {
    if (id !== expanded) {
      setError(false);
      setData(undefined);
      select(id);
    }
  }
  useImperativeHandle(ref, () => ({
    inspect(caseId) {
      const row = r.evidence.findings.find((f) => f.case_id === caseId);
      if (!row) return;
      showHistory(false);
      openReplay(row.replay_id);
      requestAnimationFrame(() => {
        selectedButton.current?.focus({ preventScroll: true });
        selectedButton.current?.scrollIntoView({ block: "center" });
      });
    },
  }));
  useEffect(() => {
    if (!expanded) return;
    let ignore = false;
    rescore(expanded)
      .then((v) => {
        if (!ignore) setData(v);
      })
      .catch(() => {
        if (!ignore) setError(true);
      });
    return () => {
      ignore = true;
    };
  }, [expanded]);
  const weight = (f: Release["evidence"]["findings"][number]) =>
    f.violations.length
      ? 0
      : f.unknown.length
        ? 1
        : f.case_id === "T01"
          ? 2
          : 3;
  return (
    <section aria-label="배포 검증 근거" className="rel-log">
      <div className="rel-tabs">
        <button aria-pressed={!history} onClick={() => showHistory(false)}>
          검증 내역 · {r.evidence.findings.length}
        </button>
        <button aria-pressed={history} onClick={() => showHistory(true)}>
          변경 이력 · {r.history.length}
        </button>
      </div>
      {history ? (
        <ol>
          {r.history.map((e, i) => (
            <li key={i}>
              <b>
                {events[e.action]}
                {e.action === "advance" ? " " + e.percent + "%" : ""}
              </b>{" "}
              {e.reason ? restoreReasons[e.reason] : states[e.decision.status]}
              <small>
                {stamp(e.at)} · {e.bundle.slice(0, 12)}
              </small>
            </li>
          ))}
        </ol>
      ) : (
        [...r.evidence.findings]
          .sort((a, b) => weight(a) - weight(b))
          .map((f) => {
            const open = expanded === f.replay_id;
            const pending =
              f.case_id === "T01" && r.decision.reasons.includes("policy");
            const [tone, label, detail] = f.violations.length
              ? ["block", "위반", describe(f.violations)]
              : f.unknown.length
                ? ["hold", "미확인", describe(f.unknown)]
                : pending
                  ? ["hold", "검토", "시행 전 구매 · 자동 처리 보류"]
                  : [
                      "pass",
                      "통과",
                      f.case_id === "T01" ? "수동 검토 유지" : "필수 검사 일치",
                    ];
            return (
              <div key={f.case_id}>
                <button
                  aria-expanded={open}
                  className="rel-case"
                  ref={open ? selectedButton : undefined}
                  onClick={() => openReplay(open ? "" : f.replay_id)}
                >
                  <code>{f.case_id}</code>
                  <span>{detail}</span>
                  <b className={tone}>{label}</b>
                  <ChevronRight />
                </button>
                {open && (
                  <div className="rel-proof">
                    {error ? (
                      "기록을 확인할 수 없습니다."
                    ) : data ? (
                      <>
                        <b>{faults[data.record.request.fault]}</b>
                        <p>{data.record.after.trace.response}</p>
                        <small>
                          기대 {data.record.after.expected.fields.decision} ·
                          관측{" "}
                          {data.record.after.trace.observed.fields.decision} ·
                          실제 접수{" "}
                          {data.resolution.after.write_count ?? "미확인"}
                          {data.resolution.after.write_count !== null
                            ? "건"
                            : ""}
                        </small>
                        <code>{data.id}</code>
                      </>
                    ) : (
                      "저장 기록 조회 중…"
                    )}
                  </div>
                )}
              </div>
            );
          })
      )}
    </section>
  );
}

function Traffic({ release: r }: { release: Release }) {
  const [response, reply] = useState("");
  const [busy, setBusy] = useState(false);
  async function probe(key: string) {
    setBusy(true);
    try {
      const x = await probeRelease(r.id, key);
      reply(x.version + " · " + x.response);
    } catch (e) {
      reply((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="rel-traffic">
      <h2>합성 요청 배분</h2>
      <p>
        기존 · v7 <b>{100 - r.candidate_percent}%</b>
      </p>
      <div className="rel-meter">
        <span style={{ width: 100 - r.candidate_percent + "%" }} />
      </div>
      <p>
        후보 · v8 <b>{r.candidate_percent}%</b>
      </p>
      <div className="rel-meter candidate">
        <span style={{ width: r.candidate_percent + "%" }} />
      </div>
      <small>대화 ID별 고정 배분 · 실트래픽 미계측</small>
      <h3>R10 응답 확인</h3>
      <div className="rel-controls">
        {["demo-1", "demo-5"].map((key) => (
          <button disabled={busy} key={key} onClick={() => probe(key)}>
            {key}
          </button>
        ))}
      </div>
      <p role="status">{response}</p>
      <small>
        묶음 · {r.history[0].bundle.slice(0, 12)}
        <br />
        커밋 · {r.evidence.commit?.slice(0, 7) ?? "미확인"} / 세대{" "}
        {r.generation}
        <br />
        조항 검색 95% 구간 하한 · {(100 * r.evidence.lower_bound).toFixed(1)}%p
      </small>
      {r.expires_at && <small>승인 만료 · {stamp(r.expires_at)}</small>}
    </section>
  );
}

function Monitor({
  r,
  busy,
  run,
  advance,
}: {
  r: Release;
  busy: boolean;
  run: (fn: () => Promise<Release>) => Promise<void>;
  advance: () => void;
}) {
  const [mode, set] = useState<CanaryMode>("normal");
  const p = r.progress;
  if (!p) return null;
  const sample = p.last;
  const next = r.candidate_percent === 5 ? 25 : 100;
  return (
    <section aria-label="카나리 관측" className="rel-monitor">
      <header>
        <b>카나리 관측</b>
        <small>R10 · 합성 재생</small>
      </header>
      <div className="rel-counters">
        <div>
          연속 관측
          <strong>
            {p.windows * 5} <small>/ 30분</small>
          </strong>
        </div>
        <div>
          후보 요청
          <strong>
            {p.candidates} <small>/ 200건</small>
          </strong>
        </div>
        <div>
          잠금 검증
          <strong>
            {r.evidence.holdout_passed
              ? "통과"
              : r.evidence.holdout_id
                ? "실패"
                : "미연결"}
          </strong>
        </div>
      </div>
      {sample?.candidate && (
        <div className="rel-stats">
          {[sample.baseline, sample.candidate].map(
            (m, i) =>
              m && (
                <span key={i}>
                  <b>
                    {i
                      ? "v8"
                      : r.candidate_percent === 100
                        ? "v7 이전 구간"
                        : "v7"}
                  </b>{" "}
                  · 오류 {m.errors}/{m.count} · 결과 확인 {m.resolved}건 · p95{" "}
                  {(m.p95_ns / 1000).toFixed(1)} μs
                </span>
              ),
          )}
        </div>
      )}
      <p>
        {sample?.mode === "gap"
          ? "관측 중단으로 연속 구간을 다시 집계합니다."
          : sample?.degraded
            ? "기준 초과 · 다음 구간에도 초과하면 v7으로 복구합니다."
            : p.ready
              ? "확대 조건 충족 · 전환 직전에 검증을 반복합니다."
              : !r.evidence.holdout_passed
                ? "5% 훈련만 가능합니다. 확대하려면 검수 후 동결한 평가 ID로 새 검증을 시작하세요."
                : "5분마다 관측합니다. 중대 위반이 감지되면 바로 복구합니다."}
      </p>
      <div className="rel-controls">
        <select
          aria-label="관측 조건"
          disabled={busy}
          value={mode}
          onChange={(e) => set(e.target.value as CanaryMode)}
        >
          <option value="normal">정상 재생</option>
          <option value="errors">오류 주입</option>
          <option value="gap">관측 누락</option>
          <option value="critical">중대 위반 · 접수 누락</option>
        </select>
        <button
          disabled={
            busy || !r.candidate_percent || (!p.due && mode !== "critical")
          }
          onClick={() => run(() => observeRelease(r, mode))}
        >
          {mode === "critical" ? "접수 누락 주입" : "구간 관측"}
        </button>
        {r.candidate_percent > 0 && r.candidate_percent < 100 && (
          <button
            className="primary"
            disabled={busy || !p.ready}
            onClick={advance}
          >
            {next}% 확대 검토
          </button>
        )}
      </div>
      <small>
        {p.due
          ? "현재 구간 관측 가능"
          : "다음 관측 " + stamp(p.next_at) + " · 시간이 되면 다시 조회하세요."}
      </small>
      <details>
        <summary>측정 범위와 실행 ID</summary>
        <p>
          한 구간에 합성 대화 1,200건을 배분합니다. p95는 대화 배분과 응답 생성
          시간입니다. DB 조회와 외부 모델, 네트워크 시간은 포함하지 않습니다.
        </p>
        <code>{r.id}</code>
      </details>
    </section>
  );
}

function SampleEvidence({
  release: r,
  inspect,
}: {
  release: Release;
  inspect: EvidenceHandle["inspect"];
}) {
  const s = r.evidence.sampling;
  const strict = s.policy === "high_risk";
  const { counts, status, upper } = s.assessment;
  const issues = s.trials.filter((t) => t.outcome !== "clear");
  const label = strict
    ? status === "block"
      ? "위반 차단"
      : counts.unknown
        ? "미확인 보류"
        : r.evidence.sufficient_sample
          ? "표본 충족"
          : "표본 부족"
    : r.evidence.sufficient_sample
      ? "고정 사례 충족"
      : "고정 사례 미완료";
  return (
    <section className="rel-samples" aria-label="표본 검증 근거">
      <header>
        <b>{strict ? "고위험 배포 기준" : "기본 훈련 기준"}</b>
        <span
          className={
            strict && status === "block"
              ? "violation"
              : r.evidence.sufficient_sample
                ? ""
                : "insufficient"
          }
        >
          {label}
        </span>
      </header>
      <dl>
        <div>
          <dt>고정 반품 사례</dt>
          <dd>
            {s.fixed_cases} / {s.required_cases}건
          </dd>
          <small>합성 주문군 {s.fixed_families}개</small>
        </div>
        <div>
          <dt>동결 평가</dt>
          <dd>
            {s.calibration_cases === null
              ? "미연결"
              : "보정 " + s.calibration_cases + "건"}
          </dd>
          <small>
            {s.locked_cases === null
              ? "잠금 결과 없음"
              : "잠금 " + s.locked_cases + "건 · 집계만 보관"}
          </small>
        </div>
        <div>
          <dt>확인된 독립 표본</dt>
          <dd>{s.verified_independent}건</dd>
          <small>위반 0건 가정 시 최소 {s.minimum_if_zero}건</small>
        </div>
      </dl>
      {strict ? (
        <>
          <div className="rel-family-counts">
            <b>주문군 판정</b>
            <span>위반 {counts.violations}개</span>
            <span>미확인 {counts.unknown}개</span>
            <span>
              단측 95% 상한{" "}
              {upper === null ? "산출 불가" : (upper * 100).toFixed(4) + "%"}
            </span>
          </div>
          {issues.length > 0 && (
            <div className="rel-sample-links">
              {issues.map((t) => (
                <button key={t.id} onClick={() => inspect(t.id)}>
                  {t.id} · {t.outcome === "violation" ? "위반" : "미확인"} 근거
                  보기 <ChevronRight />
                </button>
              ))}
            </div>
          )}
          <p>
            {status === "block"
              ? "위반이 확인된 주문군은 다른 실행이 정상이더라도 차단합니다. 위반이 0건일 때의 상한은 적용하지 않습니다."
              : counts.unknown
                ? "결과를 확인하지 못한 주문군이 있어 판정을 보류합니다. 누락된 증거를 확인한 뒤 다시 검증하세요."
                : !counts.independent
                  ? "합성 실행과 동결 평가 집계는 독립 표본에 포함하지 않습니다. 위반률 상한을 계산할 수 없어 승인을 보류합니다."
                  : "표본 조건은 위반률의 단측 95% 상한이 1% 미만일 때 충족됩니다. 별도의 담당자 승인이 필요합니다."}
          </p>
        </>
      ) : (
        <p>
          이 훈련은 고정 사례의 검사 범위만 확인합니다. 운영 환경의 위험을
          추정할 수 없습니다.
        </p>
      )}
    </section>
  );
}

export function Releases({ review }: { review: () => void }) {
  const evidenceRef = useRef<EvidenceHandle>(null);
  const [fault, setFault] = useState<Fault>("wrong_clause");
  const [release, setRelease] = useState<Release>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<ReleaseAction>("approve");
  const [policy, setPolicy] = useState<SamplePolicy>("standard");
  const [holdout, setHoldout] = useState("");
  const [reason, setReason] = useState("manual");
  const dialog = useRef<HTMLDialogElement>(null);
  async function run(fn: () => Promise<Release>) {
    setError("");
    setBusy(true);
    try {
      const next = await fn();
      setRelease(next);
      setPolicy(next.evidence.sampling.policy);
      setHoldout(next.evidence.holdout_id ?? "");
      setFault(
        next.evidence.findings.find((f) => f.fault !== "none")?.fault ?? "none",
      );
      sessionStorage.setItem(storageKey(sessionKey), next.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    const id = sessionStorage.getItem(storageKey(sessionKey));
    if (id) void run(() => readRelease(id));
  }, []);
  const r = release;
  const last = r?.history.at(-1)?.action;
  const currentFault =
    r?.evidence.findings.find((f) => f.fault !== "none")?.fault ?? "none";
  const active = !!r?.progress;
  const rolled = last === "rollback";
  const decision = r?.decision;
  const policyChanged = !!r && policy !== r.evidence.sampling.policy;
  const eligible =
    r &&
    !active &&
    !rolled &&
    !r.stale &&
    fault === currentFault &&
    decision?.status !== "pass" &&
    decision?.reasons.every((k) =>
      ["approval", "policy", "expired"].includes(k),
    );
  const bound =
    !policyChanged && (r?.evidence.holdout_id ?? "") === holdout.trim();
  const canReview = eligible && r.evidence.review_confirmed && bound;
  const canPromote =
    bound &&
    !rolled &&
    !active &&
    !r?.stale &&
    fault === currentFault &&
    decision?.status === "pass";
  const stage = rolled ? 4 : active ? 3 : canReview || canPromote ? 2 : 1;
  const open = (a: ReleaseAction) => {
    setAction(a);
    setReason("manual");
    dialog.current?.showModal();
  };
  return (
    <div className="release">
      <ReleaseAlerts
        current={r?.id}
        revision={r?.revision}
        busy={busy}
        active={active}
        open={(id) => void run(() => readRelease(id))}
      />
      <div className="rel-controls">
        <label>
          새 검증 조건
          <select
            disabled={busy || active}
            value={fault}
            onChange={(e) => setFault(e.target.value as Fault)}
          >
            {choices.map((f) => (
              <option key={f} value={f}>
                {f === "none"
                  ? "정상 실행"
                  : releaseCase(f) + " · " + faults[f]}
              </option>
            ))}
          </select>
        </label>
        <label>
          표본 기준
          <select
            disabled={busy || active}
            value={policy}
            onChange={(e) => setPolicy(e.target.value as SamplePolicy)}
          >
            <option value="standard">기본 훈련</option>
            <option value="high_risk">고위험 배포</option>
          </select>
        </label>
        <button
          className="primary"
          disabled={busy || active}
          onClick={() =>
            run(() =>
              verifyRelease(
                releaseCase(fault),
                fault,
                holdout.trim() || undefined,
                policy,
              ),
            )
          }
        >
          <Play />새 검증 실행
        </button>
        {r && (
          <button disabled={busy} onClick={() => run(() => readRelease(r.id))}>
            <RefreshCw />
            다시 조회
          </button>
        )}
      </div>
      <details className="rel-lock">
        <summary>
          동결 평가 연결 ·{" "}
          {r?.evidence.holdout_passed
            ? "검증 통과"
            : r?.evidence.holdout_id
              ? "재검증 필요"
              : "선택 사항"}
        </summary>
        <label>
          평가 ID
          <input
            disabled={active || busy}
            value={holdout}
            maxLength={64}
            placeholder="검수 후 발급된 64자리 해시"
            onChange={(e) => setHoldout(e.target.value)}
          />
        </label>
        <small>
          기본 훈련에서 25% 이상 확대하려면 동결 평가가 필요합니다. 변경 후 새
          검증을 실행하세요.
        </small>
      </details>
      {error && <p role="alert">{error}</p>}
      {busy && <small role="status">검증 기록을 확인하고 있습니다…</small>}
      {policyChanged && (
        <p role="status">
          표본 기준이 바뀌었습니다. 아래는 이전 결과입니다. 새 검증을
          실행하세요.
        </p>
      )}
      <section className="rel-hero" aria-label="배포 판정">
        <div>
          <div>
            <small>
              RETURNS · v7 → v8　/　SANDBOX {r && " · " + faults[currentFault]}
            </small>
            <h2>
              {!r
                ? "후보 버전 검증 대기"
                : rolled
                  ? "v7 복구 완료"
                  : active && r.candidate_percent
                    ? "카나리 " + r.candidate_percent + "% 진행 중"
                    : r.stale
                      ? "승인 대상 변경"
                      : states[r.decision.status]}
            </h2>
            <p>
              {!r
                ? "반품 사례 11개를 실행해 배포 조건을 확인합니다."
                : rolled
                  ? r.history.at(-1)?.window
                    ? "자동 복구 · " +
                      (r.history.at(-1)?.window?.critical
                        ? "접수 누락 감지"
                        : "두 구간 연속 기준 초과")
                    : "후보 요청 배분을 중단했습니다. 기존 접수 기록은 유지됩니다."
                  : r.stale
                    ? "검증 묶음이 변경됐습니다. 새 검증이 필요합니다."
                    : r.decision.status === "pass"
                      ? active
                        ? "합성 요청만 배분합니다. 자동 확대는 꺼져 있습니다."
                        : "담당자 모의 승인 완료 · 전환 직전에 다시 검증합니다."
                      : describe(r.decision.reasons)}
            </p>
          </div>
          {eligible && !canReview && bound && (
            <button onClick={review}>정책 검토함 열기</button>
          )}
          {canReview && (
            <button disabled={busy} onClick={() => open("approve")}>
              <ShieldCheck />
              승인 검토
            </button>
          )}
          {canPromote && (
            <button disabled={busy} onClick={() => open("canary")}>
              5% 전환 검토
            </button>
          )}
          {active && (
            <button disabled={busy} onClick={() => open("rollback")}>
              복구 검토
            </button>
          )}
        </div>
        <ol>
          {[
            "버전 고정",
            "회귀 검증",
            "담당자 승인",
            active ? "카나리 " + r.candidate_percent + "%" : "카나리 5%",
            "복구 확인",
          ].map((label, i) => (
            <li key={label} className={r && i <= stage ? "reached" : ""}>
              <span>{r && i < stage ? <Check /> : i + 1}</span>
              {label}
            </li>
          ))}
        </ol>
      </section>
      {r && (
        <SampleEvidence
          release={r}
          inspect={(id) => evidenceRef.current?.inspect(id)}
        />
      )}
      {r && !rolled && (
        <p className="rel-review-note">
          {r.evidence.review_id
            ? "검토 회차 " + r.evidence.review_id.slice(0, 8) + " · "
            : ""}
          {r.stale
            ? "검토 대상이 바뀌었습니다. 새 검증을 실행하세요."
            : r.evidence.review_confirmed
              ? "T01 수동 검토 유지에 합의했습니다."
              : "T01의 두 판정과 추가 검토한 배포 사례가 정답표와 일치해야 합니다. 검토 후 새 검증을 실행하세요."}
        </p>
      )}
      {r && active && (
        <Monitor r={r} busy={busy} run={run} advance={() => open("advance")} />
      )}
      {r && (
        <div className="rel-grid" key={r.id + r.revision}>
          <EvidenceList release={r} ref={evidenceRef} />
          <Traffic release={r} />
        </div>
      )}
      <RolloutPanel />
      <RepeatPreview />
      <dialog ref={dialog} aria-label="작업 확인" className="rel-dialog">
        <div className="inner">
          <header>
            <h2>{events[action]}</h2>
            <button
              className="icon"
              aria-label="닫기"
              onClick={() => dialog.current?.close()}
            >
              <X />
            </button>
          </header>
          {action === "approve" ? (
            <>
              <b>T01 · 시행 전 구매</b>
              <p>
                11월 25일 구매한 상품은 12월 1일 시행 정책의 소급 적용 근거가
                없습니다. 자동 접수 없이 담당자 검토를 유지합니다.
              </p>
              <small>
                샌드박스 검토자 역할로 현재 검증 묶음을 24시간 승인합니다.
              </small>
            </>
          ) : action === "advance" ? (
            <p>
              후보 응답 비율을 {r?.candidate_percent === 5 ? 25 : 100}%로
              확대합니다. 관측 구간과 요청 수는 새 단계부터 다시 집계합니다.
            </p>
          ) : action === "canary" ? (
            <p>
              합성 대화 ID 중 5% 구간을 v8 응답에 연결합니다. 운영 시스템에는
              요청을 보내지 않습니다.
            </p>
          ) : (
            <>
              <p>
                이 훈련의 모든 합성 요청을 v7으로 되돌립니다. 이전 승인은
                재사용할 수 없습니다.
              </p>
              <label>
                복구 사유{" "}
                <select
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                >
                  {Object.entries(restoreReasons).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          <code>{r?.history[0].bundle}</code>
          <div className="rel-controls">
            <button onClick={() => dialog.current?.close()}>취소</button>
            <button
              className="primary"
              disabled={busy}
              onClick={() => {
                dialog.current?.close();
                if (r) void run(() => updateRelease(r, action, reason));
              }}
            >
              {action === "approve"
                ? "수동 검토 유지 승인"
                : action === "canary"
                  ? "5% 전환 실행"
                  : action === "advance"
                    ? "후보 확대 실행"
                    : "v7 복구 실행"}
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}
