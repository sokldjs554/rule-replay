// Fixed experiment schedule. Each order contributes one case for each of seven paths.
const hcScenarios = [
  ["lost-rollback", "재시도 후 롤백", "empty"],
  ["rival-first", "다른 키 선점", "occupied"],
  ["rival-during", "조회 후 선점", "occupied"],
  ["changed", "원장 버전 변경", "changed"],
  ["old-key", "이전 접수 키 재등장", "changed"],
  ["missing", "주문 없음", "missing"],
  ["unverified", "승인 미확인", "unverified"],
];
// The signs encode only this validation fixture. Actual UI events come from the report.
const hcConditions = [
  ["base", "기본 이관", 0, [], "pending", "waiting", false],
  ["late", "추가 저장", 2, [2, -1, 2], "resolved", "matched", true],
  ["reopened", "완료 후 보류", 2, [-2, 1, 1], "pending", "hold", true],
  ["gap", "순번 누락", 3, [3, -1], "unknown", "gap", false],
  ["conflict", "보고 충돌", 2, [2, 1, -1], "disputed", "conflict", false],
  ["reported", "저장 없이 완료", 1, [1], "disputed", "empty", true],
];
function validateHandoffClosure(data) {
  function same(actual, expected) {
    if (
      expected &&
      typeof expected === "object" &&
      actual &&
      typeof actual === "object" &&
      Array.isArray(actual) === Array.isArray(expected) &&
      Object.keys(actual).length === Object.keys(expected).length
    ) {
      for (const [k, v] of Object.entries(expected)) same(actual[k], v);
    } else if (actual !== expected)
      throw Error("Inconsistent handoff closure evidence");
  }
  const holds = ["incomplete", "policy", "sample", "interval", "approval"];
  function run(model, orders) {
    const groups = hcConditions.map(
      ([condition, , through, events, status, reason, claim]) => {
        const all = condition === "reported";
        const paths = hcScenarios.map(([scenario, , failure], i) => {
          const active = all || i === 0;
          const deliveries = active
            ? events.map((n) => ({
                seq: Math.abs(n),
                action: n > 0 ? "recorded" : "hold",
              }))
            : [];
          return {
            scenario,
            through: active ? through : 0,
            deliveries,
            late_writes: Number(active && !all && condition !== "base"),
            claimed: active && claim,
            reads: Number(
              all ? failure !== "unverified" : active && condition === "late",
            ),
            finding: {
              status: active ? status : "pending",
              reason: all ? failure : active ? reason : "waiting",
            },
          };
        });
        const n = orders * (all ? 7 : 1);
        const block = all || condition === "reopened";
        const summary = {
          cases: orders * 7,
          resolved: status === "resolved" ? n : 0,
          pending: orders * 7 - (status === "pending" ? 0 : n),
          disputed: status === "disputed" ? n : 0,
          unknown: status === "unknown" ? n : 0,
          unsupported: block ? n : 0,
          complete: false,
          false_completion: block ? "violation" : "ok",
        };
        return {
          condition,
          summary,
          paths,
          claims: claim ? n : 0,
          deliveries: n * events.length,
          reads: orders * (all ? 6 : Number(condition === "late")),
          decision: {
            status: block ? "block" : "hold",
            reasons: block ? ["false_completion", ...holds] : holds,
          },
        };
      },
    );
    return { model, orders, groups };
  }
  same(data, {
    dataset: "return-handoff-closure-72",
    release_evidence: false,
    runs: [run("0.5B", 1), run("1.5B", 10)],
  });
}

