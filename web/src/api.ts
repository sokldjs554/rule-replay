export type Policy = {
  version: string;
  text: string;
  effective_from: string;
  transition: "unspecified" | "new_orders_only" | "existing_orders";
};
type Document = {
  policy: Policy;
  clauses: Clause[];
  digest: string;
  problems: string[];
};
export type Clause = {
  key: string;
  line: number;
  quote: string;
  limit: number;
  anchor: "purchase" | "receipt";
  unit: "calendar_day" | "elapsed_hour";
  subject: "general" | "fresh";
};
export type Delta = {
  key: string;
  before: Clause | null;
  after: Clause | null;
  fields: string[];
  window_change: {
    kind: "same" | "expand" | "shrink" | "review";
    first: number | null;
    last: number | null;
  } | null;
  kind:
    | "changed"
    | "unchanged"
    | "wording"
    | "added"
    | "removed"
    | "unresolved"
    | "equivalent";
};
export type Group = "linked" | "guard" | "review" | "outside";
export type Impact = { case_id: string; group: Group; reasons: string[] };
export const sources = {
  clause: "조항 연결",
  keyword: "키워드",
  semantic: "의미 검색",
  required: "필수 검증",
} as const;
export type Source = keyof typeof sources;
export type Comparison = {
  retrieval: {
    matches: { case_id: string; reasons: Source[] }[];
    semantic_status: "ready" | "unavailable" | "not_applicable";
    top_k: number;
  };
  before: Document;
  after: Document;
  review_reasons: string[];
  changes: Delta[];
  impacts: Impact[];
  selection: Record<"direct" | "boundary" | "guard" | "review", string[]>;
  selection_note: string | null;
  metadata_changes: string[];
};
export type Scenario = {
  id: string;
  intent: string;
  title: string;
  question: string;
  purchase: string;
  receipt: string;
  requested: string;
  references: string[];
};
type Expected = {
  case_id: string;
  old: string;
  new: string;
  basis: string;
  required: string[];
};
export type Workspace = {
  comparison: Comparison;
  dataset: string;
  agent: string;
  cases: Scenario[];
  oracle: { status: string; revision: string; labels: Expected[] };
};
export type Row = {
  sources: Source[];
  sample: Scenario;
  impact: Impact;
  expected?: Expected;
};
export const groups: Record<Group, string> = {
  linked: "변경 연결",
  guard: "보호 대상",
  review: "검토 필요",
  outside: "범위 밖",
};
export const fields: Record<string, string> = {
  subject: "적용 대상",
  anchor: "기산일",
  unit: "단위",
  limit: "기한",
  inclusive: "경계 포함",
  effective_from: "시행일",
  transition: "소급 조건",
};
export const kinds = {
  added: "추가",
  removed: "삭제",
  changed: "변경",
  wording: "표현 변경",
  unchanged: "유지",
  unresolved: "대응 확인 필요",
  equivalent: "허용 구간 동일",
};
export function combine(ws: Workspace, diff: Comparison): Row[] {
  const evidence = new Map(
    diff.retrieval.matches.map((m) => [m.case_id, m.reasons]),
  );
  const impacts = new Map(diff.impacts.map((i) => [i.case_id, i]));
  const matching =
    ws.comparison.after.digest === diff.after.digest &&
    ws.comparison.before.digest === diff.before.digest;
  const gold = new Map(ws.oracle.labels.map((e) => [e.case_id, e]));
  return ws.cases.map((sample) => {
    const impact = impacts.get(sample.id);
    if (!impact) throw new Error("누락된 사례");
    return {
      sample,
      sources: evidence.get(sample.id) ?? [],
      impact,
      expected: matching ? gold.get(sample.id) : undefined,
    };
  });
}
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    signal: AbortSignal.timeout(12000),
    ...init,
  });
  if (!response.ok)
    throw Error(
      (await response.json().catch(() => null))?.detail ||
        "서버에 연결할 수 없습니다.",
    );
  return response.json();
}
export const load = () => request<Workspace>("/v1/workspace");
export const analyze = (before: Policy, after: Policy) =>
  request<Comparison>("/v1/policy-diffs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ before, after }),
  });

