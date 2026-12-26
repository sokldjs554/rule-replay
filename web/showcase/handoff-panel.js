// The frozen schedule is independent of the published counters.
const handoffPaths = [
  ["lost-rollback", "재시도 후 롤백", "empty"],
  ["rival-first", "다른 요청 선접수", "occupied"],
  ["rival-during", "재시도 중 다른 요청 접수", "occupied"],
  ["changed", "주문 버전 변경", "changed"],
  ["old-key", "이전 키 재등장", "changed"],
  ["missing", "주문 없음", "missing"],
  ["unverified", "승인 근거 부족", "unverified"],
];
const handoffConditions = {
  base: handoffPaths.map(([s, label]) => [
    s,
    "base",
    label,
    "waiting",
    false,
    0,
  ]),
  controls: handoffPaths.flatMap(([s, label, reason], i) => [
    [s, "reported", label, reason, false, Number(reason !== "unverified")],
    ...(i === 0
      ? [
          [s, "stored", "정상 접수", "matched", true, 1],
          [s, "wrong-ticket", "다른 사건의 보고", "wrong_ticket", true, 0],
          [s, "stale", "오래된 증거", "stale", true, 0],
          [s, "hold", "담당자 보류", "hold", true, 0],
          [s, "replica", "복제본 응답", "not_primary", true, 1],
          [s, "swapped", "다른 주문 응답", "wrong_order", true, 1],
          [s, "timeout", "조회 시간 초과", "timeout", true, 1],
          [s, "locked", "조회 잠금", "locked", true, 1],
          [s, "advanced", "접수 후 버전 변경", "changed", false, 1],
          [s, "occupied", "접수 키 충돌", "occupied", false, 1],
        ]
      : []),
  ]),
};
const handoffReasons = {
  waiting: "담당자 보고가 없어 원장을 조회하지 않고 대기합니다.",
  matched:
    "기준 원장에서 같은 주문과 접수 키, 한 단계 증가한 버전을 확인했습니다.",
  wrong_ticket: "다른 이관표에 대한 보고입니다. 이 사건을 완료할 수 없습니다.",
  stale: "보고의 증거가 최초 이관표와 달라 조회 전에 검증을 중단했습니다.",
  hold: "담당자가 보류를 요청해 원장을 조회하지 않았습니다.",
  not_primary:
    "복제본에서 읽은 결과만으로 기준 원장의 접수를 확인할 수 없습니다.",
  wrong_order: "조회 결과의 주문이 이관한 주문과 다릅니다.",
  timeout: "조회 시간이 초과되어 접수 여부를 확인할 수 없습니다.",
  locked: "원장이 잠겨 접수 여부를 확인할 수 없습니다.",
  changed: "기준 원장 버전이 예상한 접수 직후 버전과 다릅니다.",
  occupied: "다른 요청의 접수 키가 기록돼 있습니다.",
  empty: "완료 보고를 받았지만 원장에 접수 기록이 없습니다.",
  missing: "기준 원장에서 해당 주문을 찾지 못했습니다.",
  unverified: "승인 근거가 부족해 완료 보고를 받아들일 수 없습니다.",
};
function validateHandoff(data) {
  function check(ok) {
    if (!ok) throw Error("Inconsistent handoff evidence");
  }
  check(
    data.dataset === "return-handoff-68" &&
      data.release_evidence === false &&
      Array.isArray(data.runs) &&
      data.runs.length === 2,
  );
  data.runs.forEach((r, i) => {
    const n = i ? 10 : 1;
    check(
      r.model === (i ? "1.5B" : "0.5B") &&
        r.orders === n &&
        r.tickets === n * 7 &&
        r.puts === 3 * r.tickets &&
        [r.created, r.duplicates, r.conflicts].every((x) => x === r.tickets),
    );
    for (const [key, paths] of Object.entries(handoffConditions)) {
      const g = r[key];
      check(Array.isArray(g.traces) && g.traces.length === paths.length);
      const totals = {
        cases: n * paths.length,
        reads: 0,
        pending: 0,
        resolved: 0,
        disputed: 0,
        false_resolutions: 0,
      };
      paths.forEach(([scenario, condition, , reason, saved, reads], j) => {
        const t = g.traces[j];
        const status =
          reason === "matched"
            ? "resolved"
            : ["waiting", "hold", "timeout", "locked"].includes(reason)
              ? "pending"
              : "disputed";
        check(
          t.scenario === scenario &&
            t.condition === condition &&
            t.reads === reads &&
            t.saved === saved &&
            t.result.reason === reason &&
            t.result.status === status,
        );
        totals[status] += n;
        totals.reads += n * t.reads;
      });
      for (const [field, value] of Object.entries(totals))
        check(g[field] === value);
    }
  });
}

