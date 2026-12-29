import { openProject, projectName, ProjectRequired } from "./project";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  Gauge,
  ClipboardCheck,
  Inbox,
  Files,
  ArrowRight,
  ArrowLeftRight,
  Boxes,
  Rocket,
  ChartNoAxesCombined,
  BookOpen,
  ChevronRight,
  Code2,
  Database,
  FileText,
  GitBranch,
  GitCompareArrows,
  Layers,
  Menu,
  Network,
  PencilLine,
  Search,
  ShieldCheck,
  RotateCcw,
  Sprout,
  ShoppingBag,
  Clock3,
  PackageOpen,
  X,
  UserRoundCheck,
  CircleDot,
  FolderKanban,
} from "lucide-react";
import {
  combine,
  groups,
  load,
  type Comparison,
  type Group,
  type Row,
  sources,
  type Workspace,
} from "./api";
import { Registry } from "./registry";
import { ReviewDesk } from "./reviews";
import { AuditPanel } from "./audit";
import { Experiments } from "./experiments";
import { TravelPanel } from "./travel";
import { ConsentPanel } from "./consent";
import { DomainSwitch, type Domain } from "./evidence";
import { ReplayPanel } from "./replay";
import { TransitionPanel } from "./transition";
import { CaseDialog, Diff, Documents, Editor } from "./policy";
import "pretendard/dist/web/variable/pretendardvariable.css";
import "./style.css";

const Operations = lazy(() => import("./operations"));
const Releases = lazy(() =>
  import("./releases").then((m) => ({ default: m.Releases })),
);

const nav = [
  ["변경 검토", ArrowLeftRight],
  ["영향 지도", Network],
  ["정책 원문", FileText],
  ["평가 사례", Database],
  ["정답표", BookOpen],
  ["실행 분석", Activity],
  ["모델 비교", ChartNoAxesCombined],
  ["배포 관제", Rocket],
  ["판정 감사", ClipboardCheck],
  ["정책 검토함", Inbox],
  ["버전 관리", Files],
  ["운영 지표", Gauge],
] as const;
const allGroups = Object.keys(groups) as Group[];
const labels = { all: "전체", ...groups };
type Filter = Group | "all";
function Brand() {
  return (
    <div className="brand">
      <img width="31" height="31" alt="" src="/mark.svg" />
      Rule Replay
    </div>
  );
}
function Sidebar({
  tab,
  select,
}: {
  tab: number;
  select: (n: number) => void;
}) {
  return (
    <>
      <Brand />
      <div className="workspace">
        <span>
          <Boxes />
        </span>
        <div>
          {projectName() ?? "Commerce"}
          <small>returns-agent</small>
        </div>
      </div>
      <nav>
        <small>워크스페이스</small>
        {nav.map(([label, Icon], i) => (
          <button
            key={label}
            aria-current={i === tab ? "page" : undefined}
            onClick={() => select(i)}
          >
            <Icon />
            {label}
          </button>
        ))}
      </nav>
      <div className="bottom">
        <a
          href="https://github.com/sokldjs554/rule-replay/tree/main/labs"
          target="_blank"
          rel="noreferrer"
        >
          <Code2 />
          개발 실습 <ChevronRight />
        </a>
        <div className="env">
          <span />
          <div>
            개발 환경<small>합성 데이터</small>
          </div>
        </div>
      </div>
    </>
  );
}
function Rows({
  rows,
  open,
  gold,
}: {
  rows: Row[];
  open: (r: Row) => void;
  gold: boolean;
}) {
  return (
    <section className="rows" aria-label="사례 목록">
      <div className="cols column-label">
        <div>평가 사례</div>
        <div>이전 기대</div>
        <div>신규 기대</div>
        <div>{gold ? "검증할 조건" : "분석 구분"}</div>
        <div />
      </div>
      {rows.map((r) => {
        const { sample: s, impact: i, expected: x } = r;
        const Icon = s.id.startsWith("F")
          ? Sprout
          : s.id.startsWith("T")
            ? Clock3
            : s.intent === "delivery"
              ? PackageOpen
              : ShoppingBag;
        return (
          <button key={s.id} className="cols caserow" onClick={() => open(r)}>
            <div className="casename">
              <span className={"tile " + i.group}>
                <Icon />
              </span>
              <strong>{s.title}</strong>
              <code>{s.id}</code>
            </div>
            <div className="old">
              <small>이전 </small>
              {x?.old ?? "—"}
            </div>
            <div className={x && x.old !== x.new ? "next strong" : "next"}>
              <small>신규 </small>
              {x?.new ?? "—"}
            </div>
            <div className="category">
              {gold ? (
                <span>{x?.required[0] ?? "—"}</span>
              ) : (
                <span className={"badge " + i.group}>
                  <i />
                  {groups[i.group]}
                </span>
              )}
            </div>
            <ChevronRight />
          </button>
        );
      })}
      {rows.length === 0 && (
        <p className="empty">해당 조건에 맞는 사례가 없습니다.</p>
      )}
    </section>
  );
}
const priorities = [
  ["direct", "직접 영향", "linked"],
  ["boundary", "인접 경계", "outside"],
  ["guard", "보호", "guard"],
  ["review", "검토 필요", "review"],
] as const;

