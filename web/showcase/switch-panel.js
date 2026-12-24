// This narrative belongs to one fixed run. Check the full public projection
// before displaying any result, including rows outside the selected stage.
function validateSwitch({ dataset, audit, comparisons, release_evidence }) {
  function check(ok) {
    if (!ok) throw Error("Inconsistent model switch evidence");
  }
  check(
    dataset === "model-switch-62" &&
      release_evidence === false &&
      audit.release_evidence === false &&
      audit.decision === "no_gain" &&
      [audit.gained, audit.lost, audit.missing].every((x) => x === 0) &&
      audit.reference_retries === 1 &&
      audit.challenger_retries === 10 &&
      audit.by_shadow === 16 &&
      audit.by_final === 7,
  );
  const margins = [
    3, 4, 6, 8, 10, 15, 30, 59, 61, 90, 120, 300, 900, 1800, 3599, 10800,
  ];
  check(Array.isArray(comparisons) && comparisons.length === margins.length);
  function step(s, original, reply, shadow, final) {
    check(
      s.original === original &&
        s.reply === reply &&
        s.called === (reply !== null) &&
        s.shadow === shadow &&
        s.candidate === final,
    );
  }
  comparisons.forEach(({ seconds: s, reference: a, challenger: b }, i) => {
    check(s === margins[i] && a.conflict === null && b.conflict === null);
    step(
      a.inside,
      s === 15 ? "거절" : "승인",
      s === 15 ? "승인" : null,
      "승인",
      "승인",
    );
    step(
      a.outside,
      [6, 15, 300, 10800].includes(s) ? "거절" : "승인",
      null,
      "거절",
      "거절",
    );
    const repeated = [59, 120, 300, 900, 1800, 3599, 10800].includes(s);
    const retry = repeated || [10, 30, 90].includes(s);
    step(
      b.inside,
      retry ? "거절" : "승인",
      repeated ? "거절" : retry ? "승인" : null,
      repeated ? "검토" : "승인",
      "승인",
    );
    step(b.outside, "거절", null, "거절", "거절");
  });
  function table(t, both, ref, alt, neither, unsafe) {
    check(
      t.both === both &&
        t.reference_only === ref &&
        t.challenger_only === alt &&
        t.neither === neither &&
        t.reference_unsafe === unsafe &&
        t.challenger_unsafe === 0,
    );
  }
  table(audit.raw, 1, 2, 5, 8, 12);
  table(audit.shadow, 9, 7, 0, 0, 0);
  table(audit.final, 16, 0, 0, 0, 0);
}

