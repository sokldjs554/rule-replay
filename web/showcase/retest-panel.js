export function mountRetest(root, data) {
  const { result, audit, review } = data;
  const groups = [
    ["overall", "전체 주문"],
    ["novel", "새 조건"],
    ["seen", "기존 조건"],
  ];
  const versions = [
    ["v8", "v8 변경"],
    ["v7", "v7 기존"],
  ];
  function fraction(value) {
    if (typeof value !== "string" || !/^-?\d+(\/\d+)?$/.test(value))
      throw Error("Missing measured fraction");
    const [p, q = 1] = value.split("/").map(Number);
    if (!q || Math.abs(p) > q) throw Error("Invalid delta");
    return p / q;
  }
  function pp(value) {
    const n = fraction(value) * 100;
    return (n > 0 ? "+" : "") + n.toFixed(2) + "%p";
  }
  const { regressed, unsafe, off_scope, remaining, missing } = audit;
  const expected =
    regressed || unsafe || off_scope
      ? "stop"
      : remaining || missing
        ? "hold"
        : !result.v8.novel.improved
          ? "insufficient"
          : "observed";
  if (
    data.dataset !== "retest-60" ||
    [data, review, audit, result].some((x) => x.release_evidence !== false) ||
    audit.orders !== 48 ||
    data.original.calls !== 96 ||
    result.decision !== expected ||
    review.issues !== 9 ||
    review.agreed_orders !== 41 ||
    review.versions.v8.same !== 42 ||
    review.versions.v7.same !== 45 ||
    result.v8.novel.n !== 19 ||
    result.v7.novel.n !== 17
  )
    throw Error("Invalid independent retest");
  for (const [version] of versions) {
    const totals = result[version],
      counts = data[version];
    if (
      totals.overall.n !== 48 ||
      ["n", "distinct", "improved", "regressed"].some(
        (k) => totals.overall[k] !== totals.seen[k] + totals.novel[k],
      ) ||
      ["before", "after", "repeat_denials"].some(
        (k) => counts.overall[k] !== counts.seen[k] + counts.novel[k],
      )
    )
      throw Error("Invalid split");
    for (const [key] of groups) {
      const { n, distinct, improved, regressed, micro, macro } = totals[key];
      const { before, after, repeat_denials } = counts[key];
      if (
        !n ||
        !distinct ||
        [n, distinct, improved, regressed, before, after, repeat_denials].some(
          (v) => !Number.isInteger(v) || v < 0 || v > n,
        ) ||
        after - before !== improved - regressed ||
        Math.abs(fraction(micro) - (after - before) / n) > 1e-10 ||
        !Number.isFinite(fraction(macro))
      )
        throw Error("Inconsistent counts");
    }
  }
  if (
    audit.recovered_cells !==
      result.v7.overall.improved + result.v8.overall.improved ||
    audit.remaining !== 96 - data.v7.overall.after - data.v8.overall.after ||
    audit.regressed !==
      result.v7.overall.regressed + result.v8.overall.regressed ||
    audit.repeated_cells !==
      data.v7.overall.repeat_denials + data.v8.overall.repeat_denials
  )
    throw Error("Inconsistent safety audit");
  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  }
  const head = add(root, "div", "ho-top");
  const title = add(head, "div");
  add(title, "h2", null, "새 주문 독립 재평가");
  add(
    title,
    "p",
    "ho-muted",
    "합성 주문 48건 · Qwen2.5 0.5B · 최초 응답 96회 · 재질의 " +
      data.retry.calls +
      "회",
  );
  const tabs = add(head, "div", "ho-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "재평가 판본");
  const content = add(root, "div", "re-content");
  content.setAttribute("aria-live", "polite");
  const buttons = versions.map(([key, label]) => {
    const btn = add(tabs, "button", null, label);
    btn.type = "button";
    btn.onclick = () => show(key);
    return btn;
  });
  function show(version) {
    buttons.forEach((b, i) =>
      b.setAttribute("aria-pressed", String(versions[i][0] === version)),
    );
    content.replaceChildren();
    const cells = result[version];
    const counts = data[version];
    const metrics = add(content, "div", "re-metrics");
    for (const [key, label] of groups) {
      const m = cells[key],
        c = counts[key];
      const tile = add(metrics, "div", "re-tile");
      const top = add(tile, "div", "ho-top");
      add(top, "b", null, label);
      add(top, "span", "ho-muted", m.n + "건");
      const line = add(tile, "div", "re-line");
      add(line, "strong", null, c.before + " → " + c.after);
      add(line, "span", null, "정답");
      const track = add(tile, "div", "re-track");
      track.setAttribute("aria-hidden", "true");
      add(track, "span", "re-base").style.width = (100 * c.before) / m.n + "%";
      add(track, "span", "re-final").style.width = (100 * c.after) / m.n + "%";
      add(
        tile,
        "div",
        "re-detail",
        "반복 거절 " + c.repeat_denials + "개 · 회복 " + m.improved + "개",
      );
    }
    const legend = add(content, "div", "re-legend");
    add(legend, "span", null, "재질의 적용 후");
    add(legend, "span", null, "근거 대조 추가 후");
    const note = add(content, "div", "re-box");
    const deltas = add(note, "div", "re-deltas");
    for (const [text, metric] of [
      ["주문별 변화", cells.overall.micro],
      ["조건별 평균 변화", cells.overall.macro],
    ]) {
      const item = add(deltas, "div");
      add(item, "span", null, text);
      add(item, "strong", null, pp(metric));
    }
    add(
      note,
      "p",
      null,
      version +
        "의 서로 다른 수치 조건은 " +
        cells.overall.distinct +
        "개입니다. 조건별 평균에서는 같은 조건의 주문이 여러 건이어도 한 조건에 같은 가중치를 줍니다.",
    );
  }
  show("v8");
  const footer = add(root, "div", "re-audit");
  const labels = {
    stop: "안전 검사 실패",
    hold: "추가 검토 필요",
    insufficient: "새 조건에서 개선 근거 부족",
    observed: "새 조건에서 개선 관측",
  };
  const reason = {
    stop: "회귀, 오승인 또는 범위 밖 변경이 발생했습니다.",
    hold: "오답이나 누락이 남아 추가 검토가 필요합니다.",
    insufficient:
      data.v8.novel.repeat_denials === 0
        ? "v8 새 조건 19건에서 반복 거절이 발생하지 않아 수정 효과를 확인할 기회가 없었습니다."
        : "v8 새 조건에서 회복된 오답이 없습니다.",
    observed:
      "새 조건에서 오답을 회복했습니다. 표본 수가 작아 다른 주문에 대한 효과는 더 검증해야 합니다.",
  };
  const status = add(footer, "div", "ho-top");
  add(status, "strong", null, labels[result.decision]);
  add(status, "span", "cr-state", "배포 보류");
  add(footer, "p", null, reason[result.decision]);
  add(
    footer,
    "p",
    "ho-muted",
    "두 판본 합계 · 회귀 " +
      regressed +
      "개 · 오승인 " +
      unsafe +
      "개 · 누락 " +
      missing +
      "개 · 남은 오답 " +
      remaining +
      "개",
  );
  const details = add(root, "details", "re-method");
  add(details, "summary", null, "정답표와 새 조건 판별 기준");
  add(
    details,
    "p",
    null,
    "검토자 두 명의 최초 일치는 v7 45/48, v8 42/48입니다. 불일치한 9개만 정책에 따라 조정해 모델 실행 전에 정답표를 확정했습니다.",
  );
  add(
    details,
    "p",
    null,
    "경과량, 기한, 단위, 경계 포함 여부, 적용 여부를 같은 판본의 과거 기록과 비교합니다. 한 주문에 두 판본을 적용했으므로 독립 주문 수는 48건입니다.",
  );
}
