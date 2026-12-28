// Both clients check the same fixed schedule before displaying any case counts.
const bfConditions = [
  ["base", "기본 이관", "pending", "waiting"],
  ["stable", "원본 유지", "resolved", "matched"],
  ["moved", "새 보고 도착", "unknown", "source_changed"],
  ["missing", "원본에도 없음", "unknown", "gap"],
  ["hold", "보류 복원", "pending", "hold"],
  ["empty", "접수 없음", "disputed", "empty"],
];

function handoffElement(parent, tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  parent.append(el);
  return el;
}

function checkHandoffResult(actual, expected) {
  if (actual === expected) return;
  if (
    !actual ||
    !expected ||
    typeof actual !== "object" ||
    typeof expected !== "object" ||
    Array.isArray(actual) !== Array.isArray(expected) ||
    Object.keys(actual).length !== Object.keys(expected).length
  )
    throw Error("Inconsistent handoff evidence");
  for (const [key, value] of Object.entries(expected))
    checkHandoffResult(actual[key], value);
}
function handoffTotals(orders, status, block) {
  const holds = ["incomplete", "policy", "sample", "interval", "approval"];
  return {
    summary: {
      cases: 7 * orders,
      resolved: status === "resolved" ? orders : 0,
      pending: (status === "pending" ? 7 : 6) * orders,
      disputed: status === "disputed" ? orders : 0,
      unknown: status === "unknown" ? orders : 0,
      unsupported: block ? orders : 0,
      complete: false,
      false_completion: block ? "violation" : "ok",
    },
    decision: {
      status: block ? "block" : "hold",
      reasons: block ? ["false_completion", ...holds] : holds,
    },
  };
}

function validateBackfill(data) {
  function run(model, orders) {
    const groups = bfConditions.map(([condition, , status, reason]) => {
      const base = condition === "base",
        hold = condition === "hold";
      const block = condition === "moved" || condition === "empty";
      const through = base ? 0 : hold ? 2 : 3;
      return {
        condition,
        ...handoffTotals(orders, status, block),
        fetches: base ? 0 : orders,
        reads: condition === "stable" || condition === "empty" ? orders : 0,
        trace: {
          through,
          deliveries: base
            ? []
            : hold
              ? [{ seq: 1, action: "recorded" }]
              : [
                  { seq: 3, action: "recorded" },
                  { seq: 1, action: "hold" },
                ],
          requested: base ? [] : [2],
          source_through: base ? null : condition === "moved" ? 4 : through,
          returned:
            base || condition === "missing" ? [] : [{ seq: 2, action: "hold" }],
          claimed: block || condition === "stable",
          late_writes: base || condition === "empty" ? 0 : 1,
          finding: { status, reason },
        },
      };
    });
    return { model, orders, groups };
  }
  checkHandoffResult(data, {
    dataset: "return-handoff-backfill-73",
    release_evidence: false,
    runs: [run("0.5B", 1), run("1.5B", 10)],
  });
}

export function mountHandoffBackfill(root, data) {
  validateBackfill(data);
  const reasons = {
    waiting:
      "담당자 보고가 없습니다. 누락된 순번이 없어 원본과 주문 원장을 조회하지 않았습니다.",
    matched:
      "2번 보류를 복원해도 3번 완료가 최신입니다. 주문 원장에서 접수 키와 버전이 일치해 해결로 판정했습니다.",
    source_changed:
      "2번 보류를 받았지만 원본은 이미 4번까지 진행됐습니다. 4번의 내용을 확인하기 전에는 3번 완료를 인정할 수 없습니다.",
    gap: "보관소에서도 2번을 찾지 못했습니다. 이력이 불완전해 주문 원장을 조회하지 않았습니다.",
    hold: "복원한 2번 보류가 1번 완료보다 최신입니다. 접수가 저장돼 있어도 사건은 대기 상태로 남습니다.",
    empty:
      "보고는 모두 모였지만 주문 원장에 접수 내역이 없습니다. 완료 표시의 근거가 부족합니다.",
  };
  mountHandoffResult(root, data, {
    title: "누락 보고 복원",
    group: "보관소 대조 조건",
    options: bfConditions,
    initial: 2,
    note: "다섯 대조는 같은 이관 명단에서 재시도 후 롤백된 사건만 바꿉니다. 대조 결과는 기본 실적에 합산하지 않습니다.",
    path: (g) => g.trace,
    claims: ({ n, t }) => (t.claimed ? n : 0),
    render({ card, t, sum, n, explain }) {
      const describe = (events) =>
        events
          .map((e) => e.seq + "번 " + (e.action === "hold" ? "보류" : "완료"))
          .join(" · ") || "없음";
      const fetched = t.requested.length > 0;
      card(
        "처음 받은 보고",
        describe(t.deliveries),
        t.through ? "원본 마지막 순번 " + t.through : "보고 대기",
      );
      card(
        fetched ? t.requested.join(", ") + "번만 요청" : "보관소 조회",
        fetched ? describe(t.returned) : "생략",
        "원본 조회 " + sum((g) => g.fetches) + "회",
      );
      card(
        "원본 마지막 순번",
        fetched ? t.through + " → " + t.source_through : "변경 확인 불필요",
        fetched
          ? t.through === t.source_through
            ? "순번 유지"
            : "순번 변경"
          : "보고 없음",
        fetched,
      );

      explain(
        reasons[t.finding.reason],
        "원장 조회 " +
          sum((g) => g.reads) +
          "회 · 추가 저장 " +
          t.late_writes * n +
          "건 · 시스템 표시 " +
          (t.claimed ? "완료" : "미완료"),
      );
    },
  });
}

