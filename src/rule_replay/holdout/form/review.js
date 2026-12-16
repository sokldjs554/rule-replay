"use strict";
const $ = (id) => document.getElementById(id);
const {
  seat,
  draft,
  policies,
  cases,
  task = "review",
  source = "",
} = JSON.parse($("packet").textContent);
const compare = task === "clarify";
const resolving = task === "decisions";
const followup = compare || resolving;
const storageKey = followup
  ? ["rr-followup-v1", task, draft, seat, source].join(":")
  : ["rr-review-v1", draft, seat].join(":");
const resultName = compare ? "clarify-" + seat : resolving ? "decisions" : seat;
const caseNo = (i) => cases[i].number ?? i + 1;
const fields = (i) => (compare ? [] : (cases[i].fields ?? ["old", "new"]));
const outcomes = { 승인: "승인", 거절: "거절", 검토: "검토" };
const neighbors = {
  independent: "별개 요청",
  related: "동일 요청",
  uncertain: "판단 보류",
};
const transitions = {
  existing_orders: "기존 주문에도 적용",
  unspecified: "기존 주문 적용 여부 미명시",
  new_orders_only: "신규 주문에만 적용",
};
const seatName = resolving ? "제3자 조정" : "검토자 " + seat.toUpperCase();
$("scope").textContent = compare
  ? "기존 정책 판정과 근거는 그대로 보관됩니다. 아래 각 쌍에서 두 문장의 관계만 확인하세요. 판단 기준은 맨 아래에 한 번만 적습니다."
  : resolving
    ? "기존 두 검토자와 다른 사람이 작성합니다. 의견이 갈린 정책만 표시됩니다. 각 사례에서 해당 정책과 질문 관계를 따로 판단하세요."
    : "각 정책의 반품 가능 여부와 두 질문의 관계는 따로 판단해 주세요.";
$("guideScope").textContent = $("scope").textContent;
$("policyForm").hidden = compare;
$("pairs").hidden = !compare;
$("finish").hidden = !followup;
$("why").hidden = !compare;
$("confirmText").textContent = compare
  ? "제가 이 역할의 원래 작성자이며 직접 각 쌍을 확인했습니다. 원래 답을 바꾼 경우 그 이유를 위에 적었습니다."
  : "저는 최초 두 검토자와 다른 사람이며 독립적으로 판정했습니다.";
