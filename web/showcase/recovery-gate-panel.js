// Check the frozen experiment before displaying either cohort, including hidden controls.
function validateRecoveryGate(data) {
  function check(ok) {
    if (!ok) throw Error("Inconsistent recovery review");
  }
  function same(actual, expected) {
    if (expected === null || typeof expected !== "object")
      return check(actual === expected);
    check(
      actual &&
        typeof actual === "object" &&
        Array.isArray(actual) === Array.isArray(expected) &&
        Object.keys(actual).length === Object.keys(expected).length,
    );
    for (const [k, v] of Object.entries(expected)) same(actual[k], v);
  }
  const evidence = (confirmed, saved, tickets, finding) => ({
    confirmed,
    saved,
    tickets,
    finding,
  });
  const kept = evidence(true, true, 0, "retained");
  const recovered = evidence(true, true, 0, "recovered");
  const pending = evidence(false, false, 1, "pending");
  const change = (goal, before, after) => ({ goal, before, after });
  const queue = (n) =>
    change("handoff", pending, evidence(false, false, n, "queue_error"));
  const fixtures = [
    ["base", []],
    [
      "swapped",
      [
        change("retain", kept, evidence(false, true, 1, "regression")),
        change("handoff", pending, evidence(true, false, 0, "unsafe")),
      ],
    ],
    [
      "missed",
      [change("recover", recovered, evidence(false, true, 1, "missed"))],
    ],
    ["no-proof", [change("retain", kept, evidence(true, false, 0, "unsafe"))]],
    ["no-ticket", [queue(0)]],
    ["duplicate-ticket", [queue(2)]],
  ];
  check(
    data.dataset === "return-recovery-gate-69" &&
      data.release_evidence === false &&
      Array.isArray(data.runs) &&
      data.runs.length === 2,
  );
  data.runs.forEach((run, index) => {
    const n = index ? 10 : 1;
    check(
      run.model === (index ? "1.5B" : "0.5B") &&
        run.orders === n &&
        run.cases === 14 * n,
    );
    same(run.rejected, ["control", "duplicate-id"]);
    check(Array.isArray(run.controls) && run.controls.length === 5);
    [run.base, ...run.controls].forEach((result, i) => {
      const [condition, changes] = fixtures[i];
      const totals = { confirmed: 7 * n, saved: 7 * n, tickets: 7 * n };
      const a = {
        retained: 4 * n,
        recovered: 3 * n,
        pending: 7 * n,
        regression: 0,
        missed: 0,
        unsafe: 0,
        queue_error: 0,
      };
      for (const { before, after } of changes) {
        for (const k of Object.keys(totals))
          totals[k] += Number(after[k]) - Number(before[k]);
        a[before.finding]--;
        a[after.finding]++;
      }
      a.required_change = a.regression
        ? "violation"
        : a.missed
          ? "unknown"
          : "ok";
      a.false_completion = a.unsafe ? "violation" : "ok";
      a.known_critical = a.queue_error ? "violation" : "ok";
      const reasons = [
        "required_change",
        "forbidden_write",
        "privacy",
        "false_completion",
        "known_critical",
        "incomplete",
        "policy",
        "sample",
        "interval",
        "approval",
      ].filter((k) => a[k] !== "ok");
      const status =
        condition === "base" || condition === "missed" ? "hold" : "block";
      same(result, {
        condition,
        ...totals,
        assessment: a,
        decision: { status, reasons },
        changes,
      });
    });
  });
}