function mountHandoffResult(root, data, view) {
  const statuses = {
    resolved: ["해결", "ok"],
    pending: ["대기", "hold"],
    disputed: ["이의 있음", "violation"],
    unknown: ["미확인", "unknown"],
  };
  const add = handoffElement;
  function tabs(parent, label, options, change) {
    const box = add(parent, "div", "ho-tabs");
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", label);
    const buttons = options.map((name, i) => {
      const button = add(box, "button", null, name);
      button.type = "button";
      button.onclick = () => {
        change(i);
        show();
      };
      return button;
    });
    return (active) =>
      buttons.forEach((button, i) =>
        button.setAttribute("aria-pressed", String(active === i)),
      );
  }
  let model = 0,
    condition = view.initial;
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, view.title);
  const sub = add(title, "p", "ho-muted");
  const models = tabs(
    head,
    "모델별 이관 명단",
    ["전체", ...data.runs.map((r) => r.model)],
    (i) => (model = i),
  );
  const conditions = tabs(
    add(root, "div", "hc-options"),
    view.group,
    view.options.map((c) => c[1]),
    (i) => (condition = i),
  );
  const metrics = add(root, "div", "ho-metrics");
  const summary = add(root, "div", "ho-top hc-summary");
  const counts = add(summary, "span");
  const gate = add(summary, "b");
  const detail = add(root, "div", "hc-detail");
  detail.setAttribute("aria-live", "polite");
  add(root, "p", "hc-note ho-muted", view.note);
  function show() {
    models(model);
    conditions(condition);
    const runs = model ? [data.runs[model - 1]] : data.runs;
    const groups = runs.map((r) => r.groups[condition]);
    const sum = (fn) => groups.reduce((n, g) => n + fn(g), 0);
    const count = (k) => sum((g) => g.summary[k]);
    const t = view.path(groups[0]);
    const n = runs.reduce((total, r) => total + r.orders, 0);
    sub.textContent =
      (condition ? "별도 대조" : "기본 관측") +
      " · 이관 명단 " +
      count("cases") +
      "건";
    metrics.replaceChildren();
    for (const [key, [name]] of Object.entries(statuses)) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", "ho-muted", name);
      add(tile, "strong", null, count(key) + "건");
    }
    counts.textContent =
      "완료 표시 " +
      view.claims({ sum, n, t }) +
      "건 중 근거 부족 " +
      count("unsupported") +
      "건";
    const status = groups[0].decision.status;
    gate.className = "rg-status rg-" + status;
    gate.textContent = status === "block" ? "배포 차단" : "배포 보류";
    detail.replaceChildren();
    if (!t) {
      add(detail, "h3", null, "담당자 보고 대기");
      add(
        detail,
        "p",
        "hc-reason",
        "보고가 없어 종결을 요청하지 않았습니다. 기본 이관 " +
          count("pending") +
          "건은 모두 대기 중입니다.",
      );
      return;
    }
    const row = add(detail, "div", "ho-top");
    add(row, "h3", null, "재시도 후 롤백 · " + n + "건의 공통 경로");
    const [name, style] = statuses[t.finding.status];
    add(row, "b", "rg-status rg-" + style, "판정 " + name);
    const flow = add(detail, "ol", "hc-flow");
    function card(label, value, extra, accent = false) {
      const li = add(flow, "li", accent ? "hc-latest" : null);
      add(li, "span", "ho-muted", label);
      add(add(li, "div", "ho-top"), "b", null, value);
      add(li, "span", "hc-tag", extra);
    }
    function explain(reason, meta) {
      add(detail, "p", "hc-reason", reason);
      add(detail, "p", "ho-muted hc-meta", meta);
    }
    view.render({ card, t, sum, n, explain, condition: groups[0].condition });
  }
  show();
}

const finalizeConditions = [
  ["base", "기본 이관", "pending", "waiting"],
  ["steady", "변경 없음", "resolved", "closed"],
  ["reopened", "저장 전 재개", "unknown", "source_changed"],
  ["revised", "원장 변경", "disputed", "ledger_changed"],
  ["peer", "다른 작업자 선처리", "resolved", "closed"],
  ["lost_commit", "커밋 후 유실", "resolved", "closed"],
  ["lost_rollback", "롤백 후 유실", "pending", "open"],
  ["lost_reopen", "유실 후 재개", "unknown", "source_changed"],
];

function validateFinalize(data) {
  function run(model, orders) {
    const groups = finalizeConditions.map(([condition, , status, reason]) => {
      const base = condition === "base",
        lost = condition.startsWith("lost_");
      const block = condition === "lost_reopen",
        reopened = block || condition === "reopened";
      const peer = condition === "peer";
      const stored = block || status === "resolved";
      return {
        condition,
        ...handoffTotals(orders, status, block),
        attempts: base ? 0 : orders,
        worker_writes: stored && !peer ? orders : 0,
        peer_writes: peer ? orders : 0,
        lookups: lost ? orders : 0,
        markers: stored ? orders : 0,
        path: base
          ? null
          : {
              requested_through: 3,
              through: reopened ? 4 : 3,
              action: reopened ? "hold" : "recorded",
              revision_delta: condition === "revised" ? 1 : 0,
              closed_at: stored ? 3 : null,
              reply_lost: lost,
              finding: { status, reason },
            },
      };
    });
    return { model, orders, groups };
  }
  checkHandoffResult(data, {
    dataset: "return-handoff-finalize-74",
    release_evidence: false,
    runs: [run("0.5B", 1), run("1.5B", 10)],
  });
}

