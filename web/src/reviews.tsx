import { ProjectLink } from "./project-link";
import { useEffect, useLayoutEffect, useState } from "react";
import {
  ArrowRight,
  Check,
  ChevronDown,
  Inbox,
  Plus,
  Send,
} from "lucide-react";
import {
  activeReview,
  cast,
  rememberRound,
  reviewIds,
  reviewSheet,
  type ReviewSheet,
  type Seat,
} from "./api";
import "./reviews.css";

const roles = { a: "검토자 A", b: "검토자 B", arbiter: "조정자" };
const stages = {
  open: "미검토",
  waiting: "한 명 제출",
  conflict: "조정 필요",
  agreed: "합의",
  resolved: "조정 완료",
};
const outcomes = ["승인", "거절", "검토"];
const date = (iso: string) =>
  new Date(iso).toLocaleString("ko-KR", {
    month: "numeric",
    day: "numeric",
    timeZone: "Asia/Seoul",
  });
const stamp = (iso: string) =>
  new Date(iso).toLocaleString("ko-KR", {
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
    timeZone: "Asia/Seoul",
  });

function VoteForm({
  sheet,
  index,
  save,
  wait,
  release,
}: {
  sheet: ReviewSheet;
  index: number;
  save: (next: ReviewSheet) => void;
  wait: (saving: boolean) => void;
  release: () => void;
}) {
  const item = sheet.items[index],
    c = item.case;
  const [old, setOld] = useState(""),
    [next, setNext] = useState(""),
    [note, setNote] = useState("");
  const [error, fail] = useState("");
  const adjust = sheet.seat === "arbiter";
  const editable =
    sheet.current && !item.submitted && (!adjust || item.stage === "conflict");
  const validNote =
    /^[가-힣0-9 .,·!?()\n]+$/.test(note) &&
    (note.match(/[가-힣]/g)?.length ?? 0) >= 4 &&
    (note.match(/[0-9]/g)?.length ?? 0) <= 6;
  const ready = old && next && note.trim().length >= 5 && validNote;
  async function submit() {
    wait(true);
    fail("");
    try {
      save(
        await cast(sheet, c.id, {
          old,
          new: next,
          note: note.trim(),
          clause: c.references[0],
        }),
      );
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  return (
    <section className="rv-decision">
      <div className="rv-kicker">
        {adjust ? "조정 판정" : "독립 판정"} · {roles[sheet.seat]}
      </div>
      <h2>{editable ? "어떻게 처리해야 하나요?" : stages[item.stage]}</h2>
      {item.votes.map((v) => (
        <div className="rv-slip" key={v.seat}>
          <strong>
            {roles[v.seat]} · {v.old} → {v.new}
          </strong>
          <p>{v.note}</p>
          <small>{stamp(new Date(v.at * 1000).toISOString())}</small>
        </div>
      ))}
      {editable ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (ready) void submit();
          }}
        >
          {["v7 기존 정책", "v8 후보 정책"].map((label, i) => (
            <fieldset key={label}>
              <legend>{label}</legend>
              <div>
                {outcomes.map((o) => (
                  <label key={o}>
                    <input
                      type="radio"
                      name={label}
                      value={o}
                      checked={(i ? next : old) === o}
                      onChange={() => (i ? setNext(o) : setOld(o))}
                    />
                    <span>{o}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          <p>
            검토를 선택하면 자동 접수를 보류하고 담당자에게 확인을 요청합니다.
          </p>
          <label className="rv-memo">
            검토 근거
            <textarea
              required
              maxLength={200}
              rows={4}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="원문과 신청 시각을 근거로 작성해 주세요."
            />
          </label>
          <small>
            한글 4자 포함 5~200자 · 숫자 최대 6개
            <br />
            개인정보 입력 금지
            <br />
            제출한 판정은 이 회차에서 수정할 수 없습니다.
          </small>
          {note.trim().length >= 5 && !validNote && (
            <p role="alert">한글과 숫자, 기본 문장 부호로 작성해 주세요.</p>
          )}
          {error && <p role="alert">{error}</p>}
          <button type="submit" disabled={!ready} className="primary">
            <Send />
            {adjust ? "조정 결과 제출" : "판정 제출"}
          </button>
        </form>
      ) : (
        <>
          {item.submitted && (
            <div className="rv-saved" role="status">
              <Check />
              판정 저장 완료
            </div>
          )}
          <p>
            {!sheet.current
              ? "원본이 변경됐습니다. 새 회차로 시작하세요."
              : item.stage === "waiting"
                ? "나머지 한 명이 제출할 때까지 의견이 서로 공개되지 않습니다."
                : item.stage === "conflict"
                  ? "두 의견이 다릅니다. 조정자 역할에서 검토해 주세요."
                  : item.stage === "open"
                    ? "조정자는 두 판정이 다른 사례만 처리할 수 있습니다."
                    : "두 판정과 근거가 보존됩니다."}
          </p>
          {c.id === "T01" && ["agreed", "resolved"].includes(item.stage) && (
            <button onClick={release}>
              배포 관제에서 검증
              <ArrowRight />
            </button>
          )}
        </>
      )}
    </section>
  );
}

const ratio = (value: number | null) =>
  value === null ? "—" : (value * 100).toFixed(1) + "%";

function VersionAgreement({
  sheet,
  open,
}: {
  sheet: ReviewSheet;
  open: (id: string) => void;
}) {
  return (
    <div className="rv-versions">
      {(["old", "new"] as const).map((arm) => {
        const entry = sheet.stats.by_version[arm];
        const version = (arm === "old" ? sheet.before : sheet.after).policy
          .version;
        const title = version + (arm === "old" ? " 기존 정책" : " 후보 정책");
        return (
          <div
            role="group"
            aria-label={title + " 일치도"}
            key={arm}
            className="rv-version"
          >
            <header>
              <strong>{title}</strong>
              <span>불일치 {entry.disputes.length}건</span>
            </header>
            <dl>
              <div>
                <dt>관측 일치율</dt>
                <dd>{ratio(entry.observed)}</dd>
              </div>
              <div>
                <dt>우연 일치율</dt>
                <dd>{ratio(entry.expected)}</dd>
              </div>
              <div>
                <dt>Cohen κ</dt>
                <dd>{entry.kappa?.toFixed(3) ?? "—"}</dd>
              </div>
            </dl>
            {entry.kappa === null && (
              <p>
                {entry.paired === 0
                  ? "두 검토자가 모두 제출한 사례가 없습니다."
                  : "우연 일치율이 100%여서 κ를 계산할 수 없습니다."}
              </p>
            )}
            {entry.disputes.length > 0 && (
              <div className="rv-disputes">
                {entry.disputes.map((id) => (
                  <button
                    key={id}
                    aria-label={version + " 불일치 사례 " + id + " 보기"}
                    onClick={() => open(id)}
                  >
                    {id}
                    <ArrowRight size={14} />
                  </button>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function ReviewDesk({ release }: { release: () => void }) {
  const [sheet, setSheet] = useState<ReviewSheet>(),
    [error, fail] = useState("");
  const [index, choose] = useState(0),
    [filter, setFilter] = useState("all"),
    [busy, wait] = useState(false);
  async function load(id: string | null, seat: Seat, reset = false) {
    wait(true);
    fail("");
    try {
      const next = await reviewSheet(id, seat);
      rememberRound(next.id);
      setSheet(next);
      if (reset) {
        choose(0);
        setFilter("all");
      }
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    void load(activeReview(), "a");
  }, []);
  function select(index: number) {
    choose(index);
  }
  useLayoutEffect(() => {
    function jump(e: KeyboardEvent) {
      if (
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement ||
        e.target instanceof HTMLSelectElement ||
        !sheet ||
        busy
      )
        return;
      if (e.key !== "j" && e.key !== "k") return;
      const ids = sheet.items.flatMap((x, i) =>
        filter === "all" || filter === x.stage ? [i] : [],
      );
      const pos = ids.indexOf(index);
      const to = ids[pos + (e.key === "j" ? 1 : -1)];
      if (to !== undefined) {
        select(to);
        document
          .getElementById("review-row-" + to)
          ?.scrollIntoView({ block: "nearest" });
      }
    }
    window.addEventListener("keydown", jump);
    return () => window.removeEventListener("keydown", jump);
  }, [sheet, index, busy, filter]);
  if (!sheet)
    return (
      <section className="data-card">
        {error || "검토 원문을 불러오는 중…"}
        {error && (
          <button disabled={busy} onClick={() => load(null, "a", true)}>
            새 회차 시작
          </button>
        )}
      </section>
    );
  const item = sheet.items[index],
    c = item.case,
    stats = sheet.stats;
  const clause = (doc: ReviewSheet["before"]) =>
    doc.clauses.find((x) => x.key === c.references[0])!;
  const before = clause(sheet.before),
    after = clause(sheet.after);
  const effective = sheet.after.policy.effective_from + "T00:00:00+09:00";
  const timeline = [
    ["구매", c.purchase],
    ["수령", c.receipt],
    ["시행", effective],
    ["신청", c.requested],
  ].sort((a, b) => Date.parse(a[1]) - Date.parse(b[1]));
  const visible = sheet.items.flatMap((x, i) =>
    filter === "all" || filter === x.stage ? [i] : [],
  );
  return (
    <div className="rv">
      <div className="rv-tools">
        <label>
          모의 역할
          <select
            disabled={busy}
            value={sheet.seat}
            onChange={(e) => load(sheet.id, e.target.value as Seat)}
          >
            {Object.entries(roles).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          검토 회차
          <select
            disabled={busy}
            value={sheet.id}
            onChange={(e) => load(e.target.value, "a", true)}
          >
            {reviewIds().map((id) => (
              <option key={id} value={id}>
                {id.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
        <button disabled={busy} onClick={() => load(null, "a", true)}>
          <Plus />새 회차
        </button>
        <div className="rv-progress">
          예비 정답표{" "}
          <b>
            {stats.finalized} / {sheet.items.length}
          </b>
          <progress value={stats.finalized} max={sheet.items.length} />
        </div>
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="rv-grid" inert={busy}>
        <section className="rv-list">
          <h2>
            <Inbox />
            할당된 사례
          </h2>
          <select
            aria-label="검토 상태"
            value={filter}
            onChange={(e) => {
              const v = e.target.value;
              setFilter(v);
              const found = sheet.items.findIndex(
                (x) => v === "all" || x.stage === v,
              );
              if (found >= 0) choose(found);
            }}
          >
            <option value="all">전체 · {sheet.items.length}</option>
            {Object.entries(stages).map(([key, label]) => (
              <option
                key={key}
                value={key}
                disabled={!sheet.items.some((x) => x.stage === key)}
              >
                {label} · {sheet.items.filter((x) => x.stage === key).length}
              </option>
            ))}
          </select>
          <div className="rv-scroll">
            {visible.length === 0 && <p>해당 사례가 없습니다.</p>}
            {visible.map((i) => {
              const x = sheet.items[i];
              return (
                <button
                  key={x.case.id}
                  id={"review-row-" + i}
                  aria-pressed={index === i}
                  onClick={() => select(i)}
                >
                  <span>
                    {x.case.id}
                    <small data-stage={x.stage}>{stages[x.stage]}</small>
                  </span>
                  {x.case.title}
                </button>
              );
            })}
          </div>
          <small>J / K · 다음 / 이전 사례</small>
        </section>
        <section className="rv-paper">
          <div className="rv-kicker">
            RETURNS　/　{c.id}　 ·　{after.key}
          </div>
          <h2>
            {c.id === "T01"
              ? `시행 전 구매에도 ${after.limit}일을 적용할까요?`
              : c.question}
          </h2>
          {c.id === "T01" && <p>“{c.question}”</p>}
          <div className="rv-text">
            <b>기존 조항 · v7</b>
            <p>{before.quote.replace(/^\[\w+\]\s*/, "")}</p>
            <b>검토 조항 · v8</b>
            <p>
              <mark>{after.quote.replace(/^\[\w+\]\s*/, "")}</mark>
            </p>
          </div>
          <div className="rv-timeline">
            {timeline.map(([label, t]) => (
              <div key={label} data-event={label}>
                <b>{date(t)}</b>
                <i />
                {label}
              </div>
            ))}
          </div>
          <details>
            <summary>
              시각과 원문 근거 <ChevronDown />
            </summary>
            {timeline.map(([label, t]) => (
              <p key={label}>
                {label} · {stamp(t)} KST
              </p>
            ))}
            <p>
              v7 원문 {before.line}행 · v8 원문 {after.line}행
            </p>
            <p>
              시행 전 구매 처리 ·{" "}
              {sheet.after.policy.transition === "unspecified"
                ? "원문에 규정 없음"
                : sheet.after.policy.transition}
            </p>
            <p>검토 대상 · {sheet.target.slice(0, 12)}</p>
          </details>
        </section>
        <VoteForm
          key={sheet.id + sheet.seat + c.id}
          sheet={sheet}
          index={index}
          wait={wait}
          release={release}
          save={(s) => {
            setSheet(s);
            setFilter("all");
          }}
        />
      </div>
      <div className="rv-stats" role="region" aria-label="조정 전 판정 일치도">
        <b>최초 판정 일치도</b>
        <span>두 버전 모두 일치 {stats.agreed}건</span>
        <span>
          두 명 제출 {stats.paired}건 · 미완료 {stats.by_version.old.missing}건
        </span>
        <span>
          일치율{" "}
          {stats.agreement === null
            ? "—"
            : (stats.agreement * 100).toFixed(1) + "%"}
        </span>
        <span>Cohen κ {stats.kappa?.toFixed(3) ?? "—"}</span>
        <VersionAgreement
          sheet={sheet}
          open={(id) => {
            const target = sheet.items.findIndex((x) => x.case.id === id);
            if (target < 0) return;
            setFilter("all");
            choose(target);
            requestAnimationFrame(() => {
              const row = document.getElementById("review-row-" + target);
              row?.focus({ preventScroll: true });
              row?.scrollIntoView({ block: "nearest" });
              document
                .querySelector(".rv-paper")
                ?.scrollIntoView({ block: "nearest" });
            });
          }}
        />
        <p className="rv-explanation">
          최초 A·B 판정만 비교합니다. 조정이 끝난 사례도 원래 불일치 목록에
          남습니다.
        </p>
        <span>최종 수동 검토 {stats.ambiguous}건</span>
        {sheet.ready ? (
          <ProjectLink
            href={`/v1/reviews/${sheet.id}/snapshot`}
            download="review-draft.json"
          >
            예비 정답표 저장
          </ProjectLink>
        ) : (
          <small>모든 사례의 검토가 끝나면 다운로드할 수 있습니다.</small>
        )}
      </div>
    </div>
  );
}