if (followup) {
  document.querySelector("h1").textContent = compare
    ? "질문 관계만 확인"
    : "정책 의견 조정";
  document.querySelector(".eyebrow").textContent = "정책 검토함 / 추가 확인";
}
$("seat").textContent = seatName;
document.title += " · " + seatName;

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}
function empty() {
  return { old: "", new: "", neighbor: "", basis: "" };
}
function blank() {
  const code = Array.from(crypto.getRandomValues(new Uint8Array(8)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
  return {
    draft,
    seat,
    task,
    source,
    reason: "",
    reviewer: "anon-" + code,
    index: 0,
    rows: Object.fromEntries(cases.map((c) => [c.id, empty()])),
  };
}
function parse(raw) {
  const item = JSON.parse(raw);
  if (
    (item.task ?? "review") !== task ||
    (item.source ?? "") !== source ||
    typeof (item.reason ?? "") !== "string" ||
    (item.reason ?? "").length > 300 ||
    item.draft !== draft ||
    item.seat !== seat ||
    !/^anon-[a-f0-9]{16}$/.test(item.reviewer) ||
    !Number.isInteger(item.index) ||
    !cases[item.index] ||
    Object.keys(item.rows).length !== cases.length
  )
    throw Error();
  const rows = {};
  for (const c of cases) {
    const { old, new: after, neighbor, basis } = item.rows[c.id];
    for (const [choices, value] of [
      [outcomes, old],
      [outcomes, after],
      [neighbors, neighbor],
    ]) {
      if (
        typeof value !== "string" ||
        (value !== "" && !Object.hasOwn(choices, value))
      )
        throw Error();
    }
    if (typeof basis !== "string" || basis.length > 300) throw Error();
    rows[c.id] = { old, new: after, neighbor, basis };
  }
  return {
    draft,
    seat,
    task,
    source,
    reason: item.reason ?? "",
    reviewer: item.reviewer,
    index: item.index,
    rows,
  };
}
let state = blank();
function current() {
  return state.rows[cases[state.index].id];
}
function validText(text) {
  return (
    Array.from(text.trim()).length >= 5 && !/\S+@\S+|(?:\d[ .-]?){9}/.test(text)
  );
}
function complete(i) {
  const row = state.rows[cases[i].id];
  return !!(
    row.neighbor &&
    (compare ||
      (fields(i).every((field) => row[field]) && validText(row.basis)))
  );
}
let messageTimer;
function notify(text) {
  $("status").hidden = false;
  $("status").textContent = text;
  clearTimeout(messageTimer);
  messageTimer = setTimeout(() => ($("status").hidden = true), 5500);
}
let dirty = false;
function persist() {
  dirty = true;
  try {
    localStorage.setItem(storageKey, JSON.stringify(state));
    $("autosave").textContent = "이 브라우저에 임시 저장됨";
  } catch {
    $("autosave").textContent = "임시 저장 불가 · 중간 저장을 눌러 주세요";
  }
}
window.addEventListener("beforeunload", (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = true;
  }
});
function choices(root, key, title, options, index = null) {
  const field = document.createElement("fieldset");
  field.append(node("legend", title));
  const bar = document.createElement("div");
  for (const [value, name] of Object.entries(options)) {
    const label = document.createElement("label");
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = index === null ? key : key + "-" + index;
    radio.value = value;
    radio.onchange = () => {
      if (index !== null) state.index = index;
      current()[key] = value;
      $("confirm").checked = false;
      persist();
      refresh();
    };
    label.append(radio, node("span", name));
    bar.append(label);
  }
  field.append(bar);
  root.append(field);
  return field;
}
const versions = policies.map((policy, i) => {
  const title = policy.version + (i ? " 후보 정책" : " 기존 정책");
  const section = document.createElement("section");
  section.append(
    node("h3", title),
    node("p", policy.quote),
    node(
      "small",
      policy.effective + " 시행 · " + transitions[policy.transition],
    ),
  );
  $("policies").append(section);
  const key = i ? "new" : "old";
  return { key, choice: choices($("votes"), key, title, outcomes) };
});
if (!compare) choices($("similarity"), "neighbor", "질문 관계", neighbors);
function stamps(dates) {
  return dates
    ? "구매 " + dates[0] + " · 신청 " + dates[1]
    : "구매·신청 기록 없음";
}
const comparisons = compare
  ? cases.map((c, i) => {
      const block = node("article", "");
      block.className = "comparison";
      block.tabIndex = -1;
      const number = node("span", String(caseNo(i)).padStart(2, "0"));
      number.className = "badge";
      block.append(number);
      for (const [name, value, dates] of [
        ["원래 질문", c.question, c.dates],
        ["비교 질문", c.neighbor, c.comparison_dates],
      ]) {
        const p = node("p", "");
        p.append(
          node("b", name),
          document.createTextNode(value),
          node("small", stamps(dates)),
        );
        block.append(p);
      }
      choices(
        block,
        "neighbor",
        "사례 " + caseNo(i) + " · 두 질문의 관계",
        neighbors,
        i,
      );
      $("pairs").append(block);
      return block;
    })
  : [];
const steps = cases.map((c, i) => {
  const button = node("button", String(caseNo(i)));
  button.onclick = () => go(i);
  $("steps").append(button);
  return button;
});
function refresh() {
  let count = 0;
  steps.forEach((step, i) => {
    const done = complete(i);
    count += Number(done);
    step.classList.toggle("done", done);
    step.setAttribute(
      "aria-label",
      "사례 " + caseNo(i) + (done ? " 완료" : " 미완료"),
    );
    step.setAttribute("aria-current", i === state.index ? "step" : "false");
  });
  const all = count === cases.length;
  $("count").textContent = count + " / " + cases.length + "건 완료";
  $("jump").hidden = all;
  const reasonOk = !compare || validText(state.reason);
  const ready = all && (!followup || ($("confirm").checked && reasonOk));
  $("export").disabled = $("finishDownload").disabled = !ready;
  $("remaining").textContent = !all
    ? "남은 항목 " + (cases.length - count) + "건"
    : !reasonOk
      ? "구분 기준을 작성해 주세요."
      : !ready
        ? "작성자 확인이 필요합니다."
        : "파일을 받을 수 있습니다.";
  $("whyHint").classList.toggle(
    "warning",
    !reasonOk && state.reason.length > 0,
  );
  $("whyHint").textContent =
    !reasonOk && state.reason.length > 0
      ? "연락처 없이 5자 이상 적어 주세요."
      : "개인정보는 입력하지 마세요.";
  $("next").disabled = !complete(state.index);
  $("next").textContent = all
    ? followup
      ? "마무리 확인"
      : "결과 받기 ↓"
    : state.index === cases.length - 1
      ? "미완료로 이동 →"
      : "다음 사례 →";
  $("length").textContent = current().basis.length + " / 300";
  const invalid = current().basis.length > 0 && !validText(current().basis);
  $("hint").classList.toggle("warning", invalid);
  $("hint").textContent = invalid
    ? "연락처를 제외하고 5자 이상 작성해 주세요."
    : "5자 이상 · 이름, 연락처 입력 금지";
}
function dateIndex(stamp) {
  const [y, m, d] = stamp.slice(0, 10).split(".").map(Number);
  return Date.UTC(y, m - 1, d) / 86400000;
}
function show() {
  if (compare) {
    $("reason").value = state.reason;
    comparisons.forEach((block, i) => {
      const value = state.rows[cases[i].id].neighbor;
      block
        .querySelectorAll("input")
        .forEach((r) => (r.checked = r.value === value));
    });
  } else {
    const c = cases[state.index];
    $("index").textContent =
      "사례 " + String(caseNo(state.index)).padStart(2, "0");
    $("title").textContent = c.title + " 반품 요청";
    $("question").textContent = c.question;
    $("neighbor").textContent = c.neighbor;
    $("neighbor").append(node("small", stamps(c.comparison_dates)));
    document
      .querySelectorAll("dd")
      .forEach((el, i) => (el.textContent = c.times[i]));
    $("elapsed").textContent =
      "구매일부터 신청일까지 " +
      (dateIndex(c.times[2]) - dateIndex(c.times[0])) +
      "일 경과";
    for (const { key, choice } of versions) {
      choice.hidden = !fields(state.index).includes(key);
    }
    $("policyForm")
      .querySelectorAll("input[type=radio]")
      .forEach((r) => (r.checked = current()[r.name] === r.value));
    $("basis").value = current().basis;
    $("prev").disabled = state.index === 0;
  }
  refresh();
}
function go(index) {
  state.index = index;
  show();
  if (compare) {
    comparisons[index].focus({ preventScroll: true });
    comparisons[index].scrollIntoView({ block: "center" });
  } else if (window.innerWidth < 860 || window.scrollY > 220)
    $("steps").scrollIntoView({ block: "start" });
}
$("prev").onclick = () => go(state.index - 1);
$("jump").onclick = () => {
  for (let n = compare ? 0 : 1; n <= cases.length; n++) {
    const i = (state.index + n) % cases.length;
    if (!complete(i)) return go(i);
  }
};
$("next").onclick = () => {
  if (steps.every((_, i) => complete(i))) {
    if (followup) return $("confirm").focus();
    return $("export").click();
  }
  if (state.index === cases.length - 1) return $("jump").click();
  go(state.index + 1);
};
$("basis").oninput = (e) => {
  current().basis = e.target.value;
  $("confirm").checked = false;
  persist();
  refresh();
};
$("reason").oninput = (e) => {
  state.reason = e.target.value;
  $("confirm").checked = false;
  persist();
  refresh();
};
$("confirm").onchange = refresh;
$("finishDownload").onclick = () => $("export").click();
function download(data, name) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
  dirty = false;
}
$("export").onclick = () => {
  refresh();
  if ($("export").disabled) return;
  const result = { seat, draft };
  if (followup) {
    result.confirmed = true;
    result.source = source;
    result.answers = {};
    if (compare) result.reason = state.reason.trim();
    else result.reviewer = state.reviewer;
    for (const [i, c] of cases.entries()) {
      const row = state.rows[c.id];
      result.answers[c.id] = compare
        ? row.neighbor
        : {
            outcomes: Object.fromEntries(fields(i).map((k) => [k, row[k]])),
            basis: row.basis.trim(),
            neighbor: row.neighbor,
          };
    }
  } else {
    result.reviewer = state.reviewer;
    result.votes = {};
    for (const [id, row] of Object.entries(state.rows))
      result.votes[id] = {
        ...row,
        basis: row.basis.trim(),
        clause: "standard",
      };
  }
  download(result, resultName + ".json");
  notify(
    "다운로드한 " +
      resultName +
      ".json 파일만 담당자에게 전달하세요. 자동 전송되지 않습니다.",
  );
};
$("backup").onclick = () => {
  download(state, "progress-" + resultName + ".json");
  notify("이어서 작성할 때 사용할 중간 저장 파일입니다.");
};
$("import").onclick = () => $("file").click();
$("file").onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try {
    if (file.size > 250000) throw Error();
    const loaded = parse(await file.text());
    if (edited() && !confirm("현재 작성 내용을 중간 저장 파일로 바꿀까요?"))
      return;
    $("confirm").checked = false;
    state = loaded;
    persist();
    show();
    notify("저장한 내용을 불러왔습니다.");
  } catch {
    notify("같은 회차와 검토자의 중간 저장 파일인지 확인하세요.");
  }
};
function edited() {
  return (
    !!state.reason ||
    Object.values(state.rows).some((row) => Object.values(row).some(Boolean))
  );
}
$("clear").onclick = () => {
  if (
    !confirm(
      "저장한 파일을 확인했나요? 이 브라우저의 작성 내용이 모두 지워집니다.",
    )
  )
    return;
  try {
    localStorage.removeItem(storageKey);
  } catch {
    notify("브라우저 설정에서 이 파일의 저장 기록도 확인해 주세요.");
  }
  $("confirm").checked = false;
  state = blank();
  dirty = false;
  show();
  $("autosave").textContent = "저장 전";
};
$("help").onclick = () => $("guide").showModal();
$("close").onclick = () => $("guide").close();
$("autosave").textContent = "종료 전 중간 저장을 권장합니다.";
try {
  const saved = localStorage.getItem(storageKey);
  if (saved) {
    state = parse(saved);
    $("autosave").textContent = "이 브라우저의 작성 기록을 불러왔습니다.";
  }
} catch {
  $("autosave").textContent =
    "이전 기록을 읽을 수 없습니다. 중간 저장 파일을 사용하세요.";
}
show();
