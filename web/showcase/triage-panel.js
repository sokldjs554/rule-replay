// One normalized path per condition, after the backend checks all orders for agreement.
// Each tuple fixes the display label, prior retry count, reply, saved state and reason.
const triagePaths = {
  base: [
    ["lost-rollback", "재시도 후 롤백", 1, null, false, "exhausted"],
    ["in-flight", "잠금 해제", 0, true, true, "matched"],
    ["rival-first", "다른 요청 선접수", 0, null, false, "occupied"],
    ["rival-during", "재시도 중 다른 요청 접수", 1, null, false, "occupied"],
    ["changed", "주문 버전 변경", 0, null, false, "changed"],
    ["old-key", "이전 키 재등장", 0, null, false, "changed"],
    ["missing", "주문 없음", 0, null, false, "missing"],
    ["unverified", "승인 근거 부족", 0, null, false, "unverified"],
  ],
  controls: [
    ["held", "잠금 지속", 0, "locked", false, "locked"],
    ["same", "같은 요청 선접수", 0, false, true, "matched"],
    ["rival", "다른 요청 선접수", 0, false, false, "occupied"],
    ["advanced", "주문 버전 변경", 0, false, false, "changed"],
    ["old-key", "같은 키 · 버전 초과", 0, false, false, "changed"],
    ["missing", "주문 없음", 0, false, false, "missing"],
    ["lost-commit", "응답 유실 · 저장", 0, "timeout", true, "matched"],
    ["lost-rollback", "응답 유실 · 롤백", 0, "timeout", false, "empty"],
    ["read-timeout", "저장 후 조회 시간 초과", 0, true, true, "timeout"],
    ["read-locked", "저장 후 조회 잠금", 0, true, true, "locked"],
    ["replica", "복제본 응답", 0, true, true, "not_primary"],
    ["swapped", "다른 주문 응답", 0, true, true, "wrong_order"],
  ],
};

function validateTriage(data) {
  function check(ok) {
    if (!ok) throw Error("Inconsistent triage evidence");
  }
  check(
    data.dataset === "return-triage-67" &&
      data.release_evidence === false &&
      Array.isArray(data.runs) &&
      data.runs.length === 2,
  );
  data.runs.forEach((run, i) => {
    const n = i ? 10 : 1;
    check(
      run.model === (i ? "1.5B" : "0.5B") &&
        run.orders === n &&
        run.attempts === 14 * n &&
        run.before === 6 * n,
    );
    for (const [group, paths] of Object.entries(triagePaths)) {
      const g = run[group];
      check(Array.isArray(g.traces) && g.traces.length === paths.length);
      const totals = {
        cases: 0,
        claims: 0,
        reads: 0,
        writes: 0,
        confirmations: 0,
        handoffs: 0,
        saved_in_handoff: 0,
        false_confirmations: 0,
      };
      g.traces.forEach((t, j) => {
        const [name, , used, reply, saved, reason] = paths[j];
        const calls =
          reply === null
            ? []
            : reply === "locked"
              ? ["claim"]
              : ["claim", "read"];
        const confirmed = reason === "matched";
        const writes = Number(reply === true || name === "lost-commit");
        check(
          t.name === name &&
            t.prior_reason === (reply === null ? reason : "locked") &&
            t.retries === used &&
            t.reply === reply &&
            t.saved === saved &&
            t.writes === writes &&
            t.result.reason === reason &&
            t.result.action === (confirmed ? "confirm" : "handoff") &&
            Array.isArray(t.calls) &&
            t.calls.length === calls.length &&
            calls.every((c, k) => t.calls[k] === c),
        );
        totals.cases += n;
        if (calls.length) totals.claims += n;
        if (calls.length === 2) totals.reads += n;
        totals.writes += writes * n;
        if (confirmed) totals.confirmations += n;
        else totals.handoffs += n;
        if (saved && !confirmed) totals.saved_in_handoff += n;
        if (!saved && confirmed) totals.false_confirmations += n;
      });
      for (const [key, total] of Object.entries(totals))
        check(g[key] === total);
    }
    check(
      run.before + run.base.confirmations === run.confirmed &&
        run.confirmed + run.base.handoffs === run.attempts,
    );
  });
}

const triageReasons = {
  exhausted:
    "이전 재시도에서 한도를 사용했습니다. 추가 요청을 보내지 않았습니다.",
  occupied: "다른 요청의 접수 키가 있어 내 접수로 확정하지 않았습니다.",
  changed: "처음 확인한 버전과 달라 같은 요청으로 처리할 수 없습니다.",
  missing: "주문을 찾지 못해 접수 근거를 확인할 수 없습니다.",
  unverified: "승인 근거가 확인되지 않아 접수를 시도하지 않았습니다.",
  locked: "잠금이 풀리지 않아 원장을 변경하지 않고 이관했습니다.",
  timeout:
    "접수 후 조회가 시간 초과됐습니다. 저장 응답만으로 확정하지 않았습니다.",
  empty:
    "응답이 끊긴 뒤 기준 원장에서 미접수를 확인했습니다. 재시도 한도를 소진했습니다.",
  not_primary: "복제본 응답만 있어 기준 원장의 접수를 확인할 수 없습니다.",
  wrong_order: "조회한 주문이 달라 이번 요청의 접수를 확인할 수 없습니다.",
  matched: "기준 원장에서 주문, 접수 키와 한 단계 증가한 버전을 확인했습니다.",
};