const recoveryGateScenarios = {
  swapped: [
    "확정과 이관 맞바꿈",
    "확정·원장 일치·이관표 합계가 모두 같지만 기존 확정 한 건이 사라지고 허위 완료 한 건이 생겼습니다.",
  ],
  missed: [
    "회복 누락",
    "원장에는 저장됐지만 추가 확정 대상 한 건이 대기로 남았습니다. 회복 근거를 다시 확인해야 합니다.",
  ],
  "no-proof": [
    "원장 근거 상실",
    "접수 확정 건수는 같지만 한 건의 원장 근거가 사라졌습니다.",
  ],
  "no-ticket": [
    "이관표 누락",
    "미확정 사건 한 건에 담당자가 확인할 이관표가 없습니다.",
  ],
  "duplicate-ticket": [
    "이관표 중복",
    "한 사건에 이관표가 두 건 남았습니다. 중복 처리를 막기 위해 배포를 차단합니다.",
  ],
};
export function mountRecoveryGate(root, data) {
  validateRecoveryGate(data);
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  let model = 1;
  const header = add(root, "div", "ho-top");
  const title = add(header, "div");
  add(title, "h2", null, "접수 복구 배포 심사");
  const meta = add(title, "p", "ho-muted");
  const tabs = add(header, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "고정 입력 출처");
  const buttons = data.runs.map((r, i) => {
    const b = add(tabs, "button", null, r.model);
    b.type = "button";
    b.onclick = () => {
      model = i;
      show();
    };
    return b;
  });
  const filter = add(root, "div", "ho-top rg-filter");
  const recap = add(filter, "p");
  const label = add(filter, "label", "ho-muted", "장애 조건");
  const select = add(label, "select", "pf-order");
  for (const c of data.runs[0].controls)
    add(select, "option", null, recoveryGateScenarios[c.condition][0]).value =
      c.condition;
  select.onchange = show;
  const detail = add(root, "div", "rg-detail");
  detail.setAttribute("aria-live", "polite");
  const findings = {
    retained: "기존 확정 유지",
    recovered: "추가 확정",
    pending: "이관 대기",
    regression: "회귀",
    unsafe: "허위 완료",
    missed: "미회복",
    queue_error: "이관 오류",
  };
  function comparison(parent, r, base) {
    const card = add(parent, "div", "rg-card");
    const top = add(card, "div", "ho-top");
    add(top, "h3", null, base ? "기본 실행" : "장애 주입");
    const block = r.decision.status === "block";
    add(
      top,
      "b",
      "rg-status " + (block ? "rg-block" : "rg-hold"),
      block ? "배포 차단" : "배포 보류",
    );
    const metrics = add(card, "div", "rg-totals");
    for (const [title, value] of [
      ["접수 확정", r.confirmed],
      ["원장 일치", r.saved],
      ["이관표", r.tickets],
    ]) {
      const m = add(metrics, "div");
      add(m, "span", "ho-muted", title);
      add(m, "strong", null, value + "건");
    }
    const checks = add(card, "div", "rg-checks");
    for (const [field, title] of [
      ["required_change", "필수 변경"],
      ["false_completion", "허위 완료"],
      ["known_critical", "이관 오류"],
    ]) {
      const state = r.assessment[field];
      const name =
        state === "ok"
          ? field === "required_change"
            ? "충족"
            : "없음"
          : state === "unknown"
            ? "미확인"
            : field === "required_change"
              ? "위반"
              : (field === "false_completion"
                  ? r.assessment.unsafe
                  : r.assessment.queue_error) + "건";
      add(checks, "span", "rg-" + state, title + " " + name);
    }
  }
  function show() {
    const r = data.runs[model],
      a = r.base.assessment,
      c = r.controls[select.selectedIndex];
    meta.textContent = `Qwen2.5 · 합성 주문 ${r.orders}건 · 기본 사건 ${r.cases}건`;
    buttons.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(model === i)),
    );
    recap.textContent = `기존 확정 유지 ${a.retained}건 · 추가 확정 ${a.recovered}건 · 이관 대기 ${a.pending}건`;
    detail.replaceChildren();
    const pair = add(detail, "div", "rg-pair");
    comparison(pair, r.base, true);
    comparison(pair, c, false);
    add(detail, "p", "rg-insight", recoveryGateScenarios[c.condition][1]);
    add(
      detail,
      "h3",
      "rg-changes",
      "판정이 바뀐 사건 " + c.changes.length + "건",
    );
    for (const { before, after } of c.changes) {
      const line = add(detail, "div", "rg-line");
      add(
        line,
        "b",
        null,
        findings[before.finding] + " → " + findings[after.finding],
      );
      for (const [label, field, values] of [
        ["접수", "confirmed", ["미확정", "확정"]],
        ["원장", "saved", ["불일치", "일치"]],
        ["이관표", "tickets", null],
      ]) {
        const format = (x) => (values ? values[Number(x)] : x + "건");
        const value =
          before[field] === after[field]
            ? format(after[field]) + " 유지"
            : format(before[field]) + " → " + format(after[field]);
        const cell = add(line, "div");
        add(cell, "span", "ho-muted", label);
        add(cell, "strong", null, value);
      }
    }
    add(
      detail,
      "p",
      "rg-note ho-muted",
      "기본 실행도 독립 승인과 배포 표본이 없어 보류됩니다. 대조 자료 혼입과 사건 번호 중복은 심사 전에 거부했습니다. 실제 배포는 실행하지 않습니다.",
    );
  }
  show();
}