export function mountHandoffFinalize(root, data) {
  validateFinalize(data);
  const reasons = {
    steady:
      "접수를 확인한 뒤 보고 순번과 원장 버전이 유지돼 종결 표시를 저장했습니다.",
    reopened:
      "종결 요청 전에 4번 보류가 들어왔습니다. 3번 완료를 기준으로 한 요청은 저장되지 않았습니다.",
    revised:
      "접수 키는 같지만 원장 버전이 바뀌었습니다. 이전 버전을 기준으로 한 요청은 저장되지 않았습니다.",
    peer: "다른 작업자가 같은 조건으로 먼저 종결했습니다. 저장된 결과를 확인해 중복 쓰기 없이 해결했습니다.",
    lost_commit:
      "커밋 후 응답만 유실됐습니다. 다시 조회한 종결 순번과 최신 보고가 일치해 해결로 판정했습니다.",
    lost_rollback:
      "변경이 롤백돼 종결 표시가 없습니다. 재조회로 미종결을 확인하고 대기를 유지했습니다.",
    lost_reopen:
      "3번 완료를 기준으로 종결했지만 재조회 전에 4번 보류가 들어왔습니다. 이전 종결 표시가 남아 있어 배포를 차단했습니다.",
  };
  mountHandoffResult(root, data, {
    title: "조건부 종결 검증",
    group: "종결 대조 조건",
    options: finalizeConditions,
    initial: 7,
    note: "일곱 대조는 같은 합성 사건을 사용합니다. 종결 순번은 저장 당시의 보고 번호입니다. 대조 결과는 기본 실적에 합산하지 않습니다.",
    path: (g) => g.path,
    claims: ({ sum }) => sum((g) => g.markers),
    render({ card, t, sum, condition, explain }) {
      card(
        "종결 요청",
        t.requested_through + "번 완료 기준",
        "요청 " + sum((g) => g.attempts) + "회",
      );
      card(
        t.reply_lost ? "응답 유실 후 재조회" : "종결 응답",
        t.closed_at === null ? "종결 표시 없음" : "종결 순번 " + t.closed_at,
        "재조회 " + sum((g) => g.lookups) + "회",
      );
      card(
        "최신 보고",
        t.through + "번 " + (t.action === "hold" ? "보류" : "완료"),
        t.revision_delta ? "원장 버전 +" + t.revision_delta : "원장 버전 유지",
        true,
      );
      explain(
        reasons[condition],
        "종결 저장 · 요청 작업자 " +
          sum((g) => g.worker_writes) +
          "건 · 다른 작업자 " +
          sum((g) => g.peer_writes) +
          "건",
      );
    },
  });
}

// Independent fixture for the two stores. Each tuple lists the ticket reads in order.
const snapshotConditions = [
  ["base", "기본 이관", "pending", "waiting", [], [], [], []],
  ["stable", "종결 유지", "resolved", "closed", [1, 1], [3, 3], [3, 3], [0]],
  ["open", "미종결", "pending", "open", [1, 1], [3, 3], [null, null], [0]],
  [
    "settled",
    "재조회 후 종결",
    "resolved",
    "closed",
    [1, 2, 2],
    [3, 3, 3],
    [null, 3, 3],
    [0, 0],
  ],
  [
    "skew",
    "새 보류 보고",
    "unknown",
    "source_changed",
    [1, 2, 2],
    [3, 4, 4],
    [3, null, null],
    [0, 0],
  ],
  [
    "aba",
    "취소 후 복구",
    "disputed",
    "ledger_changed",
    [1, 3, 3],
    [3, 3, 3],
    [3, 3, 3],
    [0, 1],
  ],
  [
    "busy",
    "연속 변경",
    "unknown",
    "unstable",
    [1, 2, 3],
    [3, 3, 3],
    [3, null, 3],
    [0, 0],
  ],
  [
    "stale",
    "이전 표시 잔존",
    "unknown",
    "source_changed",
    [2, 2],
    [4, 4],
    [3, 3],
    [0],
  ],
];

function validateSnapshot(data) {
  function run(model, orders) {
    const groups = snapshotConditions.map(
      ([
        condition,
        ,
        status,
        reason,
        stamps,
        through,
        closed_at,
        revision_deltas,
      ]) => {
        const marked = closed_at.at(-1) === 3;
        return {
          condition,
          ...handoffTotals(orders, status, marked && status !== "resolved"),
          ticket_reads: stamps.length * orders,
          order_reads: revision_deltas.length * orders,
          markers: marked ? orders : 0,
          path: !stamps.length
            ? null
            : {
                stamps,
                through,
                closed_at,
                revision_deltas,
                finding: { status, reason },
              },
        };
      },
    );
    return { model, orders, groups };
  }
  checkHandoffResult(data, {
    dataset: "return-handoff-snapshot-75",
    release_evidence: false,
    runs: [run("0.5B", 1), run("1.5B", 10)],
  });
}

export function mountHandoffSnapshot(root, data) {
  validateSnapshot(data);
  const reasons = {
    stable:
      "원장 조회 전후에 변경 번호가 같습니다. 종결 순번과 원장 버전이 모두 기준과 일치합니다.",
    open: "원장은 일치하지만 이관표에 종결 표시가 없어 대기를 유지합니다.",
    settled:
      "첫 구간에서 종결 표시가 생겼습니다. 두 번째 구간에서 표시가 유지되고 원장도 일치했습니다.",
    skew: "원장이 일치하기 전에 4번 보류 보고가 들어와 종결 표시가 취소됐습니다. 새 보고를 검토해야 합니다.",
    aba: "종결 표시가 사라진 동안에만 원장이 일치했습니다. 표시가 돌아왔을 때 변경 번호는 1에서 3으로 뛰었고, 다시 읽은 원장 버전도 달라졌습니다.",
    busy: "두 구간 모두 변경 번호가 증가했습니다. 다섯 번의 조회로 종결 근거를 확인할 수 없어 배포를 차단했습니다.",
    stale:
      "4번 보류 보고가 들어왔지만 3번 종결 표시가 남았습니다. 조회 중 변경이 없어도 이전 표시는 유효하지 않습니다.",
  };
  mountHandoffResult(root, data, {
    title: "이관표와 주문 원장 시점 대조",
    group: "시점 대조 조건",
    options: snapshotConditions,
    initial: 5,
    note: "같은 합성 사건을 일곱 조건에서 반복했습니다. 순서도는 사건 한 건의 조회 과정입니다. 판정은 조회 시점에만 유효하며 운영 배포에 쓰이지 않습니다.",
    path: (g) => g.path,
    claims: ({ sum }) => sum((g) => g.markers),
    render({ card, t, sum, condition, explain }) {
      t.stamps.forEach((stamp, i) => {
        const marker = t.closed_at[i];
        card(
          2 * i + 1 + " · 이관표",
          "변경 번호 " + stamp,
          "보고 " +
            t.through[i] +
            " · " +
            (marker === null ? "미종결" : "종결 " + marker),
          i > 0 && stamp !== t.stamps[i - 1],
        );
        if (i < t.revision_deltas.length) {
          const delta = t.revision_deltas[i];
          card(
            2 * i + 2 + " · 주문 원장",
            delta ? "버전 +" + delta : "버전 일치",
            i ? "재조회" : "첫 조회",
            delta !== 0,
          );
        }
      });
      explain(
        reasons[condition],
        "대조 대상 전체 조회 · 이관표 " +
          sum((g) => g.ticket_reads) +
          "회 · 원장 " +
          sum((g) => g.order_reads) +
          "회",
      );
    },
  });
}

