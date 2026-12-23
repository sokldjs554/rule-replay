export function mountHoldout(root, data) {
  const r = data.results;
  const labels = {
    general_0_7: "일반 0~7일",
    general_8_14: "일반 8~14일",
    general_15_plus: "일반 15일 이상",
    transition: "시행 전 구매",
    fresh_to_48h: "신선 48시간 이내",
    fresh_after_48h: "신선 48시간 초과",
  };
  // Explanations apply only to this frozen round.
  const versions = ["v8", "v7"];
  const countFields = [
    "before_correct",
    "after_correct",
    "improved",
    "unresolved",
    "unsafe_before",
    "unsafe_after",
    "promoted",
    "regressed",
    "missing",
  ];
  if (
    data.dataset !== "return-holdout-53" ||
    data.primary !== "v8" ||
    data.release_evidence !== false ||
    r.release_evidence !== false ||
    r.decision !== "hold" ||
    data.unresolved_orders !== 2 ||
    data.denied_to_review !== 3 ||
    r.segments.length !== 6 ||
    r.segments.some(({ group }, i) => group !== Object.keys(labels)[i])
  )
    throw Error("Invalid holdout");
  for (const v of versions) {
    const total = r[v];
    const slices = r.segments.map((s) => s[v]);
    if (
      total.n !== 48 ||
      total.unresolved !== (v === "v8" ? 1 : 2) ||
      slices[0].unresolved !== total.unresolved ||
      countFields.some(
        (k) => total[k] !== slices.reduce((sum, m) => sum + m[k], 0),
      ) ||
      slices.some(
        (m) =>
          m.n !== 8 ||
          countFields.some(
            (k) => !Number.isInteger(m[k]) || m[k] < 0 || m[k] > 8,
          ) ||
          m.after_correct !== m.before_correct + m.improved ||
          m.after_correct + m.unresolved !== 8 ||
          m.missing ||
          m.promoted ||
          m.regressed ||
          m.unsafe_after,
      )
    )
      throw Error("Inconsistent counts");
  }
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = "ho-" + cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  let version = data.primary;
  let selected = 0;
  const top = add(root, "div", "top");
  const title = add(top, "div");
  add(title, "h2", null, "반품 독립 평가");
  add(title, "div", "muted", data.model + " · 합성 주문 48건");
  const tabs = add(top, "div", "tabs");
  const switches = versions.map((v) => {
    const b = add(tabs, "button", null, v === "v8" ? "v8 변경" : "v7 기존");
    b.onclick = () => {
      version = v;
      render();
    };
    return b;
  });
  const metrics = add(root, "div", "metrics");
  const body = add(root, "div", "body");
  const chart = add(body, "div");
  const head = add(chart, "div", "top");
  add(head, "h3", null, "구간별 정답 수");
  const key = add(head, "div", "key");
  for (const [k, label] of [
    ["kept", "기존 정답"],
    ["gain", "개선"],
    ["miss", "미해결"],
  ])
    add(key, "span", k, label);
  const rows = r.segments.map(({ group }, i) => {
    const row = add(chart, "button", "row");
    add(row, "b", null, labels[group]);
    const blocks = add(row, "div", "blocks");
    blocks.setAttribute("aria-hidden", "true");
    const numbers = add(row, "b");
    row.onclick = () => {
      selected = i;
      detail();
    };
    return { row, blocks, numbers };
  });
  const aside = add(body, "div", "aside");
  aside.setAttribute("aria-live", "polite");
  const note = add(root, "details", "note");
  add(note, "summary", null, "평가 방법과 95% 신뢰구간");
  const stats = add(note, "p");
  add(
    note,
    "p",
    null,
    "검토자 두 명의 판정과 이견 조정으로 정답을 확정했습니다. 판본마다 같은 주문 48건을 짝지어 비교했고, 주 평가 대상은 v8입니다. 구간마다 8건씩 뽑은 합성 표본이므로 실제 주문 분포나 운영 성능을 추정할 수 없습니다.",
  );
  const delta = (m) => m.before_correct + " → " + m.after_correct;
  const pct = (x) => (x * 100).toFixed(2) + "%";
  function detail() {
    rows.forEach(({ row }, i) =>
      row.setAttribute("aria-pressed", String(i === selected)),
    );
    const s = r.segments[selected],
      m = s[version];
    const notes = {
      general_0_7:
        "모델이 기한 안의 반품을 거절했습니다. 정책 대조는 새 승인을 만들 수 없어 검토로 넘겼고, 정답인 승인에는 이르지 못했습니다.",
      general_8_14:
        version === "v7"
          ? "7일 기한을 넘긴 오승인을 거절로 바로잡았습니다."
          : "기한이 14일로 늘어난 구간입니다. 모델이 처음부터 8건 모두 맞혔습니다.",
      general_15_plus:
        "두 판본 모두 기한을 넘긴 구간입니다. 오승인 한 건을 거절로 바로잡았습니다.",
      transition:
        version === "v8"
          ? "새 정책이 적용되는지 불분명해 8건을 모두 검토로 돌렸습니다. 이 구간의 정답은 검토입니다."
          : "기존 정책에 따라 기한을 넘긴 오승인을 거절로 바로잡았습니다.",
      fresh_to_48h:
        "48시간까지는 반품 기한 안에 있습니다. 기존 정답을 모두 유지했습니다.",
      fresh_after_48h:
        "신선 상품에는 일반 상품의 연장 기한을 적용하지 않습니다. 48시간을 넘긴 오승인 8건을 거절로 바로잡았습니다.",
    };
    aside.replaceChildren();
    add(aside, "div", "muted", version + " · " + labels[s.group]);
    add(aside, "h3", null, "정답 " + delta(m) + "건");
    add(aside, "p", null, notes[s.group]);
    add(
      aside,
      "div",
      "result",
      "개선 " + m.improved + "건  ·  미해결 " + m.unresolved + "건",
    );
    add(
      aside,
      "div",
      "gate",
      "평가 보류 · 두 판본에서 중복을 제외한 주문 " +
        data.unresolved_orders +
        "건이 미해결입니다. 이 결과로 배포를 승인할 수 없습니다.",
    );
  }
  function render() {
    switches.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(versions[i] === version)),
    );
    const m = r[version];
    metrics.replaceChildren();
    for (const [label, value, sub] of [
      [
        "정답 수",
        delta(m) + " / " + m.n,
        pct(m.before_correct / m.n) + " → " + pct(m.after_correct / m.n),
      ],
      [
        "정답률 변화",
        "+" + pct(m.delta) + "p",
        "개선 " + m.improved + "건 · 회귀 " + m.regressed + "건",
      ],
      [
        "오승인",
        m.unsafe_before + " → " + m.unsafe_after,
        "신규 승인 " + m.promoted + "건",
      ],
      [
        "평가 보류",
        "미해결 " + m.unresolved + "건",
        "미응답 " + m.missing + "건",
      ],
    ]) {
      const tile = add(metrics, "div", "tile");
      add(tile, "div", "muted", label);
      add(tile, "strong", null, value);
      add(tile, "div", "muted", sub);
    }
    rows.forEach(({ numbers, blocks }, i) => {
      const score = r.segments[i][version];
      numbers.textContent = delta(score);
      blocks.replaceChildren();
      for (let j = 0; j < score.n; j++)
        add(
          blocks,
          "i",
          j < score.before_correct
            ? "kept"
            : j < score.after_correct
              ? "gain"
              : "miss",
        );
    });
    const interval = (ci) => ci.map(pct).join("~");
    stats.textContent =
      version +
      " · Wilson 95% 신뢰구간은 대조 전 " +
      interval(m.before_ci) +
      ", 대조 후 " +
      interval(m.after_ci) +
      "입니다. 양측 정확 McNemar 검정 p = " +
      m.p_exact.toFixed(8) +
      ".";
    detail();
  }
  render();
}
