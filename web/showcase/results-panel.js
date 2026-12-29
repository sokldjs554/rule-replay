function mountResults(data, alerts) {
  function node(tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    return el;
  }
  const fault = byId("rs-fault");
  function card(key, label) {
    const row = data.replays.find((r) => r.fault === key);
    const summary = {
      none: "접수 완료를 안내했고 원장과 일치합니다. 검토와 승인이 남았습니다.",
      missing: "접수 완료를 안내했지만 원장에 기록이 없습니다.",
      unavailable:
        "접수 완료를 안내했지만 원장을 읽지 못했습니다. 접수 여부를 확인해야 합니다.",
      reject: "새 기한 안의 주문을 예전 규칙에 따라 거절했습니다.",
      wrong_clause:
        "별도 기한인 48시간을 넘긴 주문을 일반 상품으로 처리했습니다.",
    };
    const box = document.createElement("article");
    box.dataset.gate = row.gate;
    box.append(
      node(
        "small",
        label +
          " · " +
          (row.case === "R10" ? "일반 상품 10일째" : "신선식품 72시간 경과"),
      ),
      node(
        "strong",
        row.tickets === null
          ? "원장 확인 불가"
          : "원장 접수 " + row.tickets + "건",
      ),
      node("b", { block: "배포 차단", hold: "배포 보류" }[row.gate]),
      node("p", summary[key]),
      node("code", row.verdict),
    );
    return box;
  }
  function compare() {
    byId("rs-cases").replaceChildren(
      card("none", "기준"),
      card(fault.value, "비교"),
    );
  }
  fault.onchange = compare;
  compare();
  const [old, now] = data.verdicts;
  const [chat, tools, ledger] = data.resolution;
  const c = data.causes;
  const [small, large] = data.models;
  const options = {
    verdicts: [
      ["기존 기준", old.correct, old.trials],
      ["판본별 기준", now.correct, now.trials],
      `원본 ${old.cases}건을 변형한 합성 실행입니다. 의도한 변경 ${old.intended}건의 오차단은 ${old.false_blocks}건에서 ${now.false_blocks}건으로 줄었습니다.`,
    ],
    resolution: [
      ["대화", chat.false, chat.known],
      ["도구 기록", tools.false, tools.known],
      ["원장 대조", ledger.false, ledger.known],
      `낮을수록 좋습니다. 해결로 분류한 건 중 확인할 수 없었던 대화 ${chat.unknown}건, 도구 기록 ${tools.unknown}건, 원장 대조 ${ledger.unknown}건은 각각 분모에서 제외했습니다.`,
    ],
    causes: [
      ["단일 원인", c.single_hits, c.single_trials],
      ["복합 원인", c.multi_exact, c.multi_trials],
      `원인 전체가 일치한 비율입니다. 복합 원인에서 보류한 ${c.multi_abstained}건은 오답으로 집계했습니다.`,
    ],
    models: [
      ...data.models.map((r) => [r.model, r.raw, r.pairs]),
      `Qwen2.5가 기한 양쪽을 모두 맞힌 쌍입니다. 근거 대조 후에는 0.5B가 ${small.final}/${small.pairs}, 1.5B가 ${large.final}/${large.pairs}입니다. 재질의는 각각 ${small.retries}회와 ${large.retries}회였습니다.`,
    ],
    retest: [
      ...data.retest.flatMap((r) => [
        [r.version + " 적용 전", r.novel_before, r.novel],
        [r.version + " 적용 후", r.novel_after, r.novel],
      ]),
      "기존에 맞힌 조건을 유지했습니다. 적용 전부터 모두 맞혀 신규 조건에서의 개선 효과는 확인할 수 없습니다.",
    ],
  };
  const impact = data.influence;
  const omit = byId("rs-omit");
  const analysis = byId("rs-influence");
  const labels = {
    robust: "어느 한 원본을 빼도 개선이 유지됐습니다.",
    fragile: "일부 원본을 빼면 개선이 사라집니다.",
    no_gain: "전체 표본에서 순개선이 없습니다.",
    insufficient: "비교할 원본이 부족합니다.",
  };
  byId("rs-limit").textContent =
    labels[impact.status] + " 이 표본에서의 결과만 보여 줍니다.";
  for (const row of impact.rows) omit.add(new Option(row.omitted, row.omitted));
  function displayImpact() {
    const row = impact.rows[omit.selectedIndex];
    if (!row) return;
    byId("rs-impact").replaceChildren(
      node(
        "span",
        row.omitted + " 실행 " + (old.trials - row.remaining) + "건 제외",
      ),
      node("b", "남은 실행 " + row.remaining + "건"),
      node("b", "개선 " + row.gained + "건"),
      node("b", "손실 " + row.lost + "건"),
    );
  }
  if (impact.rows.length) {
    omit.value = impact.rows.reduce((a, b) =>
      a.gained - a.lost <= b.gained - b.lost ? a : b,
    ).omitted;
    omit.onchange = displayImpact;
    displayImpact();
  } else omit.disabled = true;
  const metric = byId("rs-metric");
  function measure() {
    const box = byId("rs-measure");
    analysis.hidden = metric.value !== "verdicts";
    const rows = options[metric.value];
    box.replaceChildren();
    for (const [title, value, total] of rows.slice(0, -1)) {
      const line = document.createElement("div");
      const bar = document.createElement("progress");
      bar.max = total;
      bar.value = value;
      bar.setAttribute("aria-label", title);
      line.append(node("b", title), bar, node("strong", value + " / " + total));
      box.append(line);
    }
    box.append(node("p", rows.at(-1)));
  }
  metric.onchange = measure;
  measure();
  const attempt = byId("rs-attempt");
  const status = byId("rs-status");
  for (const a of alerts.filter((a) => a.attempt === 1)) {
    status.add(
      new Option(
        a.status === null
          ? "응답 유실"
          : a.status === 200
            ? "200 · 수신 미확인"
            : a.status + " · " + a.retry_after + "초 요청",
      ),
    );
  }
  function plan() {
    const row = alerts[status.selectedIndex * 4 + Number(attempt.value) - 1];
    byId("rs-plan").textContent = {
      review: "수동 확인 · 수신 여부가 불분명해 자동 재발송을 보류합니다.",
      retry:
        row.delay +
        "초 뒤 재시도 · 서버 요청 시간과 기본 대기 중 더 긴 시간을 적용합니다.",
      stop:
        "전송 중단 · " +
        (row.attempt === 4
          ? "시도 횟수 한도에 도달했습니다."
          : "요청한 대기 시간이 60초를 넘었습니다."),
    }[row.action];
  }
  attempt.onchange = status.onchange = plan;
  plan();
}