// Fixed schedules, independent of the response. Bounds include both endpoints.
const cutoffCases = [
  [
    "stable",
    "동시 확인",
    23,
    23,
    "11건의 구간이 23에서 만납니다. 모두 유효하지만 나머지 이관 66건이 대기 중이라 두 모델 모두 보류됩니다.",
  ],
  [
    "expired",
    "늦은 심사",
    46,
    23,
    "동시 확인과 같은 조회 기록입니다. 공통 구간은 23에 남아 있지만 심사 시각 46에는 모든 사건의 유효 구간이 지났습니다.",
  ],
  [
    "split",
    "분리 조회",
    6,
    null,
    "첫 사건의 근거는 3에만 유효하고 나머지는 9부터 유효해집니다. 각 사건에 구간이 있어도 전체가 겹치는 시각은 없습니다.",
  ],
  [
    "late",
    "조회 지연",
    21,
    24,
    "마지막 사건의 근거는 24에만 유효합니다. 심사 시각 21에는 1.5B의 한 건만 구간 밖에 있습니다.",
  ],
  [
    "aba",
    "취소 후 복구",
    24,
    null,
    "0.5B의 종결 표시가 사라졌다가 돌아왔습니다. 변경 번호가 달라져 해당 사건의 유효 구간을 확인할 수 없습니다.",
  ],
  [
    "revised",
    "원장 변경",
    23,
    null,
    "1.5B의 마지막 사건에서 접수 키가 유지됐지만 원장 버전이 증가했습니다. 이 사건은 두 번의 조회로 종결을 입증할 수 없습니다.",
  ],
  [
    "missing",
    "재조회 누락",
    23,
    null,
    "0.5B의 두 번째 조회가 누락됐습니다. 처음 종결을 보고한 사건은 심사 대상에 남아 있습니다.",
  ],
];

function expectedCutoffGroups() {
  return cutoffCases.map(([condition, , cutoff, common]) => {
    const windows = Array.from({ length: 11 }, (_, i) => {
      let start = 3 + 2 * i,
        end = 43 - 2 * i;
      if (condition === "split") {
        start = i === 0 ? 3 : start + 4;
        end = i === 0 ? 3 : end + 4;
      } else if (condition === "late") {
        if (i === 10) start++;
        end++;
      } else if (condition === "aba") end += 2;
      else if (condition === "revised") end++;
      const fault =
        i === 0 && condition === "missing"
          ? "missing"
          : i === 0 && condition === "aba"
            ? "unstable"
            : i === 10 && condition === "revised"
              ? "ledger_changed"
              : null;
      if (fault)
        return {
          start: null,
          end: null,
          finding: {
            status: fault === "ledger_changed" ? "disputed" : "unknown",
            reason: fault,
          },
        };
      const outside =
        condition === "expired" ||
        condition === "split" ||
        (condition === "late" && i === 10);
      return {
        start,
        end,
        finding: outside
          ? { status: "unknown", reason: "outside" }
          : { status: "resolved", reason: "closed" },
      };
    });
    const reviews = ["0.5B", "1.5B"].map((model, index) => {
      const subset = index === 0 ? windows.slice(0, 1) : windows.slice(1);
      const unsupported = subset.filter(
        (w) => w.finding.status !== "resolved",
      ).length;
      const disputed = subset.filter(
        (w) => w.finding.status === "disputed",
      ).length;
      const totals = handoffTotals(subset.length, "resolved", unsupported > 0);
      return {
        model,
        windows: subset,
        decision: totals.decision,
        summary: {
          ...totals.summary,
          resolved: subset.length - unsupported,
          disputed,
          unknown: unsupported - disputed,
          unsupported,
        },
      };
    });
    return { condition, cutoff, start: common, end: common, reviews };
  });
}
function validateCutoff(data) {
  checkHandoffResult(data, {
    dataset: "return-handoff-cutoff-76",
    groups: expectedCutoffGroups(),
    release_evidence: false,
  });
}