export function mountHandoffClosure(root, data) {
  validateHandoffClosure(data);
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  const reasons = {
    waiting: "담당자 보고가 없어 기존 대기를 유지합니다.",
    matched:
      "완료 보고가 두 번 도착했습니다. 최신 순번의 보고를 한 번만 검증했고 기준 원장의 키와 버전이 일치했습니다.",
    hold: "순번 2에서 보류로 바뀌었습니다. 뒤늦게 두 번 도착한 순번 1의 완료 보고로는 사건을 닫을 수 없습니다.",
    gap: "순번 2가 빠져 있습니다. 최신 보고가 완료여도 누락된 이력을 확인할 때까지 판정을 보류합니다.",
    conflict:
      "순번 1에 완료와 보류가 함께 있습니다. 같은 순번의 내용이 달라 이후 보고를 채택할 수 없습니다.",
    empty: "기준 원장에 접수 내역이 없습니다.",
    occupied: "기준 원장에 다른 요청의 키가 저장돼 있습니다.",
    changed: "현재 원장의 버전이 접수에 필요한 버전과 다릅니다.",
    missing: "기준 원장에서 해당 주문을 찾을 수 없습니다.",
    unverified: "주문 승인을 확인할 수 없어 원장을 조회하지 않습니다.",
  };
  const statuses = {
    resolved: ["해결", "ok"],
    pending: ["대기", "hold"],
    disputed: ["이의 있음", "violation"],
    unknown: ["미확인", "unknown"],
  };
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "이관 종결 검증");
  const subtitle = add(title, "p", "ho-muted");
  let model = 0,
    condition = 2;
  function tabs(parent, labels, group, onChange) {
    const bar = add(parent, "div", "ho-tabs");
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", group);
    return labels.map((text, i) => {
      const b = add(bar, "button", null, text);
      b.type = "button";
      b.onclick = () => onChange(i);
      return b;
    });
  }
  const models = tabs(
    head,
    ["전체", ...data.runs.map((r) => r.model)],
    "모델별 이관 명단",
    (i) => {
      model = i;
      show();
    },
  );
  const conditions = tabs(
    add(root, "div", "hc-options"),
    hcConditions.map((c) => c[1]),
    "보고 조건",
    (i) => {
      condition = i;
      select.selectedIndex = 0;
      show();
    },
  );
  const metrics = add(root, "div", "ho-metrics");
  const summary = add(root, "div", "ho-top hc-summary");
  const counts = add(summary, "span");
  const decision = add(summary, "b");
  const filter = add(root, "div", "ho-top rg-filter");
  const label = add(filter, "label", "ho-muted", "이관 사유");
  const select = add(label, "select", "pf-order");
  for (const [name, text] of hcScenarios)
    add(select, "option", null, text).value = name;
  select.onchange = show;
  const context = add(filter, "span", "ho-muted");
  const detail = add(root, "div", "hc-detail");
  detail.setAttribute("aria-live", "polite");
  add(
    root,
    "p",
    "hc-note ho-muted",
    "기본 이관과 대조 5종은 같은 합성 사건을 사용합니다. 대조 실험의 해결 건수는 기본 실적에 포함하지 않습니다.",
  );
  function show() {
    models.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(i === model)),
    );
    conditions.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(i === condition)),
    );
    const runs = model ? [data.runs[model - 1]] : data.runs;
    const groups = runs.map((r) => r.groups[condition]);
    const sum = (fn) => groups.reduce((n, g) => n + fn(g), 0);
    const count = (k) => sum((g) => g.summary[k]);
    subtitle.textContent =
      (condition ? "별도 대조 · " : "기본 관측 · ") +
      "기준 명단 " +
      count("cases") +
      "건";
    metrics.replaceChildren();
    for (const [title, key] of [
      ["해결", "resolved"],
      ["대기", "pending"],
      ["이의 있음", "disputed"],
      ["미확인", "unknown"],
    ]) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", "ho-muted", title);
      add(tile, "strong", null, count(key) + "건");
    }
    counts.textContent = `완료 표시 ${sum((g) => g.claims)}건 중 근거 부족 ${count("unsupported")}건`;
    const status = groups[0].decision.status;
    decision.className = "rg-status rg-" + status;
    decision.textContent = status === "block" ? "배포 차단" : "배포 보류";
    const p = groups[0].paths[select.selectedIndex];
    const n = runs.reduce((v, r) => v + r.orders, 0);
    context.textContent = `선택한 사유 ${n}건의 공통 경로 · 사건당 원장 조회 ${p.reads}회`;
    detail.replaceChildren();
    const row = add(detail, "div", "ho-top");
    add(row, "h3", null, `보고 도착 순서 · 원본 최종 순번 ${p.through}`);
    const [text, style] = statuses[p.finding.status];
    add(row, "b", "rg-status rg-" + style, "판정 " + text);
    const flow = add(detail, "ol", "hc-flow");
    const seen = new Map();
    p.deliveries.forEach(({ seq, action }, i) => {
      const latest = seq === p.through;
      const previous = seen.get(seq);
      const card = add(flow, "li", latest ? "hc-latest" : "");
      add(card, "span", "ho-muted", `${i + 1}번째 도착`);
      const line = add(card, "div", "ho-top");
      add(
        line,
        "b",
        null,
        `순번 ${seq} · ${action === "recorded" ? "완료" : "보류"}`,
      );
      add(
        line,
        "span",
        "hc-tag",
        previous
          ? previous === action
            ? "중복"
            : "충돌"
          : latest
            ? "최신 순번"
            : "이전 순번",
      );
      seen.set(seq, action);
    });
    if (!p.deliveries.length)
      add(flow, "li", "ho-muted", "수신한 보고가 없습니다.");
    add(detail, "p", "hc-reason", reasons[p.finding.reason]);
    add(
      detail,
      "p",
      "ho-muted hc-meta",
      `추가 저장 ${p.late_writes}건 · 시스템 표시 ${p.claimed ? "완료" : "미완료"} · 수신 보고 ${p.deliveries.length}개`,
    );
  }
  show();
}