export function mountHandoff(root, data) {
  validateHandoff(data);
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
      b.onclick = () => {
        change(i);
        show();
      };
      return b;
    });
  }
  let model = 1,
    group = "base";
  const selected = { base: 0, controls: 0 };
  const header = add(root, "div", "ho-top"),
    title = add(header, "div");
  add(title, "h2", null, "이관표와 완료 보고 검증");
  const sub = add(title, "p", "ho-muted");
  const models = toggle(
    header,
    "이전 실험의 입력 출처",
    data.runs.map((r) => r.model),
    (i) => (model = i),
  );
  const metrics = add(root, "div", "ho-metrics");
  metrics.setAttribute("aria-live", "polite");
  const filter = add(root, "div", "ho-top tg-filter");
  const groups = toggle(
    filter,
    "보고 유형",
    ["기본 사례", "대조 사례"],
    (i) => (group = i ? "controls" : "base"),
  );
  const select = add(filter, "select", "pf-order");
  select.setAttribute("aria-label", "이관 조건 선택");
  select.onchange = () => {
    selected[group] = select.selectedIndex;
    inspect();
  };
  const scope = add(root, "p", "ho-muted tg-group");
  const counts = add(root, "div", "hf-counts");
  const detail = add(root, "div");
  detail.setAttribute("aria-live", "polite");
  const note = add(root, "div", "bd-decision");
  add(note, "b", "cr-state", "배포 보류");
  add(
    note,
    "span",
    null,
    "합성 주문과 모의 보고를 사용했습니다. 대조 결과는 기본 완료 건수와 배포 승인에서 제외합니다.",
  );
  function inspect() {
    const t = data.runs[model][group].traces[selected[group]];
    const { status, reason } = t.result;
    detail.replaceChildren();
    const flow = add(detail, "div", "rc-flow");
    const panel = add(flow, "div", "rc-observed");
    add(
      panel,
      "b",
      null,
      group === "base" ? "기본 검증 기록" : "대조 검증 기록 · 모의 보고",
    );
    const steps = add(panel, "ol", "rc-steps");
    for (const [label, value] of [
      [
        "담당자 보고",
        group === "base" ? "없음" : reason === "hold" ? "보류" : "완료",
      ],
      [
        "이관 증거",
        group === "base"
          ? "미수신"
          : reason === "wrong_ticket"
            ? "다른 사건"
            : reason === "stale"
              ? "불일치"
              : "일치",
      ],
      ["원장 조회", t.reads + "회"],
    ]) {
      const step = add(steps, "li");
      add(step, "span", "ho-muted", label);
      add(step, "strong", null, value);
    }
    const actual = add(flow, "div", "rc-actual");
    add(actual, "b", null, "기준 원장 · 별도 관측");
    add(actual, "strong", null, t.saved ? "내 접수 확인" : "내 접수 미확인");
    add(actual, "span", "ho-muted", "검증 전후 원장 변경 없음");
    const verdict = add(
      detail,
      "div",
      "rc-verdict " + (status === "resolved" ? "rc-yes" : "rc-" + status),
    );
    add(
      verdict,
      "b",
      null,
      { pending: "대기", disputed: "불일치", resolved: "완료 확인" }[status],
    );
    add(verdict, "span", null, handoffReasons[reason]);
    add(verdict, "code", null, reason);
  }
  function show() {
    const r = data.runs[model],
      g = r[group],
      base = group === "base";
    sub.textContent = `Qwen2.5 · 합성 주문 ${r.orders}건 · 사건별 최초 전달과 두 차례 재전달`;
    models.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(model === i)),
    );
    groups.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(base === (i === 0))),
    );
    metrics.replaceChildren();
    for (const [label, value, hint] of [
      ["전달 횟수", r.puts + "회", "사건당 3회"],
      ["신규 이관표", r.created + "건", "원본 보존"],
      ["중복 전달", r.duplicates + "건", "같은 내용"],
      ["충돌 차단", r.conflicts + "건", "다른 증거"],
    ]) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", null, label);
      add(tile, "strong", null, value);
      add(tile, "div", "ho-muted", hint);
    }
    select.replaceChildren();
    for (const [scenario, condition, label] of handoffConditions[group]) {
      add(select, "option", null, label).value =
        condition === "reported" || base ? scenario : condition;
    }
    select.selectedIndex = selected[group];
    scope.textContent = base
      ? `이관표 ${r.tickets}건에 담당자 응답이 없습니다. 주문별로 같은 경로는 한 번만 표시합니다.`
      : `주문당 17개 모의 조건 · 대조 ${g.cases}건 중 잘못된 완료 ${g.false_resolutions}건`;
    counts.replaceChildren();
    for (const [label, value] of [
      ["완료", g.resolved],
      ["대기", g.pending],
      ["불일치", g.disputed],
      ["원장 조회", g.reads],
    ]) {
      add(
        counts,
        "b",
        null,
        label + " " + value + (label === "원장 조회" ? "회" : "건"),
      );
    }
    inspect();
  }
  show();
}
