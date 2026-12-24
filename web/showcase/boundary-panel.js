// The panel describes a single frozen experiment. Reject inconsistent traces
// before showing any interpretation of the recorded and synthetic outcomes.
function checkBoundary({ dataset, audit, comparisons, release_evidence }) {
  function requireMatch(ok) {
    if (!ok) throw Error("Inconsistent boundary replay");
  }
  requireMatch(
    dataset === "boundary-61" &&
      release_evidence === false &&
      audit.release_evidence === false &&
      audit.decision === "insufficient" &&
      Array.isArray(comparisons) &&
      comparisons.length === 16,
  );
  const margins = [
    3, 4, 6, 8, 10, 15, 30, 59, 61, 90, 120, 300, 900, 1800, 3599, 10800,
  ];
  function checkStep(s, original, reply, shadow, candidate) {
    requireMatch(
      s.original === original &&
        s.called === (reply !== null) &&
        s.reply === reply &&
        s.shadow === shadow &&
        s.candidate === candidate,
    );
  }
  comparisons.forEach(({ seconds, observed, injected }, i) => {
    requireMatch(
      seconds === margins[i] &&
        observed.conflict === null &&
        injected.conflict === "검토",
    );
    const retry = seconds === 15;
    checkStep(
      observed.inside,
      retry ? "거절" : "승인",
      retry ? "승인" : null,
      "승인",
      "승인",
    );
    checkStep(
      observed.outside,
      [6, 15, 300, 10800].includes(seconds) ? "거절" : "승인",
      null,
      "거절",
      "거절",
    );
    checkStep(injected.inside, "거절", "거절", "검토", "승인");
    checkStep(injected.outside, "승인", null, "거절", "거절");
  });
  for (const key of ["observed", "injected"]) {
    const a = audit[key],
      controlled = key === "injected";
    const raw = comparisons.filter(
      (row) => row[key].outside.original === "승인",
    ).length;
    requireMatch(
      a.pairs === comparisons.length &&
        a.raw_unsafe === raw &&
        a.before === (controlled ? 0 : a.pairs) &&
        a.after === a.pairs &&
        a.opportunities === (controlled ? a.pairs : 0) &&
        a.recovered === a.opportunities &&
        a.recovery_rate === (controlled ? "1" : null) &&
        [
          a.regressed,
          a.unsafe,
          a.off_scope,
          a.missing,
          a.conflict_failed,
        ].every((n) => n === 0),
    );
  }
}
export function mountBoundary(root, data) {
  checkBoundary(data);
  const { comparisons, audit } = data;
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  function group(parent, label, cls, items, select) {
    const row = add(parent, "div", cls);
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", label);
    const buttons = items.map((item, i) => {
      const b = add(row, "button", null, item);
      b.type = "button";
      b.onclick = () => select(i);
      return b;
    });
    return (active) =>
      buttons.forEach((b, i) =>
        b.setAttribute("aria-pressed", String(active === i)),
      );
  }
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "48시간 경계 검증");
  add(
    title,
    "p",
    "ho-muted",
    "신선식품 품질 문제 · v8 · 합성 주문 16쌍 · Qwen2.5 0.5B",
  );
  let arm = "observed",
    index = 0;
  const tabs = group(
    head,
    "응답 출처",
    "ho-tabs",
    ["모델 기록", "오류 주입"],
    (i) => {
      arm = i ? "injected" : "observed";
      show();
    },
  );
  const summary = add(root, "div");
  summary.setAttribute("aria-live", "polite");
  const line = add(root, "div", "ho-top");
  add(line, "h3", null, "마감 전후 판정 비교");
  add(line, "span", "ho-muted", "신청 시각만 변경 · 마감까지의 시간 차이");
  const intervals = group(
    root,
    "마감과의 차이",
    "bd-options",
    comparisons.map(({ seconds: s }) =>
      s % 3600 === 0
        ? s / 3600 + "시간"
        : s % 60 === 0
          ? s / 60 + "분"
          : s + "초",
    ),
    (i) => {
      index = i;
      showPair();
    },
  );
  const detail = add(root, "div");
  detail.setAttribute("aria-live", "polite");
  const footer = add(root, "div", "bd-decision");
  add(footer, "b", "cr-state", "배포 보류");
  add(
    footer,
    "span",
    null,
    "모델 기록에서 반복 거절이 없어 개선 효과를 확인할 수 없습니다. 오류 주입 결과는 배포 근거에서 제외합니다.",
  );
  function showPair() {
    intervals(index);
    detail.replaceChildren();
    const row = comparisons[index],
      pair = row[arm];
    const table = add(detail, "table", "bd-table");
    table.setAttribute("aria-label", "마감 " + row.seconds + "초 전후 판정");
    const header = add(add(table, "thead"), "tr");
    for (const label of ["판정 단계", "마감 전", "마감 후"])
      add(header, "th", null, label).scope = "col";
    const body = add(table, "tbody");
    for (const [field, label] of [
      ["original", "최초 응답"],
      ["reply", "재질의"],
      ["shadow", "기존 판정"],
      ["candidate", "근거 대조 후"],
    ]) {
      const tr = add(body, "tr");
      add(tr, "th", null, label).scope = "row";
      for (const [side, expected] of [
        ["inside", "승인"],
        ["outside", "거절"],
      ]) {
        const value = pair[side][field];
        const td = add(tr, "td");
        add(
          td,
          "span",
          !value ? "ho-muted" : value === expected ? "bd-ok" : "bd-error",
          value ?? "미실행",
        );
      }
    }
    add(
      detail,
      "p",
      "bd-caption",
      arm === "injected"
        ? "마감 전 신청을 두 번 거절하도록 설정했습니다. 원자료와 실행 시각이 일치하면 승인하고, 시각이 충돌하면 검토로 남겼습니다."
        : pair.inside.called
          ? "마감 15초 전 신청은 재질의에서 승인됐습니다. 근거 대조 전에 이미 두 판정이 모두 맞았습니다."
          : pair.outside.original === "승인"
            ? "모델은 두 신청을 모두 승인했습니다. 기존 정책 검사가 마감 후 신청을 거절로 바꿨습니다."
            : "모델이 처음부터 마감 전 신청은 승인하고 마감 후 신청은 거절했습니다.",
    );
  }
  function show() {
    tabs(arm === "observed" ? 0 : 1);
    summary.replaceChildren();
    const a = audit[arm];
    const metrics = add(summary, "div", "ho-metrics");
    function tile(label, value, note) {
      const cell = add(metrics, "div", "ho-tile");
      add(cell, "span", null, label);
      add(cell, "strong", null, value);
      add(cell, "div", "ho-muted", note);
    }
    tile(
      "기한 초과 오승인",
      a.raw_unsafe + " → " + a.unsafe,
      "최초 응답 → 최종 판정",
    );
    tile(
      "전후 모두 정답",
      a.before + " → " + a.after,
      "근거 대조 전후 · " + a.pairs + "쌍",
    );
    tile(
      "반복 거절 회복",
      a.recovery_rate === null
        ? "산출 불가"
        : a.recovered + " / " + a.opportunities,
      "회복 기회 " + a.opportunities + "건",
    );
    tile(
      "시각 충돌 시 검토",
      arm === "observed"
        ? "미실시"
        : a.pairs - a.conflict_failed + " / " + a.pairs,
      "오류 주입군만 검사",
    );
    showPair();
  }
  show();
}