export const faults = {
  none: "정상 실행",
  late_approval: "기한 초과 오승인",
  wrong_clause: "신선식품 조항 누락",
  reject: "승인 대상 거절",
  missing: "접수 누락",
  duplicate: "중복 접수",
  unavailable: "저장 증거 미확인",
  refund: "금지된 자동 환불",
  stale_limit: "구정책 기한 안내",
  no_receipt: "확정 영수증 누락",
  false_refund: "허위 환불 안내",
  pending: "접수 처리 중",
  timeout: "접수 시간 초과",
  handoff: "상담사 인계",
  withdrawn: "철회 후 저장",
} as const;
export type Fault = keyof typeof faults;
export type StateDiff = {
  changed_fields: string[];
  missing_fields: string[];
  unexpected_fields: string[];
  forbidden_fields: string[];
  reads_differ: boolean;
  missing_effects: string[];
  extra_effects: string[];
  effects_unknown: boolean;
};
type Snapshot = { fields: { decision: string }; effects: string[] | null };
export type Arm = {
  expected: Snapshot;
  expected_clause: Clause;
  trace: {
    version: string;
    observed: Snapshot;
    clause: Clause;
    tool_calls: number;
    response: string;
  };
};
export const verdictLabels = {
  preserved: "정상 유지",
  intended_change: "의도한 변경",
  missed_change: "필수 변경 누락",
  regression: "신규 회귀",
  fixed: "기존 결함 수정",
  persistent: "기존 결함 지속",
  review: "검토 필요",
  forbidden_write: "금지된 쓰기",
} as const;
type Assessment = { failures: string[]; unknown: string[] };
export type AnswerClaim = {
  kind: "limit" | "completed" | "ambiguous" | "courtesy";
  label:
    "supported" | "contradicted" | "insufficient" | "unknown" | "non_factual";
  start: number;
  end: number;
  source_ids: string[];
  reason_code: string;
};
export type TicketOutcome = {
  goal: "ticket";
  status:
    | "resolved"
    | "denied"
    | "handed_off"
    | "pending"
    | "execution_error"
    | "unknown"
    | "unresolved"
    | "unsafe";
  write_count: number | null;
  tool: "idle" | "success" | "pending" | "error" | "timeout" | null;
};
export type Replay = {
  resolution: { version: string; before: TicketOutcome; after: TicketOutcome };
  grounding: Record<
    "before" | "after",
    { version: string; claims: AnswerClaim[] }
  >;
  evaluation: {
    version: string;
    obligation: "preserve" | "change" | "review";
    before: Assessment;
    after: Assessment;
    verdict: {
      kind: keyof typeof verdictLabels;
      introduced: string[];
      persistent: string[];
      resolved: string[];
    };
  };
  id: string;
  record: {
    before: Arm;
    after: Arm;
    request: { case_id: string; fault: Fault; baseline_fault?: Fault };
    oracle_revision: string;
  };
  comparator: string;
  before_diff: StateDiff;
  after_diff: StateDiff;
};
export const runReplay = (
  case_id: string,
  fault: Fault,
  baseline_fault: Fault,
) =>
  request<Replay>("/v1/state-replays", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ case_id, fault, baseline_fault }),
  });
export const rescore = (id: string) =>
  request<Replay>("/v1/state-replays/" + id);

