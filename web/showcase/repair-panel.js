// Shared by the app and the static showcase. Only the Python report decides the outcome.
export function mountRepairs(root, data) {
  const actions = { block: "차단", hold: "보류", candidate: "후보" };
  const approvals = {
    recovered: "승인 회복",
    still_missed: "승인 누락 지속",
    kept: "승인 유지",
    lost: "승인 누락 발생",
    unknown: "회복 여부 미확인",
    not_eligible: "승인 대상 아님",
  };
  if (
    data.release_evidence !== false ||
    data.oracle !== "r1-draft" ||
    data.dataset !== "returns-dev-01" ||
    data.models.length !== 2 ||
    !data.models.every(
      ({ model, summary: s, orders }, i) =>
        model === ["0.5B", "1.5B"][i] &&
        Object.hasOwn(actions, s.action) &&
        orders.length > 0 &&
        new Set(orders.map((o) => o.trial.before.case_id)).size ===
          orders.length &&
        orders.every(
          ({ trial: { before, after }, effect }) =>
            before.case_id === after.case_id &&
            before.expected_old === after.expected_old &&
            before.expected_new === after.expected_new &&
            Object.hasOwn(approvals, effect.approval),
        ),
    )
  )
    throw Error("Invalid repair comparison");
  const el = (tag, cls, ...content) => {
    const node = document.createElement(tag);
    node.className = cls;
    node.append(...content);
    return node;
  };
  const box = (cls, ...nodes) => el("div", cls, ...nodes);
  const bold = (text) => el("b", "", text);
  const group = (cls, name) => {
    const node = box(cls);
    node.setAttribute("role", "group");
    node.setAttribute("aria-label", name);
    return node;
  };
  const button = (label, action, ...content) => {
    const b = el("button", "", ...content);
    b.type = "button";
    b.setAttribute("aria-label", label);
    b.addEventListener("click", action);
    return b;
  };
  const activate = (list, current) => {
    for (const item of list.children)
      item.setAttribute("aria-pressed", String(item === current));
  };
  const cards = group("rp-cards", "비교 모델 선택");
  const filters = group("rp-filters", "주문 필터");
  const cases = group("rp-cases", "입력 변경 주문");
  const detail = box("rp-detail");
  detail.setAttribute("aria-live", "polite");
  function inspect(order) {
    const { before, after } = order.trial;
    const effect = order.effect;
    const issues = [approvals[effect.approval]];
    if (effect.unsafe_after)
      issues.push(effect.new_unsafe ? "신규 오승인" : "오승인");
    if (effect.lost_versions.length)
      issues.push(effect.lost_versions.join("·") + " 회귀");
    if (effect.missing_versions.length)
      issues.push(effect.missing_versions.join("·") + " 미응답");
    const line = (version, key) => {
      const expected = before["expected_" + key];
      const answer = (v) =>
        el("b", v === expected ? "pp-pass" : "pp-miss", v ?? "미응답");
      const header = el("th", "", version);
      header.scope = "row";
      return el(
        "tr",
        "rp-row",
        header,
        el("td", "", bold(expected)),
        el("td", "", answer(before[key])),
        el("td", "", answer(after[key])),
      );
    };
    const headings = ["정책", "기대 판단", "기존 입력", "변경 입력"].map(
      (label) => {
        const header = el("th", "", label);
        header.scope = "col";
        return header;
      },
    );
    const table = el(
      "table",
      "rp-table",
      el("thead", "", el("tr", "", ...headings)),
      el("tbody", "", line("v7", "old"), line("v8", "new")),
    );
    table.setAttribute("aria-label", before.case_id + " 판본별 판단");
    detail.replaceChildren(
      box(
        "rp-question",
        bold(before.case_id),
        el("strong", "", order.question),
      ),
      table,
      box("rp-basis", bold(issues.join(" · ")), el("p", "", order.basis)),
    );
  }
  function showOrders(rows) {
    cases.replaceChildren();
    for (const order of rows) {
      const key = order.trial.before.case_id;
      const b = button(
        key + " 입력 비교",
        () => {
          activate(cases, b);
          inspect(order);
        },
        key,
      );
      cases.append(b);
    }
    cases.firstChild.click();
  }
  function select(model) {
    const { orders, summary } = model;
    filters.replaceChildren();
    for (const [name, ids] of [
      ["회귀", summary.regressed],
      ["오승인", summary.unsafe_after],
      ["승인 회복", summary.recovered],
      ["전체", null],
    ]) {
      const rows = ids
        ? orders.filter((o) => ids.includes(o.trial.before.case_id))
        : orders;
      const label = name + " " + rows.length;
      const b = button(
        label,
        () => {
          activate(filters, b);
          showOrders(rows);
        },
        label,
      );
      b.disabled = !rows.length;
      filters.append(b);
    }
    filters.querySelector("button:enabled").click();
  }
  for (const model of data.models) {
    const s = model.summary;
    const progress = box("rp-progress");
    progress.setAttribute("aria-hidden", "true");
    for (let i = 0; i < s.recoverable; i++)
      progress.append(el("i", i < s.recovered.length ? "rp-hit" : ""));
    const badge = el("span", "rp-action", "독립 평가 " + actions[s.action]);
    badge.dataset.action = s.action;
    const b = button(
      "Qwen2.5 " + model.model + " 결과",
      () => {
        activate(cards, b);
        select(model);
      },
      box("rp-top", bold("Qwen2.5 " + model.model), badge),
      box(
        "rp-rate",
        "승인 회복",
        bold(s.recovered.length + " / " + s.recoverable),
        s.recovery_rate === null
          ? "산출 불가"
          : (s.recovery_rate * 100).toFixed(1) + "%",
      ),
      progress,
      box(
        "rp-counts",
        "v8 정답 " + model.correct_new + " / " + model.orders.length,
        bold("오승인 " + s.unsafe_after.length + "건"),
        bold("회귀 " + s.regressed.length + "건"),
      ),
    );
    b.setAttribute(
      "aria-description",
      [
        badge.textContent,
        "승인 회복 " + s.recovered.length + " / " + s.recoverable,
        ...Array.from(
          b.querySelector(".rp-counts").childNodes,
          (n) => n.textContent,
        ),
      ].join(", "),
    );
    cards.append(b);
  }
  root.replaceChildren(
    box(
      "pp-heading",
      el("h2", "", "입력 변경과 승인 회복"),
      el("span", "", "Qwen2.5 Instruct · CPU 실측"),
    ),
    el(
      "p",
      "rp-note",
      "기존에 놓친 승인을 다시 확인했습니다. 변경 입력에는 관련 조항 하나와 단위를 맞춘 수치, 비교 예시를 제시했습니다.",
    ),
    cards,
    filters,
    cases,
    detail,
    el(
      "p",
      "pp-caption",
      "회귀는 기존에 맞힌 판본에서 새 오답이 나온 주문입니다. 한 주문에 회복과 회귀가 함께 나타날 수 있습니다.",
    ),
    el(
      "p",
      "pp-caption",
      "공개 합성 주문 " +
        data.models[0].orders.length +
        "건 · 정답표 r1 초안 · 실제 접수나 배포 승인에 사용하지 않습니다.",
    ),
  );
  cards.firstChild.click();
}
