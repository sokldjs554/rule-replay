export function mountResidual(root, data) {
  const { observed, simulated, v7, v8 } = data;
  const options = [
    ["실측", observed, 0, 0],
    ["v8만 수정", simulated.v8_only, 2, 0],
    ["두 판본 수정", simulated.both, 4, 2],
  ];
  if (
    data.dataset !== "residual-58" ||
    data.release_evidence !== false ||
    data.changed_orders !== 16 ||
    data.changed_correct !== 16 ||
    data.stable_correct !== 30
  )
    throw Error("Invalid residual evidence");
  for (const [v, raw, base, calls] of [
    [v7, 34, 45, 3],
    [v8, 29, 44, 4],
  ]) {
    if (
      v.raw_correct !== raw ||
      v.guarded_correct !== base ||
      v.attempts !== calls ||
      v.diagnoses.correct !== 46 ||
      v.diagnoses.repeat_denial !== 2 ||
      Object.keys(v.diagnoses).length !== 2
    )
      throw Error("Invalid independent trial");
  }
  for (const [, s, gain, orders] of options) {
    if (
      s.release_evidence !== false ||
      s.orders !== 48 ||
      s.repeated_orders !== 2 ||
      s.repeated_cells !== 4 ||
      s.recovered_cells !== gain ||
      s.repaired_orders !== orders ||
      s.remaining !== 4 - gain ||
      s.decision !== (orders ? "retest" : "hold") ||
      [s.regressed, s.unsafe, s.off_scope, s.missing].some((n) => n !== 0)
    )
      throw Error("Inconsistent residual audit");
  }
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "잔여 실패 분석");
  add(title, "div", "ho-muted", "Qwen2.5-0.5B · 새 합성 주문 48건 · 독립 평가");
  add(head, "strong", "rs-status", "배포 보류");
  const layout = add(root, "div", "rs-grid");
  const actual = add(layout, "div");
  add(actual, "h3", null, "처리 단계별 정답 수");
  const chart = add(actual, "div", "rs-chart");
  for (const [label, version] of [
    ["v8 변경", v8],
    ["v7 기존", v7],
  ]) {
    const block = add(chart, "section");
    add(block, "h4", null, label);
    for (const [stage, count] of [
      ["모델 단독", version.raw_correct],
      ["정책 대조", version.guarded_correct],
      ["재질의 후", version.diagnoses.correct],
    ]) {
      const bar = add(block, "div", "rs-bar");
      add(bar, "span", null, stage);
      const meter = add(bar, "progress");
      meter.max = observed.orders;
      meter.value = count;
      meter.setAttribute("aria-label", label + " " + stage);
      add(bar, "strong", null, count + " / " + observed.orders);
    }
  }
  add(
    actual,
    "p",
    "ho-muted",
    "정답 변경 주문 " +
      data.changed_correct +
      "/" +
      data.changed_orders +
      "건, 정답 유지 주문 " +
      data.stable_correct +
      "/" +
      (observed.orders - data.changed_orders) +
      "건에서 두 판본을 모두 맞혔습니다.",
  );
  const side = add(layout, "div", "rs-scenario");
  add(side, "h3", null, "두 판본에서 반복된 거절");
  add(
    side,
    "p",
    null,
    "일반 상품 2건은 반품 기한 안이었지만 두 판본에서 모델이 재질의에도 거절로 답해 검토로 남았습니다. 정답은 승인입니다.",
  );
  const trace = add(side, "div", "rs-trace");
  for (const step of ["최초 거절", "재질의 거절", "최종 검토"]) {
    if (trace.childElementCount) add(trace, "span", null, "→");
    add(trace, "b", null, step);
  }
  add(side, "h3", null, "반복 거절을 승인으로 바꾼다면?");
  const tabs = add(side, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "수정 가정");
  const buttons = options.map(([label], i) => {
    const button = add(tabs, "button", null, label);
    button.type = "button";
    button.onclick = () => select(i);
    return button;
  });
  const summary = add(side, "div", "rs-summary");
  summary.setAttribute("aria-live", "polite");
  function select(i) {
    buttons.forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
    const [, s] = options[i];
    summary.replaceChildren();
    const grid = add(summary, "div", "rs-metrics");
    for (const [name, val] of [
      ["남은 오답", s.remaining + "개"],
      ["회복한 판정", s.recovered_cells + "개"],
      ["완전 회복 주문", s.repaired_orders + "건"],
    ]) {
      const cell = add(grid, "div");
      add(cell, "span", null, name);
      add(cell, "strong", null, val);
    }
    add(
      summary,
      "p",
      null,
      [
        "실측 · 같은 주문 2건에서 v7과 v8이 모두 틀려 오답은 4개입니다.",
        "가정 · v8 판정 2개를 고쳐도 같은 주문의 v7 오답이 남습니다.",
        "가정 · 두 주문 모두 회복하면 독립 재평가 대상입니다. 자동 승인은 적용하지 않습니다.",
      ][i],
    );
  }
  select(0);
  add(
    root,
    "p",
    "ho-muted",
    "실측 기준 재질의 " +
      (v7.attempts + v8.attempts) +
      "회 · 회귀 " +
      observed.regressed +
      "건 · 최종 오승인 " +
      observed.unsafe +
      "건. 수정 가정은 저장된 기록에서만 비교하며 실제 주문과 배포 판정은 바뀌지 않습니다.",
  );
}
