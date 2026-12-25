// Validate the complete public replay before rendering. Keys and order text never leave Python.
const recoveryCases = [
  [
    "committed",
    "첫 요청 저장",
    "mine",
    null,
    "matched",
    "mine",
    0,
    "첫 접수의 키와 버전이 일치해 다시 보내지 않았습니다.",
  ],
  [
    "rolled-back",
    "첫 요청 롤백",
    "empty mine",
    "returned",
    "matched",
    "mine",
    1,
    "첫 요청이 롤백됐습니다. 같은 키로 한 번 더 보내고 원장에서 접수를 확인했습니다.",
  ],
  [
    "lost-commit",
    "재시도 응답 유실 · 저장",
    "empty mine",
    "timeout",
    "matched",
    "mine",
    1,
    "재시도 응답을 받지 못했지만 마지막 조회에서 내 접수 키와 버전을 확인했습니다.",
  ],
  [
    "lost-rollback",
    "재시도 응답 유실 · 롤백",
    "empty empty",
    "timeout",
    "exhausted",
    "empty",
    0,
    "마지막 조회에서도 미접수입니다. 한 번의 재시도 한도를 사용해 검토로 남겼습니다.",
  ],
  [
    "in-flight",
    "첫 요청 처리 중",
    "locked",
    null,
    "locked",
    "empty",
    0,
    "다른 연결이 행을 잠그고 있어 재시도하지 않았습니다. 실험에서 잠금을 확인한 뒤 첫 요청을 롤백했습니다.",
  ],
  [
    "rival-first",
    "다른 요청의 선접수",
    "rival",
    null,
    "occupied",
    "rival",
    0,
    "이미 다른 키로 접수된 주문입니다. 내 접수로 확정하지 않았습니다.",
  ],
  [
    "rival-during",
    "재시도 직전 다른 요청 접수",
    "empty rival",
    "returned",
    "occupied",
    "rival",
    0,
    "재시도가 정상 반환됐지만 다른 요청이 먼저 저장됐습니다. 내 요청은 원장을 변경하지 않았습니다.",
  ],
  [
    "same-during",
    "같은 키가 뒤늦게 도착",
    "empty mine",
    "returned",
    "matched",
    "mine",
    0,
    "먼저 보낸 요청이 뒤늦게 도착했습니다. 추가 변경 없이 같은 키의 접수를 확인했습니다.",
  ],
  [
    "changed",
    "주문 버전 변경",
    "advanced",
    null,
    "changed",
    "advanced",
    0,
    "버전이 바뀌어 이전에 확인한 조건으로 다시 접수할 수 없습니다.",
  ],
  [
    "old-key",
    "이전 접수 키 재등장",
    "old",
    null,
    "changed",
    "old",
    0,
    "키는 같지만 버전이 두 단계 올라 이번 접수의 성공을 확인할 수 없습니다.",
  ],
  [
    "missing",
    "주문 누락",
    "missing",
    null,
    "missing",
    "missing",
    0,
    "주문을 찾을 수 없어 접수를 중단했습니다.",
  ],
  [
    "probe-timeout",
    "첫 조회 시간 초과",
    "timeout",
    null,
    "timeout",
    "mine",
    0,
    "첫 요청은 저장됐지만 조회가 끊겼습니다. 접수 여부를 모르는 상태에서는 다시 보내지 않습니다.",
  ],
  [
    "verify-timeout",
    "마지막 조회 시간 초과",
    "empty timeout",
    "returned",
    "timeout",
    "mine",
    1,
    "재시도는 저장됐지만 마지막 조회가 끊겼습니다. 에이전트가 성공을 확인할 수 없어 검토로 남겼습니다.",
  ],
  [
    "unverified",
    "사전 승인 미확인",
    "",
    null,
    "unverified",
    "empty",
    0,
    "사전 승인 근거가 없어 조회와 재시도를 모두 건너뛰었습니다.",
  ],
];
const recoveryStates = {
  mine: "내 접수 · v2",
  rival: "다른 접수 · v2",
  empty: "미접수 · v1",
  advanced: "미접수 · v2",
  old: "같은 키 · v3",
  missing: "주문 없음",
  locked: "행 잠금",
  timeout: "시간 초과",
  returned: "정상 반환",
};

