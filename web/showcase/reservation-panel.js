// Only synthetic, normalized request labels reach this view.
const reservationCases = [
  [
    "a-first",
    "A 먼저 접수",
    "B가 뒤늦게 접근해도 먼저 접수한 A의 기록은 유지됩니다. A가 응답을 받지 못해 다시 보내도 추가로 쓰지 않습니다.",
  ],
  [
    "b-first",
    "B 먼저 접수",
    "B가 먼저 접수하면 A는 검토로 남습니다. B가 다른 연결에서 같은 키로 재시도하면 기존 접수를 확인합니다.",
  ],
  [
    "advanced",
    "버전 변경",
    "접수 직전 주문 버전이 바뀌었습니다. 미접수 상태여도 이전 승인 근거를 적용하지 않습니다.",
  ],
  [
    "occupied",
    "기존 접수",
    "버전이 같아도 다른 요청 B가 이미 접수한 주문입니다.",
  ],
  [
    "missing",
    "주문 누락",
    "확인했던 주문이 사라졌습니다. 새 주문을 만들지 않습니다.",
  ],
  [
    "busy",
    "쓰기 잠금",
    "다른 연결이 쓰기 잠금을 보유하고 있어 대기하거나 자동으로 재시도하지 않습니다.",
  ],
  [
    "old-key",
    "오래된 접수 키",
    "접수 키는 A와 같지만 버전이 두 단계 바뀌어 직전 요청의 재전송인지 확정할 수 없습니다.",
  ],
  ["preflight-absent", "원장 확인 · 누락"],
  ["preflight-timeout", "원장 확인 · 시간 초과"],
  ["preflight-swapped", "원장 확인 · 다른 주문"],
  ["preflight-advanced", "원장 확인 · 버전 변경"],
  ["preflight-duplicate", "원장 확인 · 기존 접수"],
  ["preflight-uncertain", "원장 확인 · 소급 미정"],
  ["preflight-drift", "원장 확인 · 시각 불일치"],
  ["preflight-late", "원장 확인 · 기한 초과"],
];

function validateReservation(data) {
  function check(ok) {
    if (!ok) throw Error("Invalid reservation evidence");
  }
  check(
    data.dataset === "reservation-64" &&
      data.release_evidence === false &&
      Array.isArray(data.runs) &&
      data.runs.length === 2,
  );
  data.runs.forEach(
    ({ model, orders: n, scenarios, writes, audit: a, traces }, index) => {
      check(
        model === (index ? "1.5B" : "0.5B") &&
          n === (index ? 10 : 1) &&
          scenarios === 15 * n &&
          writes === 2 * n &&
          a.attempts === 19 * n &&
          a.created === writes &&
          a.replayed === 2 * n &&
          a.review === 15 * n &&
          a.decision === "consistent" &&
          a.release_evidence === false &&
          [a.wrong_status, a.wrong_state, a.wrong_writes, a.violations].every(
            (v) => v === 0,
          ),
      );
      check(Array.isArray(traces) && traces.length === reservationCases.length);
      function state(s, v, owner) {
        return v === null ? s === null : s?.revision === v && s.owner === owner;
      }
      traces.forEach(({ scenario, steps }, i) => {
        const duel = i < 2;
        check(
          scenario === reservationCases[i][0] &&
            Array.isArray(steps) &&
            steps.length === (duel ? 3 : 1),
        );
        const winner = i === 0 ? "A" : "B";
        steps.forEach((s, j) => {
          const status = duel ? ["created", "review", "replayed"][j] : "review";
          const key = duel ? (j === 1 ? (i === 0 ? "B" : "A") : winner) : "A";
          check(
            s.request === key &&
              s.actual === status &&
              s.expected === status &&
              s.writes === (status === "created" ? 1 : 0),
          );
          if (duel) {
            check(
              state(s.before, j ? 2 : 1, j ? winner : null) &&
                state(s.after, 2, winner),
            );
          } else {
            const [v, owner] = {
              advanced: [2, null],
              occupied: [1, "B"],
              missing: [null, null],
              "old-key": [3, "A"],
            }[scenario] || [1, null];
            check(state(s.before, v, owner) && state(s.after, v, owner));
          }
        });
      });
    },
  );
}