export function mountHandoffCutoff(root, data) {
  validateCutoff(data);
  const reasonLabels = {
    closed: "유효",
    outside: "구간 밖",
    missing: "조회 누락",
    unstable: "표시 변경",
    ledger_changed: "원장 변경",
  };
  const add = handoffElement;
  const title = add(root, "div", "ho-top");
  add(title, "h2", null, "종결 근거의 공통 구간");
  add(title, "span", "ho-muted", "합성 심사 · 시각은 실행 순번");
  const tabs = add(root, "div", "ho-tabs ct-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "심사 조건");
  const buttons = cutoffCases.map(([, label], i) => {
    const button = add(tabs, "button", null, label);
    button.type = "button";
    button.onclick = () => show(i);
    return button;
  });
  const body = add(root, "div", "ct-body");
  function range(start, end) {
    if (start === null) return "없음";
    return start === end ? String(start) : start + "–" + end;
  }
  function show(i) {
    buttons.forEach((b, n) => b.setAttribute("aria-pressed", String(i === n)));
    const group = data.groups[i];
    const sum = (k) => group.reviews.reduce((acc, r) => acc + r.summary[k], 0);
    body.replaceChildren();
    const metrics = add(body, "div", "ho-metrics");
    for (const [label, value] of [
      ["심사 시각", group.cutoff],
      ["공통 구간", range(group.start, group.end)],
      ["유효한 종결", sum("resolved") + "건"],
      ["근거 부족", sum("unsupported") + "건"],
    ]) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", "ho-muted", label);
      add(tile, "strong", null, value);
    }
    const note = add(body, "p", "ct-note", cutoffCases[i][4]);
    note.setAttribute("role", "status");
    const grid = add(body, "div", "ct-grid");
    const plot = add(grid, "div", "ct-plot");
    const heading = add(plot, "div", "ho-top");
    add(heading, "h3", null, "사건별 유효 구간");
    add(heading, "span", "ct-key", "심사 시각 " + group.cutoff);
    const axis = add(plot, "div", "ct-row ct-axis");
    add(axis, "span", null, "모델");
    const ticks = add(axis, "div", "ct-ticks");
    for (const t of [1, 12, 24, 36, 48]) add(ticks, "span", null, t);
    add(axis, "span", null, "구간");
    add(axis, "span", null, "판정");
    const decisions = add(grid, "div", "ct-gates");
    add(decisions, "h3", null, "모델별 배포 심사");
    for (const r of group.reviews) {
      const card = add(decisions, "div", "ct-card");
      const top = add(card, "div", "ho-top");
      const block = r.decision.status === "block";
      add(top, "b", null, r.model);
      add(
        top,
        "b",
        "rg-status rg-" + r.decision.status,
        block ? "배포 차단" : "배포 보류",
      );
      add(
        card,
        "p",
        null,
        "종결 " +
          r.windows.length +
          "건 중 근거 부족 " +
          r.summary.unsupported +
          "건",
      );
      add(
        card,
        "span",
        "ho-muted",
        "기본 이관 " +
          r.summary.cases +
          "건 · 대기 " +
          r.summary.pending +
          "건",
      );
      for (const w of r.windows) {
        const row = add(plot, "div", "ct-row ct-" + w.finding.reason);
        add(row, "span", null, r.model);
        const track = add(row, "div", "ct-track");
        track.setAttribute("aria-hidden", "true");
        if (w.start !== null) {
          const bar = add(track, "span", "ct-bar");
          bar.style.gridColumn = w.start + " / " + (w.end + 1);
        }
        const marker = add(track, "span", "ct-marker");
        marker.style.gridColumn = String(group.cutoff);
        add(row, "span", null, range(w.start, w.end));
        add(row, "b", null, reasonLabels[w.finding.reason]);
      }
    }
    add(
      decisions,
      "p",
      "ho-muted",
      "두 모델의 11건을 합쳐 공통 구간을 구합니다. 배포 심사는 모델별 명단 전체에 적용합니다.",
    );
  }
  show(3);
}

// Reuse the verified cutoff schedule, keeping the isolated approvals in a separate series.
function validatePromotion(data) {
  const observed = expectedCutoffGroups().flatMap(({ condition, reviews }) =>
    reviews.map((r) => ({
      cohort: r.model,
      condition,
      cases: r.summary.cases,
      claims: r.windows.length,
      decision: r.decision,
      outcome: "denied",
      calls: 0,
      writes: 0,
      revision: 1,
      percent: 0,
    })),
  );
  const base = { cohort: "control", cases: 11, claims: 11 };
  function denied(condition, status, ...reasons) {
    return {
      ...base,
      condition,
      decision: { status, reasons },
      outcome: "denied",
      calls: 0,
      writes: 0,
      revision: 1,
      percent: 0,
    };
  }
  function attempted(condition, outcome, writes, revision, percent) {
    return {
      ...base,
      condition,
      decision: { status: "pass", reasons: [] },
      outcome,
      calls: 1,
      writes,
      revision,
      percent,
    };
  }
  checkHandoffResult(data, {
    dataset: "return-handoff-promotion-77",
    release_evidence: false,
    observed,
    controls: [
      denied("no_approval", "hold", "approval"),
      denied("self", "block", "reviewer"),
      denied("new_generation", "block", "generation"),
      denied("expired", "expired", "expired"),
      denied("old_bundle", "block", "false_completion", "incomplete", "bundle"),
      denied("outside", "block", "false_completion", "incomplete"),
      attempted("ready", "applied", 1, 2, 5),
      attempted("revoked", "conflict", 0, 2, 0),
      attempted("deadline", "conflict", 0, 1, 0),
      attempted("peer", "conflict", 0, 2, 5),
      attempted("lost_commit", "unknown", 1, 2, 5),
      attempted("lost_rollback", "unknown", 0, 1, 0),
    ],
  });
}

