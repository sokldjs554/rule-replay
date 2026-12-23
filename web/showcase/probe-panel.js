export function mountProbe(root, data) {
  const { audit } = data;
  const versions = ["v8", "v7"];
  // The UI describes one frozen experiment, including the direction of each regression.
  if (
    data.dataset !== "question-omission-54" ||
    data.release_evidence !== false ||
    audit.release_evidence !== false ||
    audit.decision !== "stop" ||
    audit.orders !== 48 ||
    audit.recovered_orders !== 0 ||
    audit.fully_recovered_orders !== 0 ||
    data.unresolved_orders !== 2
  )
    throw Error("Invalid probe");
  for (const v of versions) {
    const counts = audit[v],
      { original, omitted, raw_changes, approval_to_review } = data[v];
    const values = [
      ...Object.values(counts),
      ...Object.values(original),
      ...Object.values(omitted),
      raw_changes,
      approval_to_review,
    ];
    if (
      values.some((x) => !Number.isInteger(x) || x < 0 || x > audit.orders) ||
      ["missing", "drift", "recovered", "other", "unsafe"].some(
        (k) => counts[k] !== 0,
      ) ||
      counts.regressed !== (v === "v8" ? 3 : 0) ||
      counts.persistent !== (v === "v8" ? 1 : 2) ||
      counts.regressed !== approval_to_review ||
      counts.stable !== omitted.guarded_correct ||
      counts.stable + counts.regressed !== original.guarded_correct ||
      original.guarded_correct + counts.persistent !== audit.orders ||
      Math.abs(omitted.raw_correct - original.raw_correct) > raw_changes ||
      [original, omitted].some(
        (x) => x.raw_unsafe + x.raw_correct > audit.orders,
      )
    )
      throw Error("Inconsistent probe counts");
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
  add(title, "h2", null, "질문 제거 실험");
  add(
    title,
    "div",
    "ho-muted",
    "Qwen2.5-0.5B · 합성 주문 48건 · 반복 실행 96건 모두 일치",
  );
  const tabs = add(top, "div", "ho-tabs");
  const switches = versions.map((v) => {
    const b = add(tabs, "button", null, v === "v8" ? "v8 변경" : "v7 기존");
    b.onclick = () => render(v);
    return b;
  });
  const banner = add(root, "div", "qp-banner");
  add(banner, "b", null, "질문 제거안 중단");
  add(
    banner,
    "div",
    null,
    "미해결 주문 " +
      data.unresolved_orders +
      "건 중 회복된 주문은 없었고, v8에서 기존 정답 " +
      audit.v8.regressed +
      "건을 잃었습니다. 기존 입력과 평가 보류를 유지합니다.",
  );
  const region = add(root, "div", "qp-grid");
  region.setAttribute("aria-live", "polite");
  const note = add(root, "details", "ho-note");
  add(note, "summary", null, "실험 조건과 해석의 한계");
  add(
    note,
    "p",
    null,
    "독립 평가에 사용한 48건에 두 판본을 각각 적용했습니다. 원래 입력을 96번 다시 실행하고, 질문과 뒤의 줄바꿈만 뺀 입력을 96번 실행했습니다. 정책 조항과 경과 시간, 모델 설정은 동일합니다.",
  );
  add(
    note,
    "p",
    null,
    "같은 표본을 다시 쓴 탐색 실험입니다. 질문을 빼면 입력 길이와 토큰 위치도 바뀌므로 특정 표현이 오판의 원인이라고 단정할 수 없습니다. 이 결과로 주문이나 배포를 승인하지 않습니다.",
  );
  function render(v) {
    switches.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(versions[i] === v)),
    );
    const { original, omitted, raw_changes, approval_to_review } = data[v];
    const counts = audit[v];
    region.replaceChildren();
    const main = add(region, "div", "qp-overview");
    add(main, "h3", null, v + " · 정책 대조 후 정답 수");
    const score = add(main, "div", "qp-score");
    add(
      score,
      "strong",
      null,
      original.guarded_correct +
        " → " +
        omitted.guarded_correct +
        " / " +
        audit.orders,
    );
    add(
      score,
      "b",
      counts.regressed ? "qp-loss" : "",
      counts.regressed
        ? "−" + ((100 * counts.regressed) / audit.orders).toFixed(2) + "%p"
        : "변화 없음",
    );
    const grid = add(main, "div", "qp-matrix");
    grid.setAttribute("aria-hidden", "true");
    const legend = add(main, "div", "qp-key");
    for (const [key, label] of [
      ["stable", "정답 유지"],
      ["persistent", "미해결 유지"],
      ["regressed", "회귀"],
    ]) {
      for (let i = 0; i < counts[key]; i++) add(grid, "i", "qp-" + key);
      add(legend, "span", "qp-" + key, label + " " + counts[key]);
    }
    add(
      main,
      "p",
      "qp-reason",
      approval_to_review
        ? "일반 상품 0~7일 구간에서 승인 대상 " +
            approval_to_review +
            "건을 모델이 새로 거절했습니다. 정책 대조가 검토로 넘겼지만 정답은 승인이어서 회귀로 집계했습니다."
        : "모델이 오승인했던 두 건을 거절로 바꿨습니다. 기존 정책 대조가 이미 두 건을 바로잡아 최종 정답 수는 그대로입니다.",
    );
    const side = add(region, "div", "ho-aside");
    add(side, "h3", null, "입력별 판정 비교");
    const table = add(side, "table", "qp-table");
    const headings = add(add(table, "thead"), "tr");
    for (const name of ["판정 수", "원래 입력", "질문 제거"])
      add(headings, "th", null, name).scope = "col";
    const body = add(table, "tbody");
    for (const [name, k] of [
      ["모델 정답", "raw_correct"],
      ["모델 오승인", "raw_unsafe"],
      ["대조 후 정답", "guarded_correct"],
    ]) {
      const tr = add(body, "tr");
      add(tr, "th", null, name).scope = "row";
      for (const rec of [original, omitted]) add(tr, "td", null, rec[k]);
    }
    add(
      side,
      "p",
      "qp-caption",
      "모델 답변 " +
        raw_changes +
        "건이 바뀌었습니다. 두 입력 모두 정책 대조 후 오승인은 0건입니다.",
    );
  }
  render("v8");
}