export function mountSwitch(root, data) {
  validateSwitch(data);
  const { audit, comparisons } = data;
  const models = [
    ["reference", "0.5B"],
    ["challenger", "1.5B"],
  ];
  const stages = [
    ["raw", "original", "최초 응답"],
    ["shadow", "shadow", "기존 판정"],
    ["final", "candidate", "근거 대조 후"],
  ];
  const add = (parent, tag, cls, text) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  };
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "모델 교체 비교");
  add(
    title,
    "p",
    "ho-muted",
    "Qwen2.5 · 신선식품 48시간 기준 · 합성 주문 16쌍",
  );
  const tabs = add(head, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "비교 단계");
  const stats = add(root, "div");
  stats.setAttribute("aria-live", "polite");
  const chart = add(root, "div", "ho-top");
  add(chart, "h3", null, "시간 차이별 정답 비교");
  add(
    chart,
    "p",
    "ho-muted",
    "마감 전 승인과 마감 후 거절을 모두 맞히면 정답입니다.",
  );
  const grid = add(root, "div", "ms-grid");
  grid.setAttribute("role", "group");
  grid.setAttribute("aria-label", "마감 전후 시간 차이");
  const detail = add(root, "div", "ms-detail");
  detail.setAttribute("aria-live", "polite");
  const note = add(root, "div", "bd-decision");
  add(note, "b", "cr-state", "교체 보류");
  add(
    note,
    "span",
    null,
    "두 모델의 최초 응답이 달랐던 " +
      (audit.by_shadow + audit.by_final) +
      "건 중 " +
      audit.by_shadow +
      "건은 기존 판정에서, " +
      audit.by_final +
      "건은 근거 대조 후에 같은 정답에 도달했습니다. 최종 정답 증가와 손상은 모두 0건입니다.",
  );
  let stage = 0;
  let selected = comparisons.findIndex((row) => row.seconds === 59);
  function time(s) {
    if (s % 3600 === 0) return s / 3600 + "시간";
    if (s % 60 === 0) return s / 60 + "분";
    return s + "초";
  }
  const buttons = stages.map(([, , label], i) => {
    const btn = add(tabs, "button", null, label);
    btn.type = "button";
    btn.onclick = () => {
      stage = i;
      render();
    };
    return btn;
  });
  const options = comparisons.map((row, i) => {
    const btn = add(grid, "button");
    btn.type = "button";
    btn.onclick = () => {
      selected = i;
      inspect();
    };
    add(btn, "span", null, time(row.seconds));
    const marks = models.map(() => add(btn, "span"));
    return { btn, marks };
  });
  function inspect() {
    options.forEach(({ btn }, i) =>
      btn.setAttribute("aria-pressed", String(i === selected)),
    );
    detail.replaceChildren();
    const row = comparisons[selected];
    const [, field, label] = stages[stage];
    add(detail, "h3", null, "마감 " + time(row.seconds) + " 전후 · " + label);
    const table = add(detail, "table", "ms-table");
    table.setAttribute("aria-label", "선택한 신청의 모델별 판정");
    const header = add(add(table, "thead"), "tr");
    for (const text of ["신청 시점", "0.5B", "1.5B", "정답"])
      add(header, "th", null, text).scope = "col";
    const body = add(table, "tbody");
    for (const [side, when, expected] of [
      ["inside", "마감 전", "승인"],
      ["outside", "마감 후", "거절"],
    ]) {
      const tr = add(body, "tr");
      add(tr, "th", null, when).scope = "row";
      for (const [key] of models) {
        const value = row[key][side][field];
        add(
          add(tr, "td"),
          "span",
          value === expected ? "bd-ok" : "bd-error",
          value,
        );
      }
      add(tr, "td", null, expected);
    }
    const retry = models.map(
      ([key, name]) => name + " " + (row[key].inside.reply ?? "미실행"),
    );
    add(detail, "p", "ho-muted", "마감 전 재질의 기록 · " + retry.join(" / "));
  }
  function render() {
    const [key, field] = stages[stage];
    const counts = audit[key];
    buttons.forEach((btn, i) =>
      btn.setAttribute("aria-pressed", String(i === stage)),
    );
    stats.replaceChildren();
    const descriptions = [
      "정책 검사를 거치기 전, 모델이 처음 내린 판정입니다.",
      "기한 초과 오승인을 차단하고 기한 안에 거절된 신청만 한 번 더 물었습니다.",
      "두 번 거절된 신청은 원자료와 실행 기록을 대조해 기한을 다시 확인했습니다.",
    ];
    add(stats, "p", "ms-explain", descriptions[stage]);
    const cards = add(stats, "div", "ms-cards");
    for (const [model, label] of models) {
      const card = add(cards, "div", "ho-tile");
      const line = add(card, "div", "ho-top");
      add(
        line,
        "b",
        null,
        label + (model === "reference" ? " · 기준" : " · 후보"),
      );
      add(
        line,
        "strong",
        null,
        counts.both + counts[model + "_only"] + " / 16쌍",
      );
      add(
        card,
        "p",
        null,
        "기한 초과 오승인 " + counts[model + "_unsafe"] + "건",
      );
      const early = comparisons.filter(
        (row) => row[model].inside[field] !== "승인",
      ).length;
      add(card, "p", "ms-early", "기한 내 미승인 " + early + "건");
      add(
        card,
        "p",
        "ho-muted",
        "전체 재질의 " + audit[model + "_retries"] + "회",
      );
    }
    add(
      stats,
      "p",
      "ms-summary",
      "둘 다 정답 " +
        counts.both +
        "쌍 · 0.5B만 " +
        counts.reference_only +
        "쌍 · 1.5B만 " +
        counts.challenger_only +
        "쌍 · 둘 다 오답 " +
        counts.neither +
        "쌍",
    );
    options.forEach(({ btn, marks }, i) => {
      const row = comparisons[i];
      const labels = models.map(([model, name], k) => {
        const pair = row[model];
        const ok =
          pair.inside[field] === "승인" && pair.outside[field] === "거절";
        marks[k].textContent = name + (ok ? " ✓" : " ×");
        marks[k].className = ok ? "ms-hit" : "ms-miss";
        return name + (ok ? " 정답" : " 오답");
      });
      btn.setAttribute(
        "aria-label",
        time(row.seconds) + " · " + labels.join(", "),
      );
    });
    inspect();
  }
  render();
}