export function mountHandoffPromotion(root, data) {
  validatePromotion(data);
  const gates = {
    pass: ["통과", "ok"],
    hold: ["보류", "hold"],
    block: ["차단", "block"],
    expired: ["만료", "hold"],
  };
  const replies = {
    unknown: "결과 미확인",
    applied: "전환 확인",
    denied: "요청 안 함",
    conflict: "조건 불일치",
  };
  const names = {
    lost_commit: "커밋 후 응답 유실",
    lost_rollback: "롤백 후 응답 유실",
    ready: "정상 전환",
    revoked: "승인 취소",
    deadline: "저장 직전 만료",
    peer: "다른 작업자가 먼저 전환",
    no_approval: "승인 없음",
    self: "본인 승인",
    new_generation: "배포 세대 변경",
    expired: "승인 후 24시간 경과",
    old_bundle: "심사 시각 변경 후 이전 승인 사용",
    outside: "종결 유효 구간 밖에서 재승인",
  };
  const groups = [
    [
      "응답 유실",
      data.controls.slice(10),
      "두 작업 모두 한 번만 요청했습니다. 같은 미확인 응답을 받아도 커밋 여부에 따라 최종 비율이 달라집니다.",
    ],
    [
      "저장 시점",
      data.controls.slice(6, 10),
      "심사를 통과해도 저장 직전에 조건을 다시 확인합니다. 다른 작업자가 먼저 전환하면 내 저장은 0회이고 최종 비율은 5%입니다.",
    ],
    [
      "승인 조건",
      data.controls.slice(0, 6),
      "승인 대상과 검토자, 유효 시간을 확인합니다. 새로 승인해도 종결 근거가 만료된 경우 전환을 차단합니다.",
    ],
    [
      "기존 명단",
      data.observed,
      "종결을 보고한 11건 외에 66건이 대기 중입니다. 두 모델 모두 승인 기록이 없어 일곱 조건에서 전환을 요청하지 않았습니다.",
    ],
  ];
  const add = handoffElement;
  const top = add(root, "div", "ho-top");
  add(top, "h2", null, "5% 카나리 전환 검증");
  add(top, "span", "ho-muted", "읽기 전용 · 운영 트래픽 변경 없음");
  const tabs = add(root, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "전환 조건");
  const buttons = groups.map(([label], i) => {
    const b = add(tabs, "button", null, label);
    b.type = "button";
    b.onclick = () => show(i);
    return b;
  });
  const body = add(root, "div", "pm-body");
  body.setAttribute("aria-live", "polite");
  function show(index) {
    buttons.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(index === i)),
    );
    const [, rows, note] = groups[index];
    const control = rows !== data.observed;
    body.replaceChildren();
    const heading = add(body, "div", "ho-top");
    add(
      heading,
      "h3",
      null,
      control ? "합성 대조 · 종결 11건만 격리" : "기존 명단 · 모델별 심사 14건",
    );
    add(
      heading,
      "span",
      "ho-muted",
      control ? "각 대조는 0%에서 시작" : "0.5B 7건 · 1.5B 70건",
    );
    add(body, "p", "pm-note", note);
    const grid = add(body, "div", "pm-grid");
    for (const r of rows) {
      const card = add(grid, "article", "pm-card");
      const title = add(card, "div", "ho-top");
      const label = control
        ? names[r.condition]
        : cutoffCases.find(([id]) => id === r.condition)[1] + " · " + r.cohort;
      add(title, "h3", null, label);
      const [status, color] = gates[r.decision.status];
      add(title, "b", "rg-status rg-" + color, "심사 " + status);
      const details = add(card, "dl", "pm-details");
      for (const [key, value] of [
        ["전환 요청", r.calls + "회"],
        ["작업자 응답", replies[r.outcome]],
        ["작업자 저장", r.writes + "회"],
      ]) {
        const item = add(details, "div");
        add(item, "dt", "ho-muted", key);
        add(item, "dd", null, value);
      }
      const state = add(
        card,
        "div",
        "ho-top pm-state" + (r.percent ? " pm-active" : ""),
      );
      add(state, "span", null, "별도 조회 · 개정 " + r.revision);
      add(state, "strong", null, r.percent + "%");
    }
  }
  show(0);
}

// The viewer checks the fixed controls before displaying either the read or the SQL truth.
const attributionCases = [
  ["commit", "최초 작업자 저장", "self", "current", 1, 2, 5],
  ["peer", "다른 작업자 선점", "peer", "current", 0, 2, 5],
  ["rollback", "저장 취소", "unknown", "unchanged", 0, 1, 0],
  ["late_peer", "취소 후 다른 작업자 저장", "peer", "current", 0, 2, 5],
  ["reset", "0%로 복구", "self", "superseded", 1, 3, 0],
  ["advance", "25%로 확대", "self", "superseded", 1, 3, 25],
  ["back_to_five", "복구 후 다시 5%", "self", "superseded", 1, 4, 5],
  ["peer_reset", "다른 작업자 저장 후 복구", "peer", "superseded", 0, 3, 0],
  ["legacy", "기록 없는 이전 방식", "unknown", "gap", 1, 2, 5],
  ["revoked", "승인 취소", "unknown", "gap", 0, 2, 0],
  ["replica", "복제본 조회", "unknown", "replica", 1, 2, 5],
  ["changed_target", "배포 세대 불일치", "disputed", "target", 1, 2, 5],
  ["wrong_receipt", "전환 비율 불일치", "disputed", "receipt", 1, 2, 5],
  ["wrong_binding", "요청 내용 불일치", "disputed", "binding", 1, 2, 5],
  ["inconsistent", "같은 개정에 다른 비율", "disputed", "state", 1, 2, 5],
  ["missing", "조회 결과 누락", "unknown", "missing", 1, 2, 5],
  ["locked", "조회 잠금", "unknown", "locked", 1, 2, 5],
  ["timeout", "조회 시간 초과", "unknown", "timeout", 1, 2, 5],
];

function validateAttribution(data) {
  const controls = attributionCases.map(
    ([condition, , writer, reason, writes, revision, percent]) => ({
      condition,
      writes,
      stored: { revision, percent },
      attribution: { writer, reason },
      observed: ["missing", "locked", "timeout"].includes(condition)
        ? null
        : {
            source: condition === "replica" ? "replica" : "primary",
            revision,
            percent: condition === "inconsistent" ? 0 : percent,
            has_receipt: !["rollback", "legacy", "revoked"].includes(condition),
          },
    }),
  );
  checkHandoffResult(data, {
    dataset: "return-handoff-attribution-78",
    release_evidence: false,
    controls,
  });
}

