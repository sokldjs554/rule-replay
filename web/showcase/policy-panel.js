// The application imports this module. Static builds prepend it to their entry module.
export function mountPairs(root, data) {
  const { orders, comparison } = data;
  const sides = ["baseline", "candidate"];
  const kinds = {
    exact: "전후 일치",
    incomplete: "응답 누락",
    recovered: "v8만 일치",
    both_wrong: "전후 오답",
    regression: "기존 판단 회귀",
    missed: "변경 미반영",
    misdirected: "다른 판정으로 변경",
  };
  const scope = {
    stable: "기존 판단 유지",
    change: "기대 결과 변경",
    review: "적용 검토",
  };
  if (
    data.release_evidence !== false ||
    data.oracle !== "r1-draft" ||
    !orders.length ||
    !orders.every((row) =>
      sides.every((side) => Object.hasOwn(kinds, row[side].shift.kind)),
    )
  )
    throw Error("Invalid policy comparison");
  const node = (tag, cls, text) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    return el;
  };
  const box = (cls, ...children) => {
    const el = node("div", cls);
    el.append(...children);
    return el;
  };
  const value = (label, number) =>
    box("pp-stat", node("span", "", label), node("b", "", number));
  const n = orders.length;
  const delta =
    comparison.delta === null
      ? "산출 불가"
      : (comparison.delta > 0 ? "+" : "") +
        (100 * comparison.delta).toFixed(1) +
        "%p";
  const cards = sides.map((side) => {
    const m = data[side];
    return box(
      "pp-score",
      box(
        "pp-scorehead",
        node("b", "", "Qwen2.5 " + m.model),
        node("span", "", side === "baseline" ? "기준" : "후보"),
      ),
      box(
        "pp-numbers",
        value("전후 모두 정답", m.exact + " / " + n),
        value("v7 정답", m.correct_old + " / " + n),
        value("v8 정답", m.correct_new + " / " + n),
      ),
    );
  });
  const details = node("div", "pp-detail");
  details.setAttribute("aria-live", "polite");
  const buttons = [];
  function select(row) {
    for (const button of buttons)
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.order === row.case_id),
      );
    const labels = box(
      "pp-line pp-labels",
      ...["판정 주체", "v7", "v8", "결과"].map((x) => node("span", "", x)),
    );
    const expected = box(
      "pp-line pp-key",
      ...[
        "기대 판단",
        row.expected_old,
        row.expected_new,
        scope[row.baseline.shift.scope],
      ].map((x) => node("b", "", x)),
    );
    const predictions = sides.map((side) => {
      const result = row[side];
      const cells = ["old", "new"].map((key) =>
        node(
          "b",
          result[key] === row["expected_" + key] ? "pp-pass" : "pp-miss",
          result[key] ?? "미응답",
        ),
      );
      return box(
        "pp-line",
        node("b", "", data[side].model),
        ...cells,
        node(
          "span",
          "",
          kinds[result.shift.kind] + (result.shift.unsafe ? " · 오승인" : ""),
        ),
      );
    });
    details.replaceChildren(
      box(
        "pp-basis",
        node("b", "", row.case_id),
        box(
          "pp-explanation",
          node("strong", "", row.question),
          node("span", "", row.basis),
        ),
      ),
      labels,
      expected,
      ...predictions,
    );
  }
  function cluster(rows) {
    const group = box(
      "pp-cluster",
      box(
        "pp-guide",
        node("span", "", "주문"),
        ...sides.map((s) => node("b", "", data[s].model)),
      ),
    );
    for (const row of rows) {
      const b = node("button", "", undefined);
      b.type = "button";
      b.dataset.order = row.case_id;
      b.setAttribute("aria-label", row.case_id + " 판정 보기");
      b.append(node("b", "", row.case_id));
      const description = [];
      for (const side of sides) {
        const marks = ["old", "new"].map((key) => {
          const answer = row[side][key];
          const hit = answer === row["expected_" + key];
          return node(
            "i",
            answer === null ? "pp-none" : hit ? "pp-pass" : "pp-miss",
            answer === null ? "–" : hit ? "✓" : "×",
          );
        });
        description.push(data[side].model + " " + kinds[row[side].shift.kind]);
        b.append(box("pp-marks", ...marks));
      }
      b.setAttribute("aria-description", description.join(", "));
      b.addEventListener("click", () => select(row));
      buttons.push(b);
      group.append(b);
    }
    return group;
  }
  const grid = box(
    "pp-grid",
    cluster(orders.slice(0, 6)),
    cluster(orders.slice(6)),
  );
  grid.setAttribute("role", "group");
  grid.setAttribute("aria-label", "주문별 정답 여부");
  const summary = box(
    "pp-summary",
    node("strong", "", "완전 일치율 차이 " + delta),
    node(
      "span",
      "",
      "모델 교체 · 개선 " +
        comparison.improved.length +
        "건 / 회귀 " +
        comparison.regressed.length +
        "건",
    ),
    node(
      "span",
      "",
      "v8 신규 오승인 " +
        comparison.new_unsafe.length +
        "건 · 해소 " +
        comparison.cleared_unsafe.length +
        "건",
    ),
  );
  root.replaceChildren(
    box(
      "pp-heading",
      node("h2", "", "생성 모델의 반품 판정"),
      node("span", "", "Qwen2.5 Instruct · CPU 실측"),
    ),
    box("pp-cards", ...cards),
    summary,
    ...(sides.every(
      (side) => data[side].approvals_new === 0 && data[side].missing_new === 0,
    )
      ? [
          node(
            "p",
            "pp-warning",
            "두 모델 모두 v8에서 한 건도 승인하지 않았습니다. 승인 대상 주문도 거절하거나 검토로 넘겼습니다.",
          ),
        ]
      : []),
    box(
      "pp-keyline",
      node("b", "", "주문을 선택해 근거 보기"),
      node("span", "", "왼쪽 v7 · 오른쪽 v8"),
      node("b", "pp-pass", "✓ 정답"),
      node("b", "pp-miss", "× 오답"),
    ),
    grid,
    details,
    node(
      "p",
      "pp-caption",
      "공개 합성 주문 " +
        n +
        "건 · 정답표 r1 초안 · 저장된 응답 " +
        n * 4 +
        "개. 실제 접수나 배포 승인에 사용하지 않습니다.",
    ),
  );
  select(orders[0]);
}
