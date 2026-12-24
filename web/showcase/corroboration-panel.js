export function mountCorroboration(root, data) {
  const { audit, controls, v7, v8 } = data;
  if (
    data.dataset !== "corroboration-59" ||
    data.release_evidence !== false ||
    audit.release_evidence !== false ||
    audit.decision !== "retest" ||
    audit.orders !== 48 ||
    audit.repeated_orders !== 2 ||
    audit.repaired_orders !== 2 ||
    audit.repeated_cells !== 4 ||
    audit.recovered_cells !== 4 ||
    data.verified_windows !== 96 ||
    data.retained !== 92 ||
    [
      audit.regressed,
      audit.unsafe,
      audit.off_scope,
      audit.remaining,
      audit.missing,
    ].some((n) => n !== 0) ||
    [v7, v8].some((v) => v.total !== 48 || v.before !== 46 || v.after !== 48)
  )
    throw Error("Invalid corroboration replay");
  const choices = [
    [
      "original",
      "원자료",
      "주문과 조항의 연결 키가 일치합니다. 시행 조건을 충족하고, 복원한 기한과 경과량이 실행 기록과 같아 승인을 제안했습니다.",
    ],
    [
      "missing_source",
      "근거 누락",
      "주문 시각과 정책 조항이 없어 반품 기한을 다시 계산할 수 없습니다.",
    ],
    [
      "wrong_source",
      "키 불일치",
      "연결 키가 달라 같은 주문과 정책 조항에서 나온 근거인지 확인할 수 없습니다.",
    ],
    [
      "unconfirmed",
      "시행 전 신청",
      "시행일을 신청일 다음 날로 옮겼습니다. 신청 당시에는 이 판본을 적용할 수 없습니다.",
    ],
    [
      "conflict",
      "기한 불일치",
      "조항의 기한을 하루 늘렸습니다. 여전히 기한 안이지만 실행 기록과 기한이 달라 검토를 유지합니다.",
    ],
  ];
  const indexed = new Map(controls.map((c) => [c.reason, c]));
  if (
    controls.length !== choices.length - 1 ||
    choices
      .slice(1)
      .some(
        ([key]) =>
          indexed.get(key)?.reviewed !== audit.repeated_cells ||
          indexed.get(key)?.proposed !== 0,
      )
  )
    throw Error("Invalid corroboration control");
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "반복 거절 근거 대조");
  add(
    title,
    "p",
    "ho-muted",
    "합성 주문 " +
      audit.orders +
      "건 · 두 판본의 저장 기록 " +
      data.verified_windows +
      "개 재생",
  );
  add(head, "strong", "cr-state", "배포 보류");
  const grid = add(root, "div", "cr-grid");
  const scores = add(grid, "div");
  add(scores, "h3", null, "정책 판본별 정답 수");
  for (const [label, v] of [
    ["v8 변경", v8],
    ["v7 기존", v7],
  ]) {
    const line = add(scores, "div", "cr-row");
    add(line, "b", null, label);
    add(line, "span", null, v.before + " → " + v.after + " / " + v.total);
    add(line, "strong", null, "+" + (v.after - v.before) + "개");
    const bar = add(line, "progress", "cr-track");
    bar.setAttribute("aria-hidden", "true");
    bar.max = v.total;
    bar.value = v.before;
  }
  const legend = add(scores, "div", "cr-legend");
  add(legend, "span", null, "기존 정답 " + data.retained + "개");
  add(legend, "span", null, "추가 회복 " + audit.recovered_cells + "개");
  add(
    scores,
    "p",
    "cr-context",
    "일반 상품 주문 2건에서 첫 응답과 재질의가 모두 거절이었습니다. 두 판본 모두 신청 기한 안으로 확인됐습니다.",
  );
  const card = add(grid, "div", "cr-card");
  add(card, "h3", null, "근거가 달라지면 어떻게 될까요?");
  add(
    card,
    "p",
    "ho-muted",
    "반복 거절 " + audit.repeated_cells + "개에 같은 조건을 적용해 비교합니다.",
  );
  const toggles = add(card, "div", "cr-options");
  toggles.setAttribute("role", "group");
  toggles.setAttribute("aria-label", "근거 조건");
  const buttons = choices.map(([, label], i) => {
    const button = add(toggles, "button", null, label);
    button.type = "button";
    button.onclick = () => select(i);
    return button;
  });
  const result = add(card, "div", "cr-result");
  result.setAttribute("aria-live", "polite");
  function select(i) {
    buttons.forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
    const [key, , note] = choices[i];
    const item = indexed.get(key) ?? {
      proposed: audit.recovered_cells,
      reviewed: audit.remaining,
    };
    result.replaceChildren();
    const stats = add(result, "div", "cr-stats");
    add(stats, "b", null, i === 0 ? "원자료 재생" : "대조 검사");
    add(stats, "strong", null, "승인 제안 " + item.proposed + "개");
    add(stats, "strong", null, "검토 유지 " + item.reviewed + "개");
    add(result, "p", null, note);
  }
  select(0);
  const note = add(root, "div", "cr-note");
  add(note, "strong", null, "설계에 사용한 표본");
  add(
    note,
    "span",
    null,
    "회귀 " +
      audit.regressed +
      "개 · 오승인 " +
      audit.unsafe +
      "개 · 누락 " +
      audit.missing +
      "개",
  );
  add(
    note,
    "p",
    null,
    "수정 규칙을 설계할 때 본 주문으로 검증했습니다. 모델을 다시 호출하거나 실제 반품을 승인하지 않았습니다.",
  );
}
