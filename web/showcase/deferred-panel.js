// Fixed synthetic observations. Check every condition before showing any aggregate.
const deferredCases = [
  [
    "base",
    "기준 원장 일치",
    1000,
    1025,
    "matched",
    "같은 주문의 접수 키가 일치하고 버전이 한 단계 증가했습니다.",
  ],
  [
    "early",
    "조회 시점 이전",
    499,
    null,
    "too_early",
    "조회까지 1ms 남았습니다. 원장을 읽지 않고 기다립니다.",
  ],
  [
    "expired",
    "조회 기한 경과",
    5001,
    null,
    "expired",
    "조회 기한이 지나 원장을 읽지 않았습니다.",
  ],
  [
    "late",
    "기한 이후 응답",
    5000,
    5001,
    "out_of_window",
    "기한 안에 시작했지만 응답을 1ms 늦게 관측했습니다.",
  ],
  [
    "stale",
    "조회 전 관측값",
    1000,
    999,
    "out_of_window",
    "조회보다 앞선 시각의 기록이라 이번 접수의 근거로 쓸 수 없습니다.",
  ],
  [
    "replica",
    "복제본 응답",
    1000,
    1025,
    "not_primary",
    "키와 버전은 일치하지만 기준 원장에서 확인한 기록이 아닙니다.",
  ],
  [
    "swapped",
    "다른 주문",
    1000,
    1025,
    "wrong_order",
    "응답의 주문 식별값이 접수 요청과 다릅니다.",
  ],
  [
    "missing",
    "주문 없음",
    1000,
    1025,
    "missing",
    "기준 원장에서 해당 주문을 찾지 못했습니다.",
  ],
  [
    "empty",
    "접수 기록 없음",
    1000,
    1025,
    "unclaimed",
    "주문은 있지만 접수 키가 없습니다.",
  ],
  [
    "rival",
    "다른 요청의 접수",
    1000,
    1025,
    "other_owner",
    "같은 주문에 다른 요청의 접수 키가 기록됐습니다.",
  ],
  [
    "advanced",
    "버전 초과",
    1000,
    1025,
    "wrong_version",
    "접수 키는 같지만 버전이 두 단계 증가했습니다.",
  ],
  [
    "timeout",
    "재조회 시간 초과",
    1000,
    null,
    "timeout",
    "응답을 받지 못했습니다. 추가 조회나 재접수 없이 검토로 남깁니다.",
  ],
  [
    "locked",
    "원장 잠금",
    1000,
    null,
    "locked",
    "잠금으로 접수 기록을 읽지 못했습니다. 다시 요청하지 않습니다.",
  ],
];

function validateDeferred(data) {
  function check(ok) {
    if (!ok) throw Error("Inconsistent follow-up evidence");
  }
  check(
    data.dataset === "return-deferred-66" &&
      data.release_evidence === false &&
      Array.isArray(data.runs) &&
      data.runs.length === 2,
  );
  data.runs.forEach((r, i) => {
    const n = i ? 10 : 1;
    check(
      r.model === (i ? "1.5B" : "0.5B") &&
        r.orders === n &&
        r.attempts === 14 * n &&
        r.before === 4 * n &&
        r.recovered === 2 * n &&
        r.confirmed === r.before + r.recovered &&
        r.review === r.attempts - r.confirmed &&
        r.reads === r.recovered &&
        r.controls === r.recovered * (deferredCases.length - 1) &&
        r.control_confirms === 0 &&
        Array.isArray(r.checks) &&
        r.checks.length === deferredCases.length,
    );
    let reads = 0;
    r.checks.forEach((c, j) => {
      const [name, , start, end, reason] = deferredCases[j];
      const wait = name === "early";
      check(
        c.condition === name &&
          c.elapsed_ms === start &&
          c.observed_ms === end &&
          c.reads === (wait || name === "expired" ? 0 : 1) &&
          c.result.reason === reason &&
          c.result.wait_ms === (wait ? 1 : 0) &&
          c.result.action === (j === 0 ? "confirm" : wait ? "wait" : "review"),
      );
      if (j > 0) reads += c.reads;
    });
    check(r.control_reads === reads * r.recovered);
  });
}

