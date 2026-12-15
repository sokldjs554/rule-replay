import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  Clock3,
  FileCode2,
  Minus,
  Plus,
  X,
  BookOpenText,
} from "lucide-react";
import {
  analyze,
  fields,
  kinds,
  type Clause,
  type Comparison,
  type Delta,
  type Policy,
  type Row,
  groups,
  sources,
} from "./api";

export function Dialog({
  close,
  title,
  children,
}: {
  close: () => void;
  title: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
      aria-label={title}
    >
      <div className="inner">
        <header>
          <h2>{title}</h2>
          <button className="icon" aria-label="닫기" onClick={close}>
            <X />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
export function Editor({
  comparison,
  close,
  submit,
}: {
  comparison: Comparison;
  close: () => void;
  submit: (c: Comparison) => void;
}) {
  const [draft, setDraft] = useState(comparison.after.policy);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  return (
    <Dialog title="정책 변경 미리보기" close={close}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try {
            const diff = await analyze(comparison.before.policy, {
              ...draft,
              version: "preview",
            });
            if (active.current) submit(diff);
          } catch {
            setError("정책 형식 또는 서버 연결을 확인하세요.");
          } finally {
            setBusy(false);
          }
        }}
      >
        <p>
          변경할 문구를 입력하세요. 미리보기에는 원본 정답표가 적용되지
          않습니다.
        </p>
        <label>
          후보 정책 원문
          <textarea
            required
            maxLength={16000}
            value={draft.text}
            onChange={(e) => setDraft({ ...draft, text: e.target.value })}
          />
        </label>
        <div className="formgrid">
          <label>
            시행일
            <input
              type="date"
              required
              value={draft.effective_from}
              onChange={(e) =>
                setDraft({ ...draft, effective_from: e.target.value })
              }
            />
          </label>
          <label>
            시행 전 구매
            <select
              value={draft.transition}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  transition: e.target.value as Policy["transition"],
                })
              }
            >
              <option value="unspecified">근거 없음</option>
              <option value="existing_orders">기존 구매에도 적용</option>
              <option value="new_orders_only">신규 구매만 적용</option>
            </select>
          </label>
        </div>
        <details>
          <summary>지원하는 문장 형식</summary>
          <p>
            각 줄의 [조항 ID]를 유지하세요. 일반 상품 또는 신선식품 품질 문제에
            대해 구매·수령, 일·시간, 이내·미만을 비교합니다. 인식하지 못한
            문장은 검토 대상으로 남습니다.
          </p>
        </details>
        <small>합성 데이터만 입력하세요. 미리보기는 저장되지 않습니다.</small>
        {error && <p role="alert">{error}</p>}
        <footer>
          <button type="button" onClick={close}>
            취소
          </button>
          <button disabled={busy} className="primary">
            {busy ? "분석 중…" : "변경 분석"}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}
function Line({
  clause,
  other,
  added,
}: {
  clause: Clause;
  other: Clause | null;
  added: boolean;
}) {
  const text = clause.quote.replace(/^\[[^\]]+\]\s*/, "");
  const parts = text.split(/([0-9]+\s*(?:일|시간))/g);
  return (
    <div className={"diffline " + (added ? "plus" : "minus")}>
      <code>{clause.line}</code>
      {added ? <Plus /> : <Minus />}
      <span>
        {parts.map((v, i) =>
          i % 2 && other?.limit !== clause.limit ? <mark key={i}>{v}</mark> : v,
        )}
      </span>
    </div>
  );
}
function WindowSummary({ delta }: { delta: Delta }) {
  const change = delta.window_change;
  const clause = delta.after;
  if (!clause || !change || !delta.fields.length) return null;
  if (change.kind === "same")
    return (
      <div className="window-summary">
        표현은 달라도 허용되는 날짜는 같습니다.
      </div>
    );
  if (change.kind === "review")
    return (
      <div className="window-summary">
        기간을 직접 비교할 수 없어 검토가 필요합니다.
      </div>
    );
  const anchor = clause.anchor === "purchase" ? "구매" : "수령";
  const days = clause.unit === "calendar_day";
  const range =
    change.first === change.last
      ? change.first
      : change.first + "~" + change.last;
  return (
    <div className="window-summary">
      <strong>
        {change.kind === "expand" ? "허용 구간 확대" : "허용 구간 축소"}
      </strong>
      <span>
        {anchor} 후 {range}
        {days ? "일" : "시간 (정수 시점 기준)"}
      </span>
    </div>
  );
}

