// Both clients check the same fixed schedule before displaying any case counts.
const bfConditions = [
  ["base", "기본 이관", "pending", "waiting"],
  ["stable", "원본 유지", "resolved", "matched"],
  ["moved", "새 보고 도착", "unknown", "source_changed"],
  ["missing", "원본에도 없음", "unknown", "gap"],
  ["hold", "보류 복원", "pending", "hold"],
  ["empty", "접수 없음", "disputed", "empty"],
];

function validateBackfill(data) {
  function check(actual, expected) {
    if (actual === expected) return;
    if (
      !actual ||
      !expected ||
      typeof actual !== "object" ||
      typeof expected !== "object" ||
      Array.isArray(actual) !== Array.isArray(expected) ||
      Object.keys(actual).length !== Object.keys(expected).length
    )
      throw Error("Inconsistent backfill evidence");
    for (const [key, value] of Object.entries(expected))
      check(actual[key], value);
  }
  const holds = ["incomplete", "policy", "sample", "interval", "approval"];
  function run(model, orders) {
    const groups = bfConditions.map(([condition, , status, reason]) => {
      const base = condition === "base",
        hold = condition === "hold";
      const block = condition === "moved" || condition === "empty";
      const through = base ? 0 : hold ? 2 : 3;
      return {
        condition,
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
  check(data, {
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
  const statuses = {
    resolved: ["해결", "ok"],
    pending: ["대기", "hold"],
    disputed: ["이의 있음", "violation"],
    unknown: ["미확인", "unknown"],
  };
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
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
    condition = 2;
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "누락 보고 복원");
  const sub = add(title, "p", "ho-muted");
  const models = tabs(
    head,
    "모델별 이관 명단",
    ["전체", ...data.runs.map((r) => r.model)],
    (i) => (model = i),
  );
  const conditions = tabs(
    add(root, "div", "hc-options"),
    "보관소 대조 조건",
    bfConditions.map((c) => c[1]),
    (i) => (condition = i),
  );
  const metrics = add(root, "div", "ho-metrics");
  const summary = add(root, "div", "ho-top hc-summary");
  const counts = add(summary, "span");
  const gate = add(summary, "b");
  const detail = add(root, "div", "hc-detail");
  detail.setAttribute("aria-live", "polite");
  add(
    root,
    "p",
    "hc-note ho-muted",
    "다섯 대조는 같은 이관 명단에서 재시도 후 롤백된 사건만 바꿉니다. 대조 결과는 기본 실적에 합산하지 않습니다.",
  );
  const describe = (events) =>
    events
      .map((e) => e.seq + "번 " + (e.action === "hold" ? "보류" : "완료"))
      .join(" · ") || "없음";
  function show() {
    models(model);
    conditions(condition);
    const runs = model ? [data.runs[model - 1]] : data.runs;
    const groups = runs.map((r) => r.groups[condition]);
    const sum = (fn) => groups.reduce((n, g) => n + fn(g), 0);
    const count = (k) => sum((g) => g.summary[k]);
    const t = groups[0].trace;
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
      (t.claimed ? n : 0) +
      "건 중 근거 부족 " +
      count("unsupported") +
      "건";
    const status = groups[0].decision.status;
    gate.className = "rg-status rg-" + status;
    gate.textContent = status === "block" ? "배포 차단" : "배포 보류";
    detail.replaceChildren();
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
    add(detail, "p", "hc-reason", reasons[t.finding.reason]);
    add(
      detail,
      "p",
      "ho-muted hc-meta",
      "원장 조회 " +
        sum((g) => g.reads) +
        "회 · 추가 저장 " +
        t.late_writes * n +
        "건 · 시스템 표시 " +
        (t.claimed ? "완료" : "미완료"),
    );
  }
  show();
}