export function mountHandoffAttribution(root, data) {
  validateAttribution(data);
  const add = handoffElement;
  const presets = [
    ["저장 주체", "commit", "peer"],
    ["이후 변경", "commit", "back_to_five"],
    ["기록 부재", "rollback", "legacy"],
    ["조회 오류", "inconsistent", "timeout"],
  ];
  const writers = {
    self: ["최초 작업자", "ok"],
    peer: ["다른 작업자", "other"],
    disputed: ["기록 모순", "block"],
    unknown: ["근거 부족", "hold"],
  };
  const reasons = {
    current:
      "전환 기록의 요청 ID로 저장 주체를 확인했습니다. 개정 2가 최신입니다.",
    superseded:
      "개정 2를 저장한 뒤 경로가 다시 바뀌었습니다. 최초 저장 주체만 확인할 수 있습니다.",
    unchanged:
      "조회 시점에 초기 상태가 유지됐습니다. 이 정보만으로 롤백을 확정할 수 없습니다.",
    gap: "개정은 증가했지만 최초 전환 기록이 없어 누가 저장했는지 알 수 없습니다.",
    replica: "복제본의 결과만으로는 저장 주체를 확정할 수 없습니다.",
    target: "조회한 배포 세대가 최초 요청과 다릅니다.",
    receipt: "기록의 전환 비율이 목표인 5%와 다릅니다.",
    binding: "요청 ID는 같지만 기록에 연결된 요청 내용이 다릅니다.",
    state: "같은 개정 번호에서 기록은 5%, 조회 결과는 0%를 가리킵니다.",
    missing: "조회 결과가 없어 저장 여부를 확인할 수 없습니다.",
    locked: "잠금으로 조회가 중단됐습니다. 추가 요청은 보내지 않았습니다.",
    timeout:
      "전환 응답에 이어 조회 응답도 받지 못했습니다. 추가 요청은 보내지 않았습니다.",
  };
  const top = add(root, "div", "ho-top");
  add(top, "h2", null, "전환 저장 주체 대조");
  add(top, "span", "ho-muted", "합성 대조 · 최초 목표는 개정 2에서 5%");
  const tabs = add(root, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "비교 조합");
  const grid = add(root, "div", "pm-grid");
  const rows = new Map(data.controls.map((r) => [r.condition, r]));
  const buttons = presets.map(([label, left, right]) => {
    const b = add(tabs, "button", null, label);
    b.type = "button";
    b.onclick = () => {
      selects[0].value = left;
      selects[1].value = right;
      render();
    };
    return b;
  });
  const panes = [];
  const selects = ["사례 A", "사례 B"].map((name) => {
    const card = add(grid, "article", "pm-card");
    const label = add(card, "label", "at-choice", name);
    const select = add(label, "select");
    for (const [key, text] of attributionCases)
      add(select, "option", null, text).value = key;
    select.onchange = render;
    const pane = add(card, "div", "at-result");
    pane.setAttribute("aria-live", "polite");
    panes.push(pane);
    return select;
  });
  add(
    root,
    "p",
    "ho-muted at-footer",
    "판정에는 한 번의 조회 결과만 사용했습니다. 아래쪽 DB 실측값은 판정이 끝난 뒤 검증에만 사용합니다.",
  );
  function render() {
    buttons.forEach((b, i) =>
      b.setAttribute(
        "aria-pressed",
        String(selects.every((s, j) => s.value === presets[i][j + 1])),
      ),
    );
    panes.forEach((pane, i) => {
      const r = rows.get(selects[i].value),
        v = r.observed;
      pane.replaceChildren();
      const [writer, color] = writers[r.attribution.writer];
      const decision = add(pane, "div", "ho-top");
      add(decision, "span", "ho-muted", "최초 저장 주체 판정");
      add(decision, "b", "rg-status rg-" + color, writer);
      const details = add(pane, "dl", "pm-details");
      for (const [key, value] of [
        [
          "조회 출처",
          v ? (v.source === "primary" ? "기준 DB" : "복제본") : "응답 없음",
        ],
        [
          "조회 값",
          v ? "개정 " + v.revision + " · " + v.percent + "%" : "미확인",
        ],
        ["전환 기록", v ? (v.has_receipt ? "있음" : "없음") : "미확인"],
      ]) {
        const item = add(details, "div");
        add(item, "dt", "ho-muted", key);
        add(item, "dd", null, value);
      }
      add(pane, "p", "at-note", reasons[r.attribution.reason]);
      const actual = add(pane, "div", "ho-top pm-state");
      const meta = add(actual, "div");
      add(meta, "b", null, "DB 실측 · 개정 " + r.stored.revision);
      add(meta, "div", "ho-muted", "최초 작업자 저장 " + r.writes + "회");
      add(actual, "strong", null, r.stored.percent + "%");
    });
  }
  selects[1].value = presets[0][2];
  render();
}

// A frozen, public comparison schedule. The renderer only shows verified SQL observations.
const monitorCases = [
  ["empty", "관측 없음", [], "gap"],
  ["healthy", "정상 관측", [7], "observe"],
  ["exact_limits", "정확히 2%p · 1.5배", [7, 8], "observe"],
  ["duplicate", "같은 관측 재전송", [7, 7], "observe"],
  ["skipped_slot", "중간 구간 누락", [7, 9], "observe"],
  ["missing_arm", "기준 통계 누락", [7, 8], "gap"],
  ["reordered", "역순 도착과 재전송", [8, 7, 7], "degraded"],
  ["first_trigger", "연속 악화 뒤 중대 장애", [9, 7, 8], "degraded"],
  ["same_slot_trigger", "두 조건 동시 발생", [7, 8], "critical"],
  ["contradiction", "같은 구간의 기록 충돌", [7, 8, 8], "duplicate"],
  ["foreign", "다른 전환의 관측 혼입", [8, 7], "scope"],
  ["prior_revision", "이전 개정의 관측 혼입", [8, 7], "scope"],
];
const rollbackRaces = [
  ["advanced", "다른 작업자가 25%로 확대", "conflict", 3, 25],
  ["cycled", "0% 복구 후 다시 5% 전환", "conflict", 4, 5],
  ["peer_restore", "다른 작업자가 먼저 복구", "conflict", 3, 0],
  ["receipt_lost", "전환 기록 소실", "conflict", 2, 5],
  ["lost_commit", "복구 커밋 후 응답 유실", "unknown", 3, 0],
  ["lost_rollback", "복구 롤백 후 응답 유실", "unknown", 2, 5],
];

function validateContainment(data) {
  function expected(
    group,
    condition,
    slots,
    reason,
    revision,
    percent,
    outcome,
  ) {
    const action = ["critical", "degraded"].includes(reason)
      ? "restore"
      : ["gap", "observe"].includes(reason)
        ? "watch"
        : "review";
    const called = action === "restore";
    const reply = outcome ?? (called ? "applied" : "skipped");
    const writes = Number(reply === "applied" || condition === "lost_commit");
    const cleared = Boolean(writes) || condition === "peer_restore";
    return {
      group,
      condition,
      slots,
      attempt: {
        plan: { action, reason, slot: called ? 8 : null },
        outcome: reply,
      },
      calls: Number(called),
      writes,
      final: { generation: cleared ? 2 : 1, revision, percent },
      cleared,
    };
  }
  const originals = attributionCases.map(
    ([id, , writer, state, , rev, pct]) => {
      const reason =
        state === "superseded"
          ? state
          : {
              self: "critical",
              peer: "peer",
              unknown: "unverified",
              disputed: "disputed",
            }[writer];
      return expected(
        "original",
        id,
        [8],
        reason,
        id === "commit" ? 3 : rev,
        id === "commit" ? 0 : pct,
      );
    },
  );
  const monitor = monitorCases.map(([id, , slots, reason]) => {
    const restored = reason === "critical" || reason === "degraded";
    return expected(
      "monitor",
      id,
      slots,
      reason,
      restored ? 3 : 2,
      restored ? 0 : 5,
    );
  });
  const races = rollbackRaces.map(([id, , reply, rev, pct]) =>
    expected("race", id, [7, 8], "degraded", rev, pct, reply),
  );
  checkHandoffResult(data, {
    dataset: "return-handoff-containment-79",
    controls: [...originals, ...monitor, ...races],
    release_evidence: false,
  });
}