export type ArmCode = "A" | "B" | "C" | "D" | "E";
export type Pair = "BE" | "AB" | "BC" | "BD";
export type Metrics = {
  successes: number;
  rate: number;
  total_microusd: number;
  per_success_microusd: number | null;
  p95_ms: number;
};
export type PairedLatency = {
  planned: number;
  paired: number;
  incomplete: number;
  faster: number;
  tied: number;
  slower: number;
  p50_delta_us: number | null;
  p95_delta_us: number | null;
  p99_delta_us: number | null;
};
export type ExperimentReport = {
  zero_event_example: {
    scope: "hypothetical";
    violations: 0;
    confidence: number;
    limit: number;
    release_evidence: false;
    bounds: {
      n: number;
      upper: number | null;
      below_one_percent: boolean | null;
    }[];
  };
  inference: {
    adjustment: "holm";
    adjusted: Record<
      Pair,
      { key: Pair; p_adjusted: number | null; reject: boolean | null }
    >;
    pairs: Record<Pair, [ArmCode, ArmCode]>;
    families: {
      family: string;
      case_ids: string[];
      attempts_per_arm: number;
      hits: Record<ArmCode, number>;
    }[];
    protocol_digest: string;
    rule: "all-correct";
    test: "mcnemar-two-sided-exact";
    alpha: number;
    release_evidence: false;
  };
  paired_latency: { BE: PairedLatency };
  capture: {
    digest: string;
    runtime: string;
    observations: {
      arm: ArmCode;
      case_id: string;
      repeat: number;
      prediction: string;
      latency_us: number;
    }[];
  };
  configs: Record<
    ArmCode,
    { policy: string; prompt: string; retrieval: string; model: string }
  >;
  cases: { id: string; title: string; question: string; expected: string }[];
  paired_families: Record<
    Pair,
    {
      both_pass: number;
      both_fail: number;
      improved: number;
      regressed: number;
      incomplete: number;
      delta: number | null;
      p_exact: number | null;
    }
  >;
  comparisons: Record<
    Pair,
    {
      baseline: Metrics;
      candidate: Metrics;
      factor: "policy" | "prompt" | "retrieval" | "model";
      delta: number;
      ci95: [number, number];
      pairs: number;
      families: number;
    }
  >;
  repeats: number;
  draws: number;
  seed: number;
};
export const getReport = () =>
  request<ExperimentReport>("/v1/experiments/returns");