function DiffBlock({ delta }: { delta: Delta }) {
  if (delta.kind === "unresolved")
    return (
      <div className="same">{delta.key} · 대응 조항을 확인할 수 없습니다.</div>
    );
  const changed = delta.kind !== "unchanged";
  return (
    <div className="diffblock">
      {delta.before && changed && (
        <Line clause={delta.before} other={delta.after} added={false} />
      )}
      {delta.after && changed && (
        <Line clause={delta.after} other={delta.before} added />
      )}
      <WindowSummary delta={delta} />
      {!changed && (
        <div className="same">
          <Check />
          {delta.before?.quote}
        </div>
      )}
    </div>
  );
}
export function Diff({ comparison: c }: { comparison: Comparison }) {
  const [open, setOpen] = useState(false);
  const primary = c.changes.filter((d) => d.kind !== "unchanged");
  const stable = c.changes.filter((d) => d.kind === "unchanged");
  return (
    <section className="diffbox" aria-label="조항 변경">
      <div className="diffhead">
        <FileCode2 />
        <strong>returns.md</strong>
        <span className="barsep" />{" "}
        <span>
          {c.after.problems.length || c.before.problems.length
            ? "원문 확인 필요"
            : primary.length + "개 조항 변경"}
        </span>
        {stable.length > 0 && (
          <button
            className="plain"
            onClick={() => setOpen(!open)}
            aria-expanded={open}
          >
            유지 조항 {stable.length}개{" "}
            <ChevronDown className={open ? "flip" : ""} />
          </button>
        )}
      </div>
      {primary.map((d) => (
        <DiffBlock key={d.key} delta={d} />
      ))}
      {!primary.length && (
        <div className="same">인식된 조항의 내용 변경 없음</div>
      )}
      {open && stable.map((d) => <DiffBlock key={d.key} delta={d} />)}
      <div className="diffnote">
        <Clock3 />
        <span>시행일 {c.after.policy.effective_from.replaceAll("-", ".")}</span>
        {c.review_reasons.length > 0 ? (
          <span className="warning">
            <AlertTriangle />
            {c.review_reasons[0]}
          </span>
        ) : (
          <span>자동 해석 보류 없음</span>
        )}
      </div>
    </section>
  );
}
export function Documents({ comparison: c }: { comparison: Comparison }) {
  return (
    <>
      <div className="docs">
        {[c.before, c.after].map((d, i) => (
          <section key={i}>
            <h2>
              {i ? "후보" : "기준"} 정책 · {d.policy.version}
            </h2>
            <p>
              {d.policy.effective_from} 시행 ·{" "}
              {
                {
                  unspecified: "소급 조건 미정",
                  existing_orders: "기존 구매 포함",
                  new_orders_only: "신규 구매만",
                }[d.policy.transition]
              }
            </p>
            <pre>{d.policy.text}</pre>
            <small>SHA-256</small>
            <code>{d.digest}</code>
          </section>
        ))}
      </div>
      <section className="data-card">
        <h2>조항별 분석</h2>
        {c.changes.map((d) => (
          <div key={d.key}>
            <h3>
              {d.key} · {kinds[d.kind]}{" "}
              {d.fields.map((f) => fields[f]).join(", ")}
            </h3>
            <DiffBlock delta={d} />
          </div>
        ))}
        <p>
          시행 조건 변경 ·{" "}
          {c.metadata_changes.map((f) => fields[f]).join(", ") || "없음"}
        </p>
        {c.review_reasons.map((v) => (
          <p className="warning" key={v}>
            {v}
          </p>
        ))}
      </section>
    </>
  );
}
function selectionReason(comparison: Comparison, id: string) {
  const { selection, selection_note } = comparison;
  if (selection.direct.includes(id))
    return "직접 영향 · 신청일이 허용 여부가 달라지는 구간에 있습니다.";
  if (selection.boundary.includes(id))
    return "인접 경계 · 변경 구간의 바로 전날 또는 다음 날에도 기존 판단이 유지되는지 확인합니다.";
  if (selection.guard.includes(id))
    return "보호 · 기존 규칙이 계속 적용되는지 확인합니다.";
  if (selection.review.includes(id))
    return (
      "검토 필요 · " + (selection_note ?? "적용할 정책 판본을 확인하세요.")
    );
  return "빠른 검증 대상에서 제외된 사례입니다.";
}

export function CaseDialog({
  replay,
  row,
  close,
  comparison,
}: {
  replay?: () => void;
  row: Row;
  close: () => void;
  comparison: Comparison;
}) {
  const { sample: s, impact: i, expected: x } = row;
  function date(value: string) {
    return new Date(value).toLocaleString("sv-SE", { timeZone: "Asia/Seoul" });
  }
  return (
    <Dialog title={s.title} close={close}>
      <div className="casehead">
        <code>{s.id}</code>
        <span className={"badge " + i.group}>{groups[i.group]}</span>
      </div>
      <blockquote>{s.question}</blockquote>
      <h3>사건 순서 · KST</h3>
      <div className="timeline">
        {[
          ["구매", s.purchase],
          ["수령", s.receipt],
          ["문의", s.requested],
        ].map(([label, d]) => (
          <div key={label}>
            <span>{label}</span>
            <code>{date(d)}</code>
          </div>
        ))}
      </div>
      <h3>선정 근거</h3>
      <p>{selectionReason(comparison, s.id)}</p>
      <p>{i.reasons.join(" / ")}</p>
      <p className="source-list">
        검색 경로 ·{" "}
        {row.sources.map((key) => sources[key]).join(" · ") || "선정 근거 없음"}
      </p>
      {comparison.after.clauses
        ?.filter((c) => s.references.includes(c.key))
        .map((c) => (
          <div key={c.key} className="clause">
            <BookOpenText />
            {c.quote}
          </div>
        ))}
      {x ? (
        <>
          <h3>
            정답표 초안 · {x.old} → {x.new}
          </h3>
          <p>{x.basis}</p>
          <h3>향후 실행에서 확인할 증거</h3>
          {x.required.map((v) => (
            <p key={v}>· {v}</p>
          ))}
        </>
      ) : (
        <p>현재 조합에 연결된 정답표가 없습니다.</p>
      )}
      <small>합성 사례 · 실제 주문 서비스에는 연결하지 않습니다.</small>
      {x && replay && (
        <button className="primary open-run" onClick={replay}>
          실행 분석 열기
        </button>
      )}
    </Dialog>
  );
}