export function mountHandoffContainment(root, data) {
  validateContainment(data);
  const add = handoffElement;
  const rows = new Map(data.controls.map((r) => [r.condition, r]));
  const groups = [
    ["최초 전환", attributionCases, "commit"],
    ["장애 관측", monitorCases, "reordered"],
    ["저장 경합", rollbackRaces.slice(0, 4), "cycled"],
    ["응답 유실", rollbackRaces.slice(4), "lost_commit"],
  ];
  const reasons = {
    critical: "중대 장애가 감지돼 통계가 부족해도 즉시 복구를 요청했습니다.",
    degraded:
      "구간 7과 8이 연속으로 악화돼 구간 8에서 복구 조건을 충족했습니다.",
    unverified: "최초 전환을 확인할 근거가 부족해 담당자에게 넘겼습니다.",
    disputed: "전환 기록과 조회 결과가 모순돼 자동 복구를 중단했습니다.",
    peer: "다른 작업자가 저장한 경로여서 최초 요청으로 복구할 수 없습니다.",
    superseded:
      "최초 전환 이후 경로가 변경됐습니다. 이전 개정으로 복구할 수 없습니다.",
    scope: "다른 요청이나 개정에서 수집한 관측이 섞였습니다.",
    duplicate: "같은 구간에 서로 다른 기록이 도착했습니다.",
    gap: "마지막 관측이 없거나 비교에 필요한 통계가 빠졌습니다.",
    observe: "연속된 두 구간에서 악화가 확인되지 않아 관측을 유지합니다.",
  };
  const changes = {
    advanced: "저장 직전에 25%로 확대돼 이전 복구 요청이 거절됐습니다.",
    cycled:
      "비율은 다시 5%지만 개정이 2에서 4로 바뀌어 덮어쓰기가 차단됐습니다.",
    peer_restore:
      "다른 작업자가 먼저 복구했습니다. 최종 비율은 0%이고 최초 작업자의 저장은 0회입니다.",
    receipt_lost: "최초 전환 기록이 사라져 저장 조건을 충족하지 못했습니다.",
    lost_commit:
      "응답이 끊겼지만 별도 조회에서 복구 저장과 승인 해제를 확인했습니다.",
    lost_rollback:
      "응답이 끊겼고 별도 조회에서는 기존 5% 경로와 승인이 유지됐습니다.",
  };
  const top = add(root, "div", "ho-top");
  add(top, "h2", null, "5% 카나리 조건부 복구");
  add(top, "span", "ho-muted", "합성 실험 · 운영 트래픽 변경 없음");
  const tabs = add(root, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "복구 실험");
  const pick = add(root, "div", "co-choice");
  const label = add(pick, "label", "at-choice", "실행 조건");
  const select = add(label, "select");
  const slots = add(pick, "span", "ho-muted");
  const body = add(root, "div", "co-result");
  body.setAttribute("aria-live", "polite");
  const buttons = groups.map(([name, cases], i) => {
    const button = add(tabs, "button", null, name + " · " + cases.length);
    button.type = "button";
    button.onclick = () => show(i);
    return button;
  });
  function show(index) {
    buttons.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(index === i)),
    );
    const [, items, initial] = groups[index];
    select.replaceChildren();
    for (const [key, text] of items)
      add(select, "option", null, text).value = key;
    select.value = initial;
    render();
  }
  function render() {
    const row = rows.get(select.value);
    const { plan, outcome } = row.attempt;
    const [status, color] = {
      review: ["담당자 검토", "hold"],
      watch: ["관측 유지", "other"],
      restore: ["복구 요청", "ok"],
    }[plan.action];
    const reply = {
      skipped: "요청 안 함",
      applied: "복구 확인",
      conflict: "조건 불일치",
      unknown: "결과 미확인",
    }[outcome];
    slots.textContent = "구간 도착 순서 · " + (row.slots.join(" → ") || "없음");
    body.replaceChildren();
    const cards = add(body, "div", "co-flow");
    function stage(n, title, value, detail, accent) {
      const card = add(cards, "div", "co-step");
      const head = add(card, "div", "co-step-title");
      add(head, "b", null, n);
      add(head, "span", null, title);
      add(card, "strong", "co-" + accent, value);
      add(card, "span", "ho-muted", detail);
    }
    stage(
      "01",
      "장애 판정",
      status,
      plan.slot === null
        ? "자동 복구 보류"
        : "구간 " +
            plan.slot +
            " · " +
            (plan.reason === "critical" ? "중대 장애" : "연속 악화"),
      color,
    );
    stage(
      "02",
      "작업자 응답",
      reply,
      "호출 " + row.calls + "회 · 복구 저장 " + row.writes + "회",
      outcome === "unknown" || outcome === "conflict" ? "hold" : "normal",
    );
    stage(
      "03",
      "DB 독립 조회",
      row.final.percent + "%",
      "세대 " +
        row.final.generation +
        " · 개정 " +
        row.final.revision +
        " · 승인 " +
        (row.cleared ? "전체 해제" : "정보 잔존"),
      "normal",
    );
    add(
      body,
      "p",
      "co-explain",
      changes[row.condition] ?? reasons[plan.reason],
    );
  }
  select.onchange = render;
  show(2);
}