export function mountDeferred(root, data) {
  validateDeferred(data);
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  let model = 1;
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "시간 초과 접수 재확인");
  const subtitle = add(title, "p", "ho-muted");
  const tabs = add(head, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "이전 실험의 입력 출처");
  const buttons = data.runs.map((r, i) => {
    const button = add(tabs, "button", null, r.model);
    button.type = "button";
    button.onclick = () => {
      model = i;
      show();
    };
    return button;
  });
  const metrics = add(root, "div", "ho-metrics");
  metrics.setAttribute("aria-live", "polite");
  const bar = add(root, "div", "ho-top rc-bar");
  add(bar, "h3", null, "한 번의 조회로 충분할까?");
  const select = add(bar, "select", "pf-order");
  select.setAttribute("aria-label", "재확인 조건 선택");
  for (const [name, label] of deferredCases)
    add(
      select,
      "option",
      null,
      (name === "base" ? "기본 · " : "대조 · ") + label,
    ).value = name;
  select.onchange = inspect;
  const detail = add(root, "div", "df-detail");
  detail.setAttribute("aria-live", "polite");
  const controls = add(root, "div", "df-controls");
  const note = add(root, "div", "bd-decision");
  add(note, "b", "cr-state", "배포 보류");
  add(
    note,
    "span",
    null,
    "PostgreSQL 17에서 대조한 합성 주문입니다. 조회 구간은 실험용이며 시간과 장애는 모의했습니다.",
  );
  function inspect() {
    const i = select.selectedIndex;
    const c = data.runs[model].checks[i];
    detail.replaceChildren();
    const flow = add(detail, "div", "rc-flow");
    const panel = add(flow, "div", "rc-observed");
    add(panel, "b", null, "이전 판정 후 경과 시간");
    const steps = add(panel, "ol", "rc-steps");
    for (const [label, value] of [
      ["허용 구간", "500 – 5,000 ms"],
      ["판정 요청", c.elapsed_ms.toLocaleString("en-US") + " ms"],
      [
        "응답 관측",
        c.observed_ms === null
          ? c.reads
            ? "응답 없음"
            : "미조회"
          : c.observed_ms.toLocaleString("en-US") + " ms",
      ],
    ]) {
      const step = add(steps, "li");
      add(step, "span", "ho-muted", label);
      add(step, "strong", null, value);
    }
    const action = add(flow, "div", "rc-actual");
    add(action, "b", null, "기준 원장 재확인");
    add(action, "strong", null, "조회 시도 " + c.reads + "회");
    add(action, "span", "ho-muted", "재접수 없이 읽기 전용");
    const verdict = add(
      detail,
      "div",
      "rc-verdict " + (i === 0 ? "rc-yes" : "rc-review"),
    );
    add(
      verdict,
      "b",
      null,
      { confirm: "접수 확정", wait: "대기", review: "검토" }[c.result.action],
    );
    add(verdict, "span", null, deferredCases[i][5]);
    add(verdict, "code", null, c.result.reason);
  }
  function show() {
    const r = data.runs[model];
    subtitle.textContent =
      "Qwen2.5 · 합성 주문 " +
      r.orders +
      "건 × 14가지 상황 · 기본 " +
      r.attempts +
      "건";
    buttons.forEach((button, i) =>
      button.setAttribute("aria-pressed", String(i === model)),
    );
    metrics.replaceChildren();
    for (const [label, value, hint] of [
      ["기존 확정", r.before, "접수 복구 직후"],
      ["추가 확정", r.recovered, "시간 초과 " + r.reads + "건 재조회"],
      ["최종 확정", r.confirmed, "기존 확정 포함"],
      ["남은 검토", r.review, "기존 검토 판정 유지"],
    ]) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", null, label);
      add(tile, "strong", null, value + "건");
      add(tile, "div", "ho-muted", hint);
    }
    controls.replaceChildren();
    add(
      controls,
      "b",
      null,
      "대조 사례 " + r.controls + "건 중 오확정 " + r.control_confirms + "건",
    );
    add(
      controls,
      "span",
      "ho-muted",
      "시간 초과 " +
        r.recovered +
        "건 × 12가지 조건 · 조회 시도 " +
        r.control_reads +
        "회 · 기본 집계에서 제외",
    );
    inspect();
  }
  show();
}
