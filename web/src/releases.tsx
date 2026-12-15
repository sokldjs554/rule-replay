import { useEffect, useRef, useState } from "react";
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
  updateRelease,
  probeRelease,
  rescore,
  type Fault,
  type Release,
  type ReleaseAction,
  type Replay,
} from "./api";
import "./releases.css";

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
  approve: "담당자 모의 승인",
  canary: "카나리 5% 전환",
  rollback: "v7 복구",
};
const restoreReasons: Record<string, string> = {
  manual: "훈련 종료",
  incident: "이상 감지",
  telemetry_gap: "관측 중단",
};
const choices: Fault[] = [
  "wrong_clause",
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

function EvidenceList({ release: r }: { release: Release }) {
  const [expanded, select] = useState("");
  const [data, setData] = useState<Replay>();
  const [error, setError] = useState(false);
  const [history, showHistory] = useState(false);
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
              <b>{events[e.action]}</b>{" "}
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
                  onClick={() => {
                    setError(false);
                    setData(undefined);
                    select(open ? "" : f.replay_id);
                  }}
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

export function Releases({ review }: { review: () => void }) {
  const [fault, setFault] = useState<Fault>("wrong_clause");
  const [release, setRelease] = useState<Release>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<ReleaseAction>("approve");
  const [reason, setReason] = useState("manual");
  const dialog = useRef<HTMLDialogElement>(null);
  async function run(fn: () => Promise<Release>) {
    setError("");
    setBusy(true);
    try {
      const next = await fn();
      setRelease(next);
      setFault(
        next.evidence.findings.find((f) => f.fault !== "none")?.fault ?? "none",
      );
      sessionStorage.setItem(sessionKey, next.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    const id = sessionStorage.getItem(sessionKey);
    if (id) void run(() => readRelease(id));
  }, []);
  const r = release;
  const last = r?.history.at(-1)?.action;
  const currentFault =
    r?.evidence.findings.find((f) => f.fault !== "none")?.fault ?? "none";
  const active = last === "canary";
  const rolled = last === "rollback";
  const decision = r?.decision;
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
  const canReview = eligible && r.evidence.review_confirmed;
  const canPromote =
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
                  : (f === "wrong_clause" ? "F72" : "R10") + " · " + faults[f]}
              </option>
            ))}
          </select>
        </label>
        <button
          className="primary"
          disabled={busy || active}
          onClick={() =>
            run(() =>
              verifyRelease(fault === "wrong_clause" ? "F72" : "R10", fault),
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
      {error && <p role="alert">{error}</p>}
      {busy && <small role="status">검증 기록을 확인하고 있습니다…</small>}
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
                    ? "카나리 5% 진행 중"
                    : r.stale
                      ? "승인 대상 변경"
                      : states[r.decision.status]}
            </h2>
            <p>
              {!r
                ? "반품 사례 11개를 실행해 배포 조건을 확인합니다."
                : rolled
                  ? "후보 요청 배분을 중단했습니다. 기존 접수 기록은 유지됩니다."
                  : r.stale
                    ? "검증 묶음이 변경됐습니다. 새 검증이 필요합니다."
                    : r.decision.status === "pass"
                      ? active
                        ? "합성 요청만 배분합니다. 자동 확대는 꺼져 있습니다."
                        : "담당자 모의 승인 완료 · 전환 직전에 다시 검증합니다."
                      : describe(r.decision.reasons)}
            </p>
          </div>
          {eligible && !canReview && (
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
            "카나리 5%",
            "복구 확인",
          ].map((label, i) => (
            <li key={label} className={r && i <= stage ? "reached" : ""}>
              <span>{r && i < stage ? <Check /> : i + 1}</span>
              {label}
            </li>
          ))}
        </ol>
      </section>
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
      {r && (
        <div className="rel-grid" key={r.id + r.revision}>
          <EvidenceList release={r} />
          <Traffic release={r} />
        </div>
      )}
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
                  : "v7 복구 실행"}
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}
