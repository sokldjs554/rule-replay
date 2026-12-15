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
type Scenario = {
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
async function request<T>(path: string, init?: RequestInit): Promise<T> {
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
  wrong_clause: "신선식품 조항 누락",
  missing: "접수 누락",
  duplicate: "중복 접수",
  unavailable: "저장 증거 미확인",
  refund: "금지된 자동 환불",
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
export type Replay = {
  id: string;
  record: {
    before: Arm;
    after: Arm;
    request: { case_id: string; fault: Fault };
    oracle_revision: string;
  };
  comparator: string;
  before_diff: StateDiff;
  after_diff: StateDiff;
};
export const runReplay = (case_id: string, fault: Fault) =>
  request<Replay>("/v1/state-replays", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ case_id, fault }),
  });
export const rescore = (id: string) =>
  request<Replay>("/v1/state-replays/" + id);
