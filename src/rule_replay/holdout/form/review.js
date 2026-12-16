"use strict";
const $ = (id) => document.getElementById(id);
const { seat, draft, policies, cases } = JSON.parse($("packet").textContent);
const storageKey = ["rr-review-v1", draft, seat].join(":");
const outcomes = { 승인: "승인", 거절: "거절", 검토: "검토" };
const neighbors = {
  independent: "다른 사례",
  related: "같은 사례",
  uncertain: "모르겠음",
};
const transitions = {
  existing_orders: "기존 주문에도 적용",
  unspecified: "기존 주문 적용 여부 미명시",
  new_orders_only: "신규 주문에만 적용",
};
const seatName = "검토자 " + seat.toUpperCase();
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
    reviewer: "anon-" + code,
    index: 0,
    rows: Object.fromEntries(cases.map((c) => [c.id, empty()])),
  };
}
function parse(raw) {
  const item = JSON.parse(raw);
  if (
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
  return { draft, seat, reviewer: item.reviewer, index: item.index, rows };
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
function complete(row) {
  return !!(row.old && row.new && row.neighbor && validText(row.basis));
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
function choices(root, key, title, options) {
  const field = document.createElement("fieldset");
  field.append(node("legend", title));
  const bar = document.createElement("div");
  for (const [value, name] of Object.entries(options)) {
    const label = document.createElement("label");
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = key;
    radio.value = value;
    radio.onchange = () => {
      current()[key] = value;
      persist();
      refresh();
    };
    label.append(radio, node("span", name));
    bar.append(label);
  }
  field.append(bar);
  $(root).append(field);
}
policies.forEach((policy, i) => {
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
  choices("votes", i ? "new" : "old", title, outcomes);
});
choices("similarity", "neighbor", "사례 관계", neighbors);
const steps = cases.map((c, i) => {
  const button = node("button", String(i + 1));
  button.onclick = () => go(i);
  $("steps").append(button);
  return button;
});
function refresh() {
  let count = 0;
  steps.forEach((step, i) => {
    const done = complete(state.rows[cases[i].id]);
    count += Number(done);
    step.classList.toggle("done", done);
    step.setAttribute(
      "aria-label",
      "사례 " + (i + 1) + (done ? " 완료" : " 미완료"),
    );
    step.setAttribute("aria-current", i === state.index ? "step" : "false");
  });
  const all = count === cases.length;
  $("count").textContent = count + " / " + cases.length + "건 완료";
  $("jump").hidden = all;
  $("export").disabled = !all;
  $("next").disabled = !complete(current());
  $("next").textContent = all
    ? "결과 받기 ↓"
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
function show() {
  const c = cases[state.index];
  $("index").textContent = "사례 " + String(state.index + 1).padStart(2, "0");
  $("title").textContent = c.title + " 반품 요청";
  $("question").textContent = c.question;
  $("neighbor").textContent = c.neighbor;
  document
    .querySelectorAll("dd")
    .forEach((el, i) => (el.textContent = c.times[i]));
  document
    .querySelectorAll("input[type=radio]")
    .forEach((r) => (r.checked = current()[r.name] === r.value));
  $("basis").value = current().basis;
  $("prev").disabled = state.index === 0;
  refresh();
}
function go(index) {
  state.index = index;
  show();
  if (window.innerWidth < 860 || window.scrollY > 220)
    $("steps").scrollIntoView({ block: "start" });
}
$("prev").onclick = () => go(state.index - 1);
$("jump").onclick = () => {
  for (let n = 1; n <= cases.length; n++) {
    const i = (state.index + n) % cases.length;
    if (!complete(state.rows[cases[i].id])) return go(i);
  }
};
$("next").onclick = () => {
  if (!$("export").disabled) return $("export").click();
  if (state.index === cases.length - 1) return $("jump").click();
  go(state.index + 1);
};
$("basis").oninput = (e) => {
  current().basis = e.target.value;
  persist();
  refresh();
};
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
  if (!Object.values(state.rows).every(complete)) return;
  const votes = {};
  for (const [id, row] of Object.entries(state.rows))
    votes[id] = { ...row, basis: row.basis.trim(), clause: "standard" };
  download({ seat, draft, reviewer: state.reviewer, votes }, seat + ".json");
  notify(
    "다운로드한 " +
      seat +
      ".json 파일만 담당자에게 전달하세요. 자동 전송되지 않습니다.",
  );
};
$("backup").onclick = () => {
  download(state, "progress-" + seat + ".json");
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
    state = loaded;
    persist();
    show();
    notify("저장한 내용을 불러왔습니다.");
  } catch {
    notify("같은 회차와 검토자의 중간 저장 파일인지 확인하세요.");
  }
};
function edited() {
  return Object.values(state.rows).some((row) =>
    Object.values(row).some(Boolean),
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