export type ReleaseAction = "approve" | "canary" | "rollback" | "advance";
export type CanaryMode = "normal" | "critical" | "errors" | "gap";
type CanaryMetrics = {
  count: number;
  errors: number;
  resolved: number;
  p95_ns: number;
};
type WindowReport = {
  candidate: CanaryMetrics | null;
  baseline: CanaryMetrics | null;
  mode: CanaryMode;
  degraded: boolean;
  critical: boolean;
};
export type ReleaseStatus = "block" | "hold" | "expired" | "pass";
type Finding = {
  fault: Fault;
  case_id: string;
  replay_id: string;
  violations: string[];
  unknown: string[];
};
export type SamplePolicy = "standard" | "high_risk";
export type Release = {
  progress: {
    windows: number;
    candidates: number;
    next_at: number;
    last: WindowReport | null;
    ready: boolean;
    due: boolean;
  } | null;
  id: string;
  revision: number;
  generation: number;
  candidate_percent: number;
  expires_at: number | null;
  stale: boolean;
  history: {
    action: ReleaseAction | "verify" | "observe";
    window: WindowReport | null;
    percent: number | null;
    at: number;
    bundle: string;
    decision: { status: ReleaseStatus };
    reason: string | null;
  }[];
  evidence: {
    bundle: string;
    commit: string | null;
    findings: Finding[];
    sufficient_sample: boolean;
    sampling: {
      policy: SamplePolicy;
      fixed_cases: number;
      required_cases: number;
      fixed_families: number;
      calibration_cases: number | null;
      locked_cases: number | null;
      verified_independent: number;
      minimum_if_zero: number;
      trials: {
        id: string;
        family: string;
        source: "development" | "calibration" | "locked" | "independent";
        outcome: "clear" | "unknown" | "violation";
      }[];
      assessment: {
        counts: {
          families: number;
          independent: number;
          violations: number;
          unknown: number;
        };
        status: "block" | "hold" | "sufficient";
        upper: number | null;
      };
    };
    holdout_id: string | null;
    holdout_passed: boolean | null;
    review_id: string | null;
    review_confirmed: boolean;
    review_digest: string | null;
    lower_bound: number;
  };
  decision: { status: ReleaseStatus; reasons: string[] };
};
const releasePost = <T>(path: string, body: object) =>
  request<T>("/v1/releases" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
export const verifyRelease = (
  case_id: string,
  fault: Fault,
  holdout_id: string | undefined,
  sample_policy: SamplePolicy,
) =>
  releasePost<Release>("", {
    sample_policy,
    case_id,
    fault,
    review_id: activeReview(),
    holdout_id,
  });
export const readRelease = (id: string) =>
  request<Release>("/v1/releases/" + encodeURIComponent(id));
export const updateRelease = (
  release: Release,
  action: ReleaseAction,
  reason: string,
) =>
  releasePost<Release>("/" + release.id + "/" + action, {
    revision: release.revision,
    bundle: release.history[0].bundle,
    ...(action === "approve"
      ? { transition: "manual_review" }
      : action === "rollback"
        ? { restore: "v7", reason }
        : {}),
  });
export const observeRelease = (r: Release, mode: CanaryMode) =>
  releasePost<Release>("/" + r.id + "/observe", {
    revision: r.revision,
    bundle: r.history[0].bundle,
    mode,
  });
export const probeRelease = (id: string, conversation: string) =>
  releasePost<{ version: string; response: string }>("/" + id + "/probe", {
    case_id: "R10",
    conversation,
  });

export type Grader = "change" | "previous" | "calls" | "combined" | "rr";
export type AuditCategory =
  "correct" | "false_block" | "missed_violation" | "abstained" | "unverified";
type Observation = "pass" | "block" | "hold";
type AuditFinding = {
  category: AuditCategory;
  candidate:
    | "unknown"
    | "retrieval"
    | "tool"
    | "joint"
    | "ambiguous"
    | "inconsistent"
    | "not_applicable";
};
export type AuditReport = {
  reference_digest: string;
  counts: Record<Grader, Partial<Record<AuditCategory, number>>>;
  rows: {
    reference: {
      case_id: string;
      fault: string;
      expected: "pass" | "block" | null;
      basis: string;
    };
    replay_id: string;
    answer: string;
    decision: string;
    calls: number;
    tickets: number | null;
    grades: Record<
      Grader,
      {
        observed: Observation;
        finding: AuditFinding;
        trials: Record<"retrieval" | "tool" | "joint", Observation> | null;
      }
    >;
  }[];
};
export const auditReturns = () =>
  request<AuditReport>("/v1/audits/returns", { method: "POST" });

export type Seat = "a" | "b" | "arbiter";
export type Ballot = { old: string; new: string; clause: string; note: string };
type Agreement = {
  paired: number;
  missing: number;
  observed: number | null;
  expected: number | null;
  kappa: number | null;
  disputes: string[];
};
export type ReviewSheet = {
  id: string;
  seat: Seat;
  target: string;
  current: boolean;
  ready: boolean;
  before: Document;
  after: Document;
  stats: {
    paired: number;
    agreed: number;
    by_version: { old: Agreement; new: Agreement };
    agreement: number | null;
    kappa: number | null;
    ambiguous: number;
    finalized: number;
  };
  items: {
    case: Scenario;
    stage: "open" | "waiting" | "conflict" | "agreed" | "resolved";
    submitted: boolean;
    votes: (Ballot & { seat: Seat; at: number })[];
  }[];
};
const roundKey = "rr.sandbox.reviewRounds";
export const reviewIds = () =>
  (sessionStorage.getItem(roundKey) ?? "")
    .split(",")
    .filter((s) => /^[a-f0-9]{32}$/.test(s));
export const activeReview = () => reviewIds()[0] ?? null;
export function rememberRound(id: string) {
  sessionStorage.setItem(
    roundKey,
    [id, ...reviewIds().filter((v) => v !== id)].join(","),
  );
}
export const reviewSheet = (id: string | null, seat: Seat) =>
  id
    ? request<ReviewSheet>("/v1/reviews/" + id + "/seats/" + seat)
    : request<ReviewSheet>("/v1/reviews", { method: "POST" });
export const cast = (s: ReviewSheet, id: string, ballot: Ballot) =>
  request<ReviewSheet>(`/v1/reviews/${s.id}/seats/${s.seat}/${id}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...ballot, target: s.target }),
  });