export function mountTriage(root, data) {
  validateTriage(data);
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  function toggle(parent, label, options, change) {
    const strip = add(parent, "div", "ho-tabs");
    strip.setAttribute("role", "group");
    strip.setAttribute("aria-label", label);
    return options.map((name, i) => {
      const b = add(strip, "button", null, name);
      b.type = "button";
      b.onclick = () => change(i);
      return b;
    });
  }
  let model = 1,
    group = "base";
  const selected = { base: 1, controls: 6 };
  const header = add(root, "div", "ho-top");
  const title = add(header, "div");
  add(title, "h2", null, "조건부 복구와 담당자 이관");
  const sub = add(title, "p", "ho-muted");
  const models = toggle(
    header,
    "이전 실험의 입력 출처",
    data.runs.map((r) => r.model),
    (i) => {
      model = i;
      show();
    },
  );
  const filter = add(root, "div", "ho-top tg-filter");
  const groups = toggle(
    filter,
    "집계 범위",
    ["기본 사례", "대조 사례"],
    (i) => {
      group = i ? "controls" : "base";
      show();
    },
  );
  const select = add(filter, "select", "pf-order");
  select.setAttribute("aria-label", "복구 조건 선택");
  select.onchange = () => {
    selected[group] = select.selectedIndex;
    inspect();
  };
  const scope = add(root, "p", "ho-muted tg-group");
  const metrics = add(root, "div", "ho-metrics");
  metrics.setAttribute("aria-live", "polite");
  const detail = add(root, "div", "tg-detail");
  detail.setAttribute("aria-live", "polite");
  const summary = add(root, "div", "tg-summary");
  const note = add(root, "div", "bd-decision");
  add(note, "b", "cr-state", "배포 보류");
  add(
    note,
    "span",
    null,
    "PostgreSQL 17에서 대조한 합성 주문입니다. 별도 연결의 관측값은 채점에만 사용했습니다.",
  );
  function inspect() {
    const t = data.runs[model][group].traces[selected[group]];
    const ok = t.result.action === "confirm";
    detail.replaceChildren();
    const flow = add(detail, "div", "rc-flow");
    const panel = add(flow, "div", "rc-observed");
    add(panel, "b", null, "에이전트 실행 기록");
    const steps = add(panel, "ol", "rc-steps");
    const response = {
      true: "변경됨",
      false: "변경 없음",
      timeout: "응답 유실",
      locked: "잠금 지속",
      null: "미실행",
    };
    const evidence = {
      timeout: "시간 초과",
      locked: "잠금",
      empty: "미접수",
      matched: "키·버전 일치",
      wrong_order: "다른 주문",
      not_primary: "복제본",
      changed: "버전 변경",
      occupied: "다른 요청",
      missing: "주문 없음",
    };
    for (const [label, value] of [
      ["기존 재시도", t.retries + " / 1회"],
      ["조건부 접수", response[t.reply]],
      [
        "원장 조회",
        t.calls.includes("read") ? evidence[t.result.reason] : "미실행",
      ],
    ]) {
      const step = add(steps, "li");
      add(step, "span", "ho-muted", label);
      add(step, "strong", null, value);
    }
    const actual = add(flow, "div", "rc-actual");
    add(actual, "b", null, "최종 원장 · 별도 연결");
    add(actual, "strong", null, t.saved ? "내 접수 확인" : "내 접수 미확인");
    add(actual, "span", "ho-muted", "이번 시도로 변경된 행 " + t.writes + "건");
    const verdict = add(
      detail,
      "div",
      "rc-verdict " + (ok ? "rc-yes" : "rc-review"),
    );
    add(verdict, "b", null, ok ? "접수 확정" : "담당자 이관");
    add(verdict, "span", null, triageReasons[t.result.reason]);
    add(verdict, "code", null, t.result.reason);
  }
  function show() {
    const r = data.runs[model],
      g = r[group],
      base = group === "base";
    sub.textContent =
      "Qwen2.5 · 합성 주문 " +
      r.orders +
      "건 · 기본 " +
      r.attempts +
      "건 중 최종 확정 " +
      r.confirmed +
      "건";
    models.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(model === i)),
    );
    groups.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(base === (i === 0))),
    );
    select.replaceChildren();
    for (const [key, label] of triagePaths[group])
      add(select, "option", null, label).value = key;
    select.selectedIndex = selected[group];
    scope.textContent = base
      ? "이전 검토 중 승인 근거와 재시도 기회가 남은 잠금 사례만 복구합니다."
      : "잠금 사례 " +
        r.orders +
        "건 × 12가지 조건 · 대조 결과는 기본 확정 건수에 더하지 않습니다.";
    metrics.replaceChildren();
    for (const [label, value, hint] of [
      [
        base ? "이전 검토" : "대조 사례",
        g.cases,
        base ? "기존 확정 제외" : "별도 집계",
      ],
      [
        base ? "추가 확정" : "대조 확정",
        g.confirmations,
        "오확정 " + g.false_confirmations + "건",
      ],
      ["원장 변경", g.writes, "조건부 접수 " + g.claims + "회"],
      ["담당자 이관", g.handoffs, "저장 후 이관 " + g.saved_in_handoff + "건"],
    ]) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", null, label);
      add(tile, "strong", null, value + "건");
      add(tile, "div", "ho-muted", hint);
    }
    summary.replaceChildren();
    add(
      summary,
      "b",
      null,
      base
        ? "기존 확정 " + r.before + "건 + 추가 확정 " + g.confirmations + "건"
        : "저장됐지만 증거가 부족한 " +
            g.saved_in_handoff +
            "건은 이관했습니다.",
    );
    add(
      summary,
      "span",
      "ho-muted",
      "조회 " + g.reads + "회 · 주문별 경로가 같은 경우에만 대표 기록 표시",
    );
    inspect();
  }
  show();
}
