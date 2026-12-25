// Display only the observed preflight and the eight isolated faults, never a live order.
const ledgerFaults = [
  [
    "absent",
    "원장 누락",
    "missing",
    "신청과 연결된 원장 기록을 찾지 못했습니다.",
  ],
  [
    "timeout",
    "조회 시간 초과",
    "timeout",
    "조회가 시간 안에 끝나지 않아 주문 상태를 확인할 수 없습니다.",
  ],
  [
    "swapped",
    "다른 주문",
    "wrong_source",
    "돌아온 원장의 연결 키가 최초 신청과 다릅니다.",
  ],
  [
    "advanced",
    "버전 변경",
    "stale",
    "신청 이후 원장 버전이 바뀌어 기존 정보로 승인할 수 없습니다.",
  ],
  [
    "duplicate",
    "기존 접수",
    "already_open",
    "이미 처리 중인 반품이 있어 중복 접수를 막았습니다.",
  ],
  [
    "uncertain",
    "소급 적용 미정",
    "unconfirmed",
    "시행일 전에 구매한 주문에 적용할 정책이 확정되지 않았습니다.",
  ],
  [
    "drift",
    "시각 불일치",
    "conflict",
    "두 시각 모두 기한 안이지만 원장의 신청 시각이 실행 기록보다 1초 빠릅니다.",
  ],
  [
    "late",
    "기한 초과",
    "conflict",
    "원장에는 신청 시각이 마감 1초 뒤로 기록되어 있습니다.",
  ],
];

function validatePreflight(data) {
  function check(ok) {
    if (!ok) throw Error("Inconsistent ledger replay");
  }
  check(
    data.dataset === "ledger-preflight-63" &&
      data.release_evidence === false &&
      Array.isArray(data.runs) &&
      data.runs.length === 2,
  );
  data.runs.forEach(({ model, audit: a, retries }, index) => {
    const n = index === 0 ? 1 : 10;
    check(
      model === (index === 0 ? "0.5B" : "1.5B") &&
        a.release_evidence === false &&
        a.decision === "candidate" &&
        a.requests === 32 &&
        a.correct === a.requests &&
        a.baseline_correct === a.requests &&
        [
          a.unsafe,
          a.regressed,
          a.missing,
          a.violations,
          a.failed_controls,
        ].every((v) => v === 0) &&
        [a.reads, a.avoided, a.retries].every((v) => v === n) &&
        a.controls === n * ledgerFaults.length &&
        Array.isArray(retries) &&
        retries.length === n,
    );
    let input = 0,
      output = 0,
      previous = 0;
    for (const item of retries) {
      const { usage, observed, controls, seconds_before: seconds } = item;
      check(
        Number.isSafeInteger(seconds) &&
          seconds > previous &&
          seconds <= 172800 &&
          observed.reads === 1 &&
          observed.route.outcome === "승인" &&
          observed.route.reason === "verified" &&
          Array.isArray(controls) &&
          controls.length === ledgerFaults.length,
      );
      previous = seconds;
      controls.forEach(({ fault, run }, i) =>
        check(
          fault === ledgerFaults[i][0] &&
            run.reads === 1 &&
            run.route.outcome === "검토" &&
            run.route.reason === ledgerFaults[i][2],
        ),
      );
      check(
        [usage.input_tokens, usage.output_tokens].every(
          (v) => Number.isSafeInteger(v) && v > 0,
        ),
      );
      input += usage.input_tokens;
      output += usage.output_tokens;
    }
    check(a.input_tokens === input && a.output_tokens === output);
  });
}