function validateReconcile(data) {
  function check(ok) {
    if (!ok) throw Error("Inconsistent recovery trace");
  }
  check(
    data.dataset === "return-reconcile-65" &&
      data.release_evidence === false &&
      Array.isArray(data.runs) &&
      data.runs.length === 2,
  );
  data.runs.forEach((r, i) => {
    const n = i ? 10 : 1;
    check(
      r.model === (i ? "1.5B" : "0.5B") &&
        r.orders === n &&
        Array.isArray(r.traces) &&
        r.traces.length === recoveryCases.length,
    );
    const totals = {
      attempts: 0,
      confirmed: 0,
      review: 0,
      retries: 0,
      writes: 0,
      saved_in_review: 0,
    };
    r.traces.forEach((t, j) => {
      const [name, , read, reply, reason, final, writes] = recoveryCases[j];
      const expected = read ? read.split(" ") : [];
      check(
        t.scenario === name &&
          t.reply === reply &&
          t.final === final &&
          t.writes === writes &&
          Array.isArray(t.reads) &&
          t.reads.length === expected.length &&
          t.reads.every((s, k) => s === expected[k]) &&
          t.decision.reason === reason &&
          t.decision.action === (reason === "matched" ? "confirm" : "review"),
      );
      totals.attempts += n;
      if (t.decision.action === "confirm") totals.confirmed += n;
      else {
        totals.review += n;
        if (t.final === "mine") totals.saved_in_review += n;
      }
      if (t.reply) totals.retries += n;
      totals.writes += n * t.writes;
    });
    for (const [field, total] of Object.entries(totals))
      check(r[field] === total);
  });
}

export function mountReconcile(root, data) {
  validateReconcile(data);
  function add(parent, tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "응답 유실 후 접수 복구");
  const sub = add(title, "p", "ho-muted");
  const tabs = add(head, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "이전 실험의 입력 출처");
  let model = 1;
  const buttons = data.runs.map((r, i) => {
    const b = add(tabs, "button", null, r.model);
    b.type = "button";
    b.onclick = () => {
      model = i;
      show();
    };
    return b;
  });
  const metrics = add(root, "div", "ho-metrics");
  metrics.setAttribute("aria-live", "polite");
  const bar = add(root, "div", "ho-top rc-bar");
  add(bar, "h3", null, "복구 과정 대조");
  const select = add(bar, "select", "pf-order");
  select.setAttribute("aria-label", "복구 상황 선택");
  for (const [key, label] of recoveryCases)
    add(select, "option", null, label).value = key;
  select.value = "verify-timeout";
  select.onchange = inspect;
  const detail = add(root, "div", "rc-detail");
  detail.setAttribute("aria-live", "polite");
  const note = add(root, "div", "bd-decision");
  add(note, "b", "cr-state", "배포 보류");
  add(
    note,
    "span",
    null,
    "PostgreSQL 17에서 대조한 합성 기록입니다. 응답 유실은 모의했고 실제 주문은 처리하지 않습니다.",
  );
  function inspect() {
    const i = select.selectedIndex;
    const row = data.runs[model].traces[i];
    detail.replaceChildren();
    const flow = add(detail, "div", "rc-flow");
    const observed = add(flow, "div", "rc-observed");
    add(observed, "b", null, "에이전트가 본 정보");
    const steps = add(observed, "ol", "rc-steps");
    for (const [name, key] of [
      ["첫 조회", row.reads[0]],
      ["재시도 응답", row.reply],
      ["마지막 조회", row.reads[1]],
    ]) {
      const item = add(steps, "li", key ? "rc-" + key : "rc-skipped");
      add(item, "span", "ho-muted", name);
      add(item, "strong", null, key ? recoveryStates[key] : "미실행");
    }
    const actual = add(flow, "div", "rc-actual");
    add(actual, "b", null, "최종 원장 · 별도 연결");
    add(actual, "strong", null, recoveryStates[row.final]);
    add(actual, "span", "ho-muted", "재시도로 변경된 행 " + row.writes + "건");
    const confirm = row.decision.action === "confirm";
    const result = add(
      detail,
      "div",
      "rc-verdict " + (confirm ? "rc-yes" : "rc-review"),
    );
    add(result, "b", null, confirm ? "접수 확정" : "검토");
    add(result, "span", null, recoveryCases[i][7]);
    add(result, "code", null, row.decision.reason);
  }
  function show() {
    const r = data.runs[model];
    sub.textContent =
      "Qwen2.5 · 합성 주문 " +
      r.orders +
      "건 × 14가지 상황 · 총 " +
      r.attempts +
      "건";
    buttons.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(i === model)),
    );
    metrics.replaceChildren();
    for (const [label, value, hint] of [
      ["재시도", r.retries + "회", "주문별 상황당 최대 1회"],
      ["접수 확정", r.confirmed + "건", "키와 버전 일치"],
      ["검토", r.review + "건", "확정에 필요한 근거 부족"],
      ["저장됐지만 검토", r.saved_in_review + "건", "검토 중 조회 시간 초과"],
    ]) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", null, label);
      add(tile, "strong", null, value);
      add(tile, "div", "ho-muted", hint);
    }
    inspect();
  }
  show();
}