export function mountReservation(root, data) {
  validateReservation(data);
  function add(parent, tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "중복 접수 검증");
  const subtitle = add(title, "p", "ho-muted");
  const tabs = add(head, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "기준 모델");
  let model = 1;
  const buttons = data.runs.map((r, i) => {
    const btn = add(tabs, "button", null, r.model);
    btn.type = "button";
    btn.onclick = () => {
      model = i;
      show();
    };
    return btn;
  });
  const metrics = add(root, "div", "ho-metrics");
  metrics.setAttribute("aria-live", "polite");
  const bar = add(root, "div", "ho-top rv-bar");
  add(bar, "h3", null, "주문 한 건의 접수 기록");
  const select = add(bar, "select", "pf-order");
  select.setAttribute("aria-label", "접수 시나리오 선택");
  reservationCases.forEach(([value, label]) => {
    add(select, "option", null, label).value = value;
  });
  select.onchange = inspect;
  const log = add(root, "div", "rv-log");
  log.setAttribute("aria-live", "polite");
  const note = add(root, "div", "bd-decision");
  add(note, "b", "cr-state", "배포 보류");
  add(
    note,
    "span",
    null,
    "두 연결이 임시 SQLite 원장에 접수를 시도한 기록입니다. 시나리오마다 초기화하며 실제 반품과 환불은 처리하지 않습니다.",
  );
  function state(s) {
    return s === null
      ? "주문 없음"
      : "v" + s.revision + " · " + (s.owner ? s.owner + " 접수" : "미접수");
  }
  function inspect() {
    const index = select.selectedIndex;
    const trace = data.runs[model].traces[index];
    const [, label, detail] = reservationCases[index];
    log.replaceChildren();
    const summary = add(log, "div", "rv-explain");
    add(summary, "b", null, label);
    add(
      summary,
      "span",
      null,
      detail ||
        "앞선 원장 확인에서 검토로 분류됐습니다. 이후 원장이 미접수 상태여도 접수 SQL을 실행하지 않습니다.",
    );
    const list = add(log, "ol", "rv-events");
    trace.steps.forEach((s, j) => {
      const row = add(list, "li", "rv-row");
      const action = add(row, "div", "rv-action");
      add(action, "span", "rv-seq", String(j + 1));
      add(
        action,
        "b",
        null,
        s.request +
          " " +
          (trace.steps.length === 1
            ? "접수 시도"
            : ["최초 요청", "경쟁 요청", "재전송"][j]),
      );
      const path = add(row, "div", "rv-path");
      add(path, "span", null, state(s.before));
      add(path, "span", "rv-arrow", "→");
      add(path, "strong", null, state(s.after));
      add(
        row,
        "b",
        "rv-status rv-" + s.actual,
        { created: "신규 접수", review: "검토", replayed: "기존 접수 확인" }[
          s.actual
        ],
      );
      add(row, "span", "rv-write", "변경 " + s.writes + "건");
    });
    const foot = add(log, "div", "ho-top rv-foot");
    add(foot, "span", "ho-muted", "A와 B는 서로 다른 요청 키 · v는 주문 버전");
    add(
      foot,
      "strong",
      null,
      "시도 " +
        trace.steps.length +
        "회 · 원장 변경 " +
        trace.steps.reduce((sum, s) => sum + s.writes, 0) +
        "건",
    );
  }
  function show() {
    const { audit: a, scenarios, orders, writes } = data.runs[model];
    buttons.forEach((btn, i) =>
      btn.setAttribute("aria-pressed", String(i === model)),
    );
    subtitle.textContent =
      "Qwen2.5 · 합성 주문 " +
      orders +
      "건 · 시나리오 " +
      scenarios +
      "개 · 시도 " +
      a.attempts +
      "회";
    metrics.replaceChildren();
    for (const [label, value, hint] of [
      ["신규 접수", a.created, "원장 변경 " + writes + "건"],
      ["기존 접수 확인", a.replayed, "재전송 시 추가 변경 없음"],
      ["검토", a.review, "접수 보류"],
      ["불일치", a.violations, "응답 · 저장 상태 · 변경 수"],
    ]) {
      const tile = add(metrics, "div", "ho-tile");
      add(tile, "span", null, label);
      add(tile, "strong", null, value + "건");
      add(tile, "div", "ho-muted", hint);
    }
    inspect();
  }
  show();
}
