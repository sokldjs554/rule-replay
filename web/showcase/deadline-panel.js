export function mountDeadline(root, data) {
  const { results } = data;
  const { audit, segments } = results;
  const versions = ["v8", "v7"];
  const names = {
    before: "기한 전",
    equal: "기한과 같음",
    after: "기한 초과",
    uncertain: "적용 불확실",
  };
  const bands = Object.keys(names);
  const counts = [
    "raw_gains",
    "raw_losses",
    "guarded_gains",
    "guarded_losses",
    "masked_losses",
    "new_unsafe",
    "unscored",
  ];
  const valid = (n) => Number.isInteger(n) && n >= 0 && n <= 48;
  if (
    data.dataset !== "deadline-comparison-55" ||
    [data, results, audit].some((x) => x.release_evidence !== false) ||
    audit.orders !== 48 ||
    results.decision !== "stop" ||
    audit.decision !== "stop" ||
    audit.recovered_orders !== 2 ||
    audit.fully_recovered_orders !== 2 ||
    results.risk_orders !== 2 ||
    segments.length !== 7
  )
    throw Error("Invalid deadline comparison");
  for (const v of versions) {
    const slices = segments.filter((s) => s.version === v);
    const sum = (k) => slices.reduce((n, s) => n + s[k], 0);
    const { original, assisted, approval_to_review } = data[v];
    const a = audit[v];
    if (
      slices.length !== (v === "v8" ? 4 : 3) ||
      sum("n") !== audit.orders ||
      slices.some(
        (s, i) =>
          s.band !== bands[i] ||
          !valid(s.n) ||
          !s.n ||
          counts.some((k) => !valid(s[k]) || s[k] > s.n) ||
          s.raw_gains + s.raw_losses > s.n ||
          s.guarded_gains + s.guarded_losses > s.n ||
          s.masked_losses > s.raw_losses,
      ) ||
      [
        ...Object.values(original),
        ...Object.values(assisted),
        ...Object.values(a),
      ].some((n) => !valid(n)) ||
      sum("unscored") ||
      a.unsafe !== 0 ||
      a.missing !== 0 ||
      a.drift !== 0 ||
      a.regressed !== (v === "v8" ? 2 : 0) ||
      approval_to_review !== a.regressed ||
      a.recovered !== (v === "v8" ? 1 : 2) ||
      sum("guarded_gains") !== a.recovered ||
      sum("guarded_losses") !== a.regressed ||
      a.stable + a.regressed !== original.guarded_correct ||
      a.stable + a.recovered !== assisted.guarded_correct ||
      original.raw_correct + sum("raw_gains") - sum("raw_losses") !==
        assisted.raw_correct ||
      original.raw_unsafe + original.raw_correct > 48 ||
      assisted.raw_unsafe + assisted.raw_correct > 48 ||
      sum("new_unsafe") !== 1 ||
      slices.at(-1).new_unsafe !== 1 ||
      sum("masked_losses") !== (v === "v8" ? 0 : 1)
    )
      throw Error("Inconsistent deadline counts");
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
  add(title, "h2", null, "기한 비교식 실험");
  add(
    title,
    "div",
    "ho-muted",
    "Qwen2.5-0.5B · 합성 주문 48건 · 원래 입력 → 비교식 추가",
  );
  const tabs = add(top, "div", "ho-tabs");
  const buttons = versions.map((v) => {
    const b = add(tabs, "button", null, v === "v8" ? "v8 변경" : "v7 기존");
    b.onclick = () => render(v);
    return b;
  });
  const stop = add(root, "div", "qp-banner");
  add(stop, "b", null, "비교식 적용 중단");
  add(
    stop,
    "div",
    null,
    "기존 미해결 주문 " +
      audit.fully_recovered_orders +
      "건을 모두 회복했지만, v8에서 다른 주문 " +
      audit.v8.regressed +
      "건을 새로 잘못 판단했습니다. 원래 입력을 유지합니다.",
  );
  const body = add(root, "div");
  body.setAttribute("aria-live", "polite");
  const note = add(root, "details", "ho-note");
  add(note, "summary", null, "실험 조건과 집계 기준");
  add(
    note,
    "p",
    null,
    "같은 주문과 질문에 경과량과 기한을 비교한 한 줄만 추가했습니다. 예를 들어 3일과 7일이면 ‘3 < 7’을 제공합니다. 비교식에는 승인 여부를 넣지 않았습니다. 두 판본의 원래 입력을 반복한 96건은 모두 기존 응답과 일치했습니다.",
  );
  add(
    note,
    "p",
    null,
    "개선은 오답에서 정답으로, 회귀는 정답에서 오답으로 바뀐 건수입니다. 모델이 새로 낸 오승인은 다른 오답에서 바뀐 경우도 포함합니다. 두 판본에서 추가 위험이 확인된 주문은 중복을 제외하고 " +
      results.risk_orders +
      "건입니다.",
  );
  add(
    note,
    "p",
    null,
    "독립 평가에 사용한 표본을 다시 분석했습니다. 계산 지원과 입력 길이가 함께 바뀌었으므로 모델 자체의 성능 개선으로 해석할 수 없습니다. 기존 평가 보류와 주문 처리를 유지합니다.",
  );
  function render(v) {
    buttons.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(versions[i] === v)),
    );
    body.replaceChildren();
    const { original, assisted } = data[v];
    const cards = add(body, "div", "dl-cards");
    for (const [name, k] of [
      ["모델 정답", "raw_correct"],
      ["정책 대조 후 정답", "guarded_correct"],
      ["모델 오승인", "raw_unsafe"],
    ]) {
      const card = add(cards, "div", "dl-card");
      add(card, "span", "ho-muted", name);
      add(card, "strong", null, original[k] + " → " + assisted[k]);
      const diff = assisted[k] - original[k];
      add(
        card,
        "b",
        (k === "raw_unsafe" ? -diff : diff) > 0 ? "dl-gain" : "dl-loss",
        (diff > 0 ? "+" : "−") + Math.abs(diff) + "건",
      );
    }
    const grid = add(body, "div", "dl-grid");
    const left = add(grid, "div");
    add(left, "h3", null, "구간별 정답 변화");
    const table = add(left, "table", "dl-table");
    const head = add(add(table, "thead"), "tr");
    for (const name of ["구간", "주문", "모델", "대조 후", "새 오승인"])
      add(head, "th", null, name).scope = "col";
    const rows = add(table, "tbody");
    for (const s of segments.filter((s) => s.version === v)) {
      const row = add(rows, "tr");
      add(row, "th", null, names[s.band]).scope = "row";
      add(row, "td", null, s.n);
      for (const prefix of ["raw", "guarded"]) {
        const cell = add(row, "td");
        const g = s[prefix + "_gains"],
          l = s[prefix + "_losses"];
        add(cell, "span", g ? "dl-gain" : null, "+" + g);
        add(cell, "span", l ? "dl-loss" : null, "−" + l);
      }
      add(row, "td", s.new_unsafe ? "dl-loss" : null, s.new_unsafe);
    }
    add(
      left,
      "div",
      "ho-muted",
      "+ 개선 · − 회귀 · 새 오승인은 정책 대조 전 기준",
    );
    const right = add(grid, "div", "ho-aside");
    add(
      right,
      "h3",
      null,
      v === "v8"
        ? "모델 정답이 늘어도 생긴 회귀"
        : "최종 정답 수에 가려진 오승인",
    );
    add(
      right,
      "p",
      null,
      v === "v8"
        ? "기한 전 주문 1건을 회복했지만, 모델이 기존 승인 2건을 거절했습니다. 정책 대조가 두 건을 검토로 넘겨 최종 정답은 1건 줄었습니다."
        : "모델이 기한을 초과한 주문 1건을 거절에서 승인으로 바꿨습니다. 정책 대조가 이 오승인을 거절로 고쳐 최종 48건은 모두 정답입니다.",
    );
    add(
      right,
      "p",
      "dl-foot",
      v === "v8"
        ? "적용이 불확실한 주문 1건은 거절에서 승인으로 바뀌었습니다. 둘 다 오답이어서 모델 회귀에는 잡히지 않습니다. 대조 후에는 검토로 바로잡혔습니다."
        : "기한 전 주문 2건이 회복됐습니다. 기한 초과 구간의 모델 개선 15건은 원래 입력에서도 정책 대조 후 정답이었습니다.",
    );
    add(
      right,
      "b",
      "dl-safe",
      "비교식 추가 후 최종 오승인 " + audit[v].unsafe + "건",
    );
  }
  render("v8");
}