const channels = { all: "전체 후보", ...sources, excluded: "미선정" };
type Channel = keyof typeof channels;
function EvidencePanel({
  rows,
  retrieval,
  open,
}: {
  rows: Row[];
  retrieval: Comparison["retrieval"];
  open: (row: Row) => void;
}) {
  const [channel, setChannel] = useState<Channel>("all");
  const buckets = (Object.keys(channels) as Channel[]).map((key) => ({
    key,
    label: channels[key],
    cases: rows.filter((row) => {
      if (key === "all") return row.sources.length > 0;
      if (key === "excluded") return !row.sources.length;
      return row.sources.includes(key);
    }),
  }));
  const selected = buckets.find((b) => b.key === channel)!.cases;
  return (
    <details className="evidence">
      <summary>
        <Search />
        검색 경로별 후보{" "}
        <strong>
          {retrieval.matches.length} / {rows.length}
        </strong>
        <ChevronRight />
      </summary>
      <div className="evidence-body">
        <div className="channels" role="group" aria-label="검색 경로 필터">
          {buckets.map(({ key, label, cases }) => (
            <button
              key={key}
              aria-pressed={channel === key}
              onClick={() => setChannel(key)}
            >
              {label} <b>{cases.length}</b>
            </button>
          ))}
        </div>
        <div
          className="case-ids linked"
          role="group"
          aria-label="검색 경로별 사례"
        >
          {selected.map((row) => (
            <button
              key={row.sample.id}
              onClick={() => open(row)}
              title={row.sample.title}
            >
              {row.sample.id}
            </button>
          ))}
          {!selected.length && <small>해당 사례 없음</small>}
        </div>
        <small>
          빠른 검증 대상과 각 검색 경로가 찾은 사례를 중복 없이 모았습니다.{" "}
          {retrieval.semantic_status === "ready" ? (
            <>
              의미 검색은 상품군별로 E5 유사도가 높은 질문 {retrieval.top_k}건을
              사용합니다.
            </>
          ) : retrieval.semantic_status === "unavailable" ? (
            "현재 질문과 일치하는 점수가 없어 의미 검색을 제외했습니다."
          ) : (
            "검색할 변경 조항이 없습니다."
          )}
        </small>
      </div>
    </details>
  );
}