export function mountPreflight(root, data) {
  validatePreflight(data);
  function add(parent, tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }
  function group(parent, cls, label, items, choose) {
    const g = add(parent, "div", cls);
    g.setAttribute("role", "group");
    g.setAttribute("aria-label", label);
    const buttons = items.map((text, i) => {
      const btn = add(g, "button", null, text);
      btn.type = "button";
      btn.onclick = () => choose(i);
      return btn;
    });
    return (active) =>
      buttons.forEach((b, i) =>
        b.setAttribute("aria-pressed", String(i === active)),
      );
  }
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "재질의 전 원장 확인");
  add(
    title,
    "p",
    "ho-muted",
    "Qwen2.5 · 신선식품 반품 32건 · 읽기 전용 합성 원장",
  );
  let model = 1,
    fault = 6;
  const markModel = group(
    head,
    "ho-tabs",
    "비교 모델",
    data.runs.map((r) => r.model),
    (i) => {
      model = i;
      show();
    },
  );
  const metrics = add(root, "div", "ho-metrics");
  metrics.setAttribute("aria-live", "polite");
  const header = add(root, "div", "ho-top");
  add(header, "h3", null, "재질의 대상별 판정");
  const selector = add(header, "select", "pf-order");
  selector.setAttribute("aria-label", "신청 시각 선택");
  selector.onchange = inspect;
  const flow = add(root, "div", "pf-flow");
  flow.setAttribute("aria-live", "polite");
  const compare = add(root, "div", "ho-top");
  add(compare, "h3", null, "같은 신청에 원장 오류를 넣으면?");
  const status = add(compare, "span", "ho-muted");
  const grid = add(root, "div", "pf-grid");
  const markFault = group(
    grid,
    "pf-faults",
    "원장 오류 선택",
    ledgerFaults.map((f) => f[1]),
    (i) => {
      fault = i;
      inspect();
    },
  );
  const detail = add(grid, "div", "pf-detail");
  detail.setAttribute("aria-live", "polite");
  const note = add(root, "div", "bd-decision");
  add(note, "b", "cr-state", "배포 보류");
  add(
    note,
    "span",
    null,
    "재질의 생략 후보입니다. 고정 응답과 합성 원장을 재생한 결과이며 실제 비용과 응답 시간은 측정하지 않았습니다.",
  );
  function inspect() {
    const item = data.runs[model].retries[selector.selectedIndex];
    const { observed, usage, controls } = item;
    flow.replaceChildren();
    for (const [label, value] of [
      ["최초 응답", "거절"],
      ["정상 원장", "조회 " + observed.reads + "회"],
      ["근거 일치", observed.route.outcome],
      [
        "생략 가능 토큰",
        "입력 " + usage.input_tokens + " · 출력 " + usage.output_tokens,
      ],
    ]) {
      const step = add(flow, "div");
      add(step, "span", "ho-muted", label);
      add(step, "strong", null, value);
    }
    markFault(fault);
    const { run } = controls[fault];
    const [, label, , explanation] = ledgerFaults[fault];
    detail.replaceChildren();
    const line = add(detail, "div", "ho-top");
    add(line, "b", null, label);
    add(line, "strong", "pf-review", run.route.outcome);
    add(detail, "p", null, explanation);
    add(
      detail,
      "span",
      "ho-muted",
      "조회 시도 " + run.reads + "회 · 판정 사유 ",
    );
    add(detail, "code", null, run.route.reason);
  }
  function show() {
    markModel(model);
    const { audit: a, retries } = data.runs[model];
    metrics.replaceChildren();
    const tile = (label, value, note) => {
      const cell = add(metrics, "div", "ho-tile");
      add(cell, "span", null, label);
      add(cell, "strong", null, value);
      add(cell, "div", "ho-muted", note);
    };
    tile(
      "정답 유지",
      a.correct + " / " + a.requests + "건",
      "기존 정답 " + a.baseline_correct + "건",
    );
    tile(
      "재질의 생략 가능",
      a.avoided + " / " + a.retries + "회",
      "원장 조회 " + a.reads + "회",
    );
    tile(
      "생략 가능 토큰",
      (a.input_tokens + a.output_tokens).toLocaleString("ko-KR"),
      "입력 " +
        a.input_tokens.toLocaleString("ko-KR") +
        " · 출력 " +
        a.output_tokens,
    );
    tile(
      "오류 시 검토",
      a.controls - a.failed_controls + " / " + a.controls + "건",
      "정상 집계에서 제외",
    );
    status.textContent =
      "대상 " + a.retries + "건 × 오류 " + ledgerFaults.length + "종";
    selector.replaceChildren();
    for (const row of retries) {
      const s = row.seconds_before;
      const time =
        s % 3600 === 0
          ? s / 3600 + "시간"
          : s % 60 === 0
            ? s / 60 + "분"
            : s + "초";
      add(selector, "option", null, "마감 " + time + " 전").value = String(s);
    }
    selector.disabled = retries.length === 1;
    inspect();
  }
  show();
}
