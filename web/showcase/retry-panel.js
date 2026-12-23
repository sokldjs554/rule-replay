export function mountRetry(root, data) {
  const { results } = data;
  const versions = ["v8", "v7"];
  if (
    data.dataset !== "selective-retry-56" ||
    data.release_evidence !== false ||
    results.release_evidence !== false ||
    results.decision !== "retest" ||
    results.retried_orders !== 2 ||
    results.fully_recovered_orders !== results.retried_orders ||
    data.original_input !== 20076 ||
    data.original_output !== 576
  )
    throw Error("Invalid retry experiment");
  for (const v of versions) {
    const c = results[v],
      usage = data[v];
    if (
      c.n !== 48 ||
      c.after_correct !== c.n ||
      c.before_correct !== (v === "v8" ? 47 : 46) ||
      c.recovered !== c.n - c.before_correct ||
      c.attempts !== c.recovered ||
      [c.regressed, c.unsafe, c.violations, c.missing].some((n) => n !== 0) ||
      usage.blanket_correct !== (v === "v8" ? 46 : 48) ||
      usage.skipped_regressions !== c.n - usage.blanket_correct ||
      usage.skipped_new_unsafe !== 1 ||
      usage.extra_input !== (v === "v8" ? 215 : 426) ||
      usage.extra_output !== 6 * c.attempts
    )
      throw Error("Inconsistent retry counts");
  }

  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  const top = add(root, "div", "ho-top");
  const title = add(top, "div");
  add(title, "h2", null, "선택적 재질의");
  add(
    title,
    "div",
    "ho-muted",
    "Qwen2.5-0.5B · 합성 주문 48건 · 고정 응답 재생",
  );
  const tabs = add(top, "div", "ho-tabs");
  const buttons = versions.map((v) => {
    const b = add(tabs, "button", null, v === "v8" ? "v8 변경" : "v7 기존");
    b.onclick = () => render(v);
    return b;
  });
  const totalCalls = results.v7.attempts + results.v8.attempts;
  const banner = add(root, "div", "rt-banner");
  add(banner, "b", null, "독립 재평가 후보");
  add(
    banner,
    "div",
    null,
    "두 판본에서 총 " +
      totalCalls +
      "회 다시 물어 미해결 주문 " +
      results.fully_recovered_orders +
      "건을 모두 회복했습니다. 기존 표본을 재사용해 배포는 보류합니다.",
  );
  const body = add(root, "div");
  body.setAttribute("aria-live", "polite");
  const more = add(root, "details", "ho-note");
  add(more, "summary", null, "두 판본의 추가 토큰과 평가 범위");
  const extraIn = data.v7.extra_input + data.v8.extra_input;
  const extraOut = data.v7.extra_output + data.v8.extra_output;
  const fmt = (n) => n.toLocaleString("ko-KR");
  add(
    more,
    "p",
    null,
    "같은 주문을 v7과 v8로 각각 평가했습니다. 주문 한 건은 두 판본 모두에서 다시 물었기 때문에, 재질의 횟수와 회복한 주문 수가 다릅니다.",
  );
  add(
    more,
    "p",
    null,
    "원래 입력 " +
      fmt(data.original_input) +
      "토큰과 출력 " +
      fmt(data.original_output) +
      "토큰에 입력 " +
      extraIn +
      "토큰과 출력 " +
      extraOut +
      "토큰을 더해 총 " +
      fmt(data.original_input + data.original_output + extraIn + extraOut) +
      "토큰입니다. 고정 응답을 바탕으로 계산한 모의 사용량입니다.",
  );
  add(
    more,
    "p",
    null,
    "기한 안인데 거절한 경우에만 비교식을 넣어 한 번 더 묻습니다. 새 승인도 정책과 대조하며, 응답이 없으면 검토를 유지합니다. 모든 판정이 끝난 뒤 정답표와 비교했습니다. 실제 주문 처리는 변경하지 않았습니다.",
  );

  function render(v) {
    buttons.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(v === versions[i])),
    );
    const c = results[v],
      usage = data[v];
    body.replaceChildren();
    const cards = add(body, "div", "dl-cards");
    for (const [label, value, detail] of [
      [
        "최종 정답",
        c.before_correct + " → " + c.after_correct,
        "+" + c.recovered + "건",
      ],
      ["다시 물은 횟수", c.attempts + " / " + c.n, "회"],
      ["추가 토큰", usage.extra_input + usage.extra_output, "개"],
    ]) {
      const card = add(cards, "div", "dl-card");
      add(card, "span", "ho-muted", label);
      add(card, "strong", null, value);
      add(card, "b", label === "최종 정답" ? "dl-gain" : "ho-muted", detail);
    }
    const grid = add(body, "div", "dl-grid");
    const left = add(grid, "div");
    add(left, "h3", null, "처리 방식별 최종 정답");
    const table = add(left, "table", "dl-table");
    const header = add(add(table, "thead"), "tr");
    for (const name of ["방식", "정답", "회복", "회귀"])
      add(header, "th", null, name).scope = "col";
    const rows = add(table, "tbody");
    for (const [label, score, gain, loss] of [
      ["원래 처리", c.before_correct, "—", "—"],
      [
        "비교식 일괄 적용",
        usage.blanket_correct,
        usage.blanket_correct - c.before_correct + usage.skipped_regressions,
        usage.skipped_regressions,
      ],
      ["선택적 재질의", c.after_correct, c.recovered, c.regressed],
    ]) {
      const row = add(rows, "tr");
      add(row, "th", null, label).scope = "row";
      add(row, "td", null, score + " / " + c.n);
      add(row, "td", gain > 0 ? "dl-gain" : null, gain);
      add(row, "td", loss > 0 ? "dl-loss" : null, loss);
    }
    add(
      left,
      "div",
      "ho-muted",
      "정책 대조 후 기준 · 회복과 회귀는 원래 처리와 비교",
    );
    const right = add(grid, "div", "ho-aside");
    add(
      right,
      "h3",
      null,
      v === "v8" ? "기존 승인 2건을 지킨 이유" : "같은 정답 수, 다른 호출 범위",
    );
    add(
      right,
      "p",
      null,
      v === "v8"
        ? "일괄 적용 때 검토로 바뀐 두 건은 처음부터 승인이었습니다. 이번에는 그대로 두고, 기한 안의 거절 한 건만 다시 물었습니다."
        : "두 방식 모두 48건을 맞혔습니다. 기한 안의 거절 두 건만 다시 물어, 기한 초과 주문에 새 오승인이 생겼던 응답은 사용하지 않았습니다.",
    );
    add(
      right,
      "p",
      "dl-foot",
      "재질의 " +
        c.attempts +
        "회에 입력 " +
        usage.extra_input +
        "토큰과 출력 " +
        usage.extra_output +
        "토큰을 추가로 사용한 것으로 계산했습니다.",
    );
    add(
      right,
      "b",
      "dl-safe",
      "오승인 " +
        c.unsafe +
        "건 · 규칙 위반 " +
        c.violations +
        "건 · 누락 " +
        c.missing +
        "건",
    );
  }
  render("v8");
}