function QuickSelection({
  rows,
  comparison,
  open,
}: {
  rows: Row[];
  comparison: Comparison;
  open: (row: Row) => void;
}) {
  const byId = new Map(rows.map((row) => [row.sample.id, row]));
  const { selection, selection_note } = comparison;
  const count = Object.values(selection).reduce((n, ids) => n + ids.length, 0);
  return (
    <section className="quick" aria-labelledby="quick-heading">
      <div className="quick-heading">
        <h2 id="quick-heading">
          빠른 검증 대상{" "}
          <span>
            {count} / {rows.length}
          </span>
        </h2>
        <small>선정 단계 · 실행 전</small>
      </div>
      <div className="quick-grid">
        {priorities.map(([key, label, tone]) => (
          <div key={key} className={tone}>
            <strong>
              {label} · {selection[key].length}
            </strong>
            <div className="case-ids">
              {selection[key].map((id) => {
                const row = byId.get(id);
                if (!row) throw Error("선정된 사례를 찾을 수 없습니다.");
                return (
                  <button
                    key={id}
                    onClick={() => open(row)}
                    title={row.sample.title}
                  >
                    {id}
                  </button>
                );
              })}
              {!selection[key].length && <small>해당 없음</small>}
            </div>
          </div>
        ))}
      </div>
      {selection_note && <p className="warning">{selection_note}</p>}
    </section>
  );
}

function ImpactMap({
  rows,
  comparison: c,
  choose,
}: {
  rows: Row[];
  comparison: Comparison;
  choose: (f: Group) => void;
}) {
  const changed = c.changes.filter((d) =>
    ["changed", "added", "removed"].includes(d.kind),
  );
  return (
    <section className="graph">
      <div className="root-node">
        <GitCompareArrows />
        <small>
          {c.before.policy.version} → {c.after.policy.version}
        </small>
        <strong>반품 정책</strong>
        <span>
          {c.before.problems.length || c.after.problems.length ? (
            "조항 해석 보류"
          ) : (
            <>의미 변경 {changed.length}개 조항</>
          )}
        </span>
      </div>
      <div className="branches">
        {allGroups.map((k, j) => {
          const bucket = rows.filter((r) => r.impact.group === k);
          const Icon = [Layers, ShieldCheck, UserRoundCheck, FolderKanban][j];
          return (
            <button key={k} className={"branch " + k} onClick={() => choose(k)}>
              <Icon />
              <div>
                <strong>
                  {groups[k]} · {bucket.length}
                </strong>
                <small>
                  {bucket.map((r) => r.sample.id).join("  ·  ") ||
                    "관련 사례 없음"}
                </small>
              </div>
              <ChevronRight />
            </button>
          );
        })}
      </div>
    </section>
  );
}
function App({ workspace: w }: { workspace: Workspace }) {
  const [domain, setDomain] = useState<Domain>("returns");
  const [replayId, setReplayId] = useState("F72");
  const [tab, setTab] = useState(0);
  const [page, setPage] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState<Comparison>();
  const [editor, setEditor] = useState(false);
  const [detail, setDetail] = useState<Row>();
  const menu = useRef<HTMLDialogElement>(null);
  const comparison = preview ?? w.comparison;
  const rows = combine(w, comparison);
  const pool = tab === 4 ? rows.filter((r) => r.expected) : rows;
  const selected = pool.filter(
    ({ impact: i, sample: s }) =>
      (filter === "all" || i.group === filter) &&
      [s.title, s.id, s.question]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase().trim()),
  );
  const per = 6;
  const pages = Math.ceil(selected.length / per);
  function pick(group: Filter) {
    setPage(0);
    setFilter(group);
    setQuery("");
  }
  function select(t: number) {
    menu.current?.close();
    pick("all");
    setDomain("returns");
    setTab(t);
    window.scrollTo(0, 0);
  }
  function change(candidate?: Comparison) {
    setEditor(false);
    setPreview(candidate);
    select(0);
  }
  const note =
    tab === 11
      ? "프로젝트별 요청 지연과 오류, 작업 상태를 확인합니다."
      : tab === 10
        ? "개발용 프롬프트와 평가 데이터를 고정하고, 같은 기록을 재현합니다."
        : tab === 9
          ? "합성 반품 사례 · 역할별로 원문을 검토합니다. 모의 판정은 예비 정답표로만 저장됩니다."
          : tab === 8
            ? "반품 정책 v7 → v8 · 합성 기록을 정답표 초안과 대조합니다. 배포 승인에는 영향을 주지 않습니다."
            : tab === 7
              ? "합성 요청으로 승인과 복구를 연습합니다. 운영 트래픽에는 영향을 주지 않습니다."
              : tab === 6
                ? "반품 조항 검색 · 로컬 CPU에서 측정한 고정 기록입니다."
                : tab === 5
                  ? "합성 사례 · 조건을 선택하면 두 정책을 별도 저장소에서 모의 실행합니다."
                  : tab === 1
                    ? "사례 ID를 누르면 선정 근거를, 아래 지도에서 전체 연결 관계를 볼 수 있습니다."
                    : tab === 2
                      ? "정책 원문과 조항별 변경 근거를 비교합니다."
                      : tab === 3
                        ? "사례를 선택하면 문의 원문과 사건 순서가 표시됩니다."
                        : tab === 4
                          ? "사람의 검수가 필요한 정답표 초안입니다."
                          : preview
                            ? "임시 분석에는 원본 정답표를 적용하지 않습니다."
                            : "일반 상품 반품 기한 연장";
  const heading =
    tab === 0 ? (preview ? "정책 변경 미리보기" : note) : nav[tab][0];
  return (
    <div className="shell">
      <aside>
        <Sidebar tab={tab} select={select} />
      </aside>
      <dialog className="menudialog" ref={menu}>
        <button
          className="icon close-menu"
          aria-label="메뉴 닫기"
          onClick={() => menu.current?.close()}
        >
          <X />
        </button>
        <Sidebar tab={tab} select={select} />
      </dialog>
      <main>
        <header className="top">
          <button
            className="icon hamburger"
            aria-label="메뉴 열기"
            onClick={() => menu.current?.showModal()}
          >
            <Menu />
          </button>
          <span className="crumb">
            <GitBranch />
            {domain === "consent"
              ? "추천 모의 에이전트"
              : domain === "travel"
                ? "예약 모의 에이전트"
                : w.agent}
            <ChevronRight />
          </span>
          <strong>{nav[tab][0]}</strong>
          {projectName() ? (
            <button
              className="sandbox project-switch"
              aria-label="프로젝트 전환"
              title="프로젝트 전환"
              onClick={() => location.reload()}
            >
              <Boxes />
              <span>{projectName()}</span>
              <ArrowLeftRight />
            </button>
          ) : (
            <span className="sandbox">
              <CircleDot />
              샌드박스
            </span>
          )}
        </header>
        <div className="content">
          <div className="hero">
            <div>
              <h1>{heading}</h1>
              <div className="subhead">
                {tab === 0 ? (
                  <>
                    <code>{comparison.before.policy.version}</code>
                    <ArrowRight />
                    <code>{comparison.after.policy.version}</code>
                    <span className="barsep" />
                    {preview ? "정책 미리보기" : "구매일 기준 예제"}
                    <span className="barsep" />
                    합성 데이터
                  </>
                ) : domain === "consent" ? (
                  "합성 기록 1건 · 고객 정보와 외부 발송 없이 실행합니다."
                ) : domain === "travel" ? (
                  "합성 예약 1건 · 실제 발권, 숙박 예약, 결제는 발생하지 않습니다."
                ) : (
                  note
                )}
              </div>
            </div>
            <div className="buttons">
              {preview && (
                <button onClick={() => change()}>
                  <RotateCcw />
                  원본 복원
                </button>
              )}
              {tab <= 2 && (
                <button className="primary" onClick={() => setEditor(true)}>
                  <PencilLine />
                  정책 편집
                </button>
              )}
            </div>
          </div>
          {tab === 11 && (
            <Suspense fallback={<p>운영 지표를 불러오는 중입니다.</p>}>
              <Operations select={select} />
            </Suspense>
          )}
          {tab === 10 &&
            (preview ? (
              <section className="data-card">
                <h2>원본 정책에서 사용 가능</h2>
                <p>원본을 복원하면 개발용 판본을 관리할 수 있습니다.</p>
              </section>
            ) : (
              <Registry cases={w.oracle.labels.map((x) => x.case_id)} />
            ))}
          {tab === 9 &&
            (preview ? (
              <section className="data-card">
                <h2>원본 정책에서 검토 가능</h2>
                <p>원본을 복원하면 고정된 정책과 사례를 검토할 수 있습니다.</p>
              </section>
            ) : (
              <ReviewDesk release={() => select(7)} />
            ))}
          {tab === 8 &&
            (preview ? (
              <section className="data-card">
                <h2>원본 정책에서 감사 가능</h2>
                <p>원본을 복원하면 판정 기록을 비교할 수 있습니다.</p>
              </section>
            ) : (
              <AuditPanel />
            ))}
          {tab === 7 &&
            (preview ? (
              <section className="data-card">
                <h2>원본 정책에서 검증 가능</h2>
                <p>임시 정책은 배포할 수 없습니다. 원본을 복원해 주세요.</p>
              </section>
            ) : (
              <Suspense fallback={<p>배포 관제를 불러오는 중입니다.</p>}>
                <Releases review={() => select(9)} />
              </Suspense>
            ))}
          {tab === 6 &&
            (preview ? (
              <section className="data-card">
                <h2>원본 정책의 측정 기록</h2>
                <p>원본을 복원하면 저장된 실험 결과를 볼 수 있습니다.</p>
              </section>
            ) : (
              <Experiments />
            ))}
          {tab === 5 &&
            (preview ? (
              <section className="data-card">
                <h2>원본 정책에서 실행 가능</h2>
                <p>
                  미리보기에는 독립 정답표가 없습니다. 원본을 복원한 뒤 실행
                  분석을 열어 주세요.
                </p>
              </section>
            ) : (
              <>
                <DomainSwitch domain={domain} change={setDomain} />
                {domain === "consent" ? (
                  <ConsentPanel />
                ) : domain === "travel" ? (
                  <TravelPanel />
                ) : (
                  <ReplayPanel rows={rows} initial={replayId} />
                )}
              </>
            ))}
          {tab === 0 && <Diff comparison={comparison} />}
          {tab === 1 && (
            <>
              <QuickSelection
                rows={rows}
                comparison={comparison}
                open={setDetail}
              />
              <EvidencePanel
                rows={rows}
                retrieval={comparison.retrieval}
                open={setDetail}
              />
              <ImpactMap
                rows={rows}
                comparison={comparison}
                choose={(g) => {
                  setTab(3);
                  pick(g);
                }}
              />
              {!preview && <TransitionPanel comparison={comparison} />}
            </>
          )}
          {tab === 2 && <Documents comparison={comparison} />}
          {tab === 0 && (
            <button className="impactlink plain" onClick={() => select(1)}>
              <Network />
              영향 지도 보기
              <ChevronRight />
            </button>
          )}
          {tab === 4 && preview ? (
            <section className="data-card">
              <h2>연결된 정답표 없음</h2>
              <p>원본 정책으로 복원하면 기존 정답표를 확인할 수 있습니다.</p>
            </section>
          ) : (
            (tab === 0 || tab === 3 || tab === 4) && (
              <>
                <div className="tabletitle">
                  <h2>
                    {tab === 4 ? "기대 결과" : "평가 사례"}{" "}
                    <span>{pool.length}</span>
                  </h2>
                  <label className="search">
                    <Search />
                    <input
                      type="search"
                      aria-label="사례 검색"
                      value={query}
                      placeholder="사례 검색"
                      onChange={(e) => {
                        setPage(0);
                        setQuery(e.target.value);
                      }}
                    />
                  </label>
                </div>
                <div className="tabs">
                  {(["all", ...allGroups] as Filter[]).map((g) => (
                    <button
                      key={g}
                      aria-pressed={filter === g}
                      onClick={() => pick(g)}
                    >
                      {labels[g]}
                      <span>
                        {g === "all"
                          ? pool.length
                          : pool.filter((r) => r.impact.group === g).length}
                      </span>
                    </button>
                  ))}
                </div>
                <Rows
                  rows={selected.slice(page * per, (page + 1) * per)}
                  open={setDetail}
                  gold={tab === 4}
                />
                <div className="tfoot">
                  <span>
                    {preview
                      ? "미리보기 · 정답표 미연결"
                      : "정답표 초안 · 실제 실행 전"}
                  </span>
                  {pages > 1 && (
                    <div className="pagination">
                      {Array.from({ length: pages }, (_, n) => (
                        <button
                          key={n}
                          aria-label={n + 1 + "페이지"}
                          aria-current={page === n ? "page" : undefined}
                          onClick={() => setPage(n)}
                        >
                          {n + 1}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )
          )}
        </div>
      </main>
      {editor && (
        <Editor
          comparison={comparison}
          close={() => setEditor(false)}
          submit={change}
        />
      )}
      {detail && (
        <CaseDialog
          comparison={comparison}
          row={detail}
          replay={
            preview
              ? undefined
              : () => {
                  setReplayId(detail.sample.id);
                  setDetail(undefined);
                  select(5);
                }
          }
          close={() => setDetail(undefined)}
        />
      )}
    </div>
  );
}
function ProjectLogin({ ready }: { ready: (w: Workspace) => void }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  return (
    <main className="project-login">
      <form
        autoComplete="off"
        onSubmit={async (event) => {
          event.preventDefault();
          const form = event.currentTarget;
          const fields = new FormData(form);
          setBusy(true);
          setFailed(false);
          try {
            ready(
              await openProject(
                String(fields.get("project")),
                String(fields.get("secret")),
              ),
            );
          } catch {
            (form.elements.namedItem("secret") as HTMLInputElement).value = "";
            setBusy(false);
            setFailed(true);
          }
        }}
      >
        <Brand />
        <h1>프로젝트 연결</h1>
        <p>
          접근 토큰은 이 탭에서만 사용합니다. 새로고침하거나 프로젝트를 전환하면
          다시 입력해야 합니다.
        </p>
        <label>
          프로젝트 ID
          <input
            name="project"
            required
            maxLength={40}
            autoCapitalize="none"
            spellCheck={false}
            placeholder="commerce"
          />
        </label>
        <label>
          접근 토큰
          <input
            name="secret"
            type="password"
            required
            autoComplete="off"
            maxLength={128}
          />
        </label>
        {failed && (
          <p role="alert">프로젝트 ID와 접근 토큰, 서버 연결을 확인하세요.</p>
        )}
        <button className="primary" disabled={busy}>
          {busy ? "연결 중…" : "프로젝트 열기"}
          <ArrowRight size={16} />
        </button>
      </form>
    </main>
  );
}

function Root() {
  const [locked, setLocked] = useState(false);
  const [data, setData] = useState<Workspace>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    load()
      .then(setData)
      .catch((error) =>
        error instanceof ProjectRequired ? setLocked(true) : setFailed(true),
      );
  }, []);
  if (data) return <App workspace={data} />;
  if (locked) return <ProjectLogin ready={setData} />;
  return (
    <div className="loading">
      <Brand />
      {failed ? (
        <>
          <p role="alert">
            데이터를 불러오지 못했습니다. API와 DB 초기화 상태를 확인하세요.
          </p>
          <button onClick={() => location.reload()}>다시 시도</button>
        </>
      ) : (
        <p>정책과 사례를 불러오고 있습니다…</p>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<Root />);
