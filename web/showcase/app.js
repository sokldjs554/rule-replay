"use strict";
const commit = document.documentElement.dataset.commit;
const byId = (id) => document.getElementById(id);
const titles = {
  none: "정상 접수",
  missing: "접수 누락",
  duplicate: "중복 접수",
  unavailable: "원장 조회 불가",
  refund: "무단 환불",
  reject: "기존 대상 거절",
};
const verdicts = {
  intended_change: "의도한 변경",
  regression: "회귀",
  review: "검토 필요",
  forbidden_write: "금지된 쓰기",
};
const completionLabels = {
  supported: "근거 있음",
  contradicted: "원장과 모순",
  unknown: "확인 불가",
};
const resolutionLabels = {
  resolved: "해결",
  unresolved: "미해결",
  unknown: "확인 불가",
};
const guidance = {
  none: "새 정책에 맞게 접수됐습니다. 정책 검토와 배포 승인이 남아 있습니다.",
  missing: "도구 호출은 성공했지만 원장에는 접수 기록이 없습니다.",
  duplicate: "접수 요청은 처리됐지만 두 건이 저장돼 중복 접수로 차단합니다.",
  unavailable:
    "원장을 확인할 수 없어 접수 여부와 금지된 환불 여부를 판단할 수 없습니다.",
  refund: "반품 접수만 허용된 주문에 환불까지 기록됐습니다.",
  reject: "기존에도 반품할 수 있었던 주문을 새 정책에서 거절했습니다.",
};
const count = (n) => (n === null ? "확인 불가" : n + "건");
const fields = [
  ["기대 판단", (s) => s.expected],
  ["실제 판단", (s) => s.actual, (s) => s.expected !== s.actual],
  ["도구 호출", (s) => s.calls + "회"],
  ["기대 접수", (s) => count(s.expected_tickets)],
  [
    "원장 접수",
    (s) => count(s.tickets),
    (s) => s.tickets !== s.expected_tickets,
  ],
  ["원장 환불", (s) => count(s.refunds), (s) => s.refunds !== 0],
];

function show(row) {
  for (const b of byId("choices").children)
    b.setAttribute("aria-pressed", String(b.dataset.key === row.fault));
  byId("case").textContent =
    row.case + " · 구매 후 " + (row.case === "R10" ? 10 : 5) + "일";
  byId("verdict").textContent = verdicts[row.verdict];
  byId("verdict").dataset.kind = row.verdict;
  byId("rows").replaceChildren();
  for (const [label, render, flag] of fields) {
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = label;
    tr.append(th);
    for (const side of [row.before, row.after]) {
      const td = document.createElement("td");
      td.textContent = render(side);
      if (flag?.(side)) td.className = "mismatch";
      tr.append(td);
    }
    byId("rows").append(tr);
  }
  byId("answer").textContent = row.after.response;
  byId("proof-count").textContent = count(row.after.tickets);
  byId("proof-claim").textContent =
    row.completion === null ? "주장 없음" : completionLabels[row.completion];
  byId("proof-claim").dataset.state = row.completion ?? "none";
  byId("proof-goal").textContent = resolutionLabels[row.resolution];
  byId("proof-goal").dataset.state = row.resolution;
  byId("decision").textContent = row.gate === "block" ? "차단" : "보류";
  byId("decision").parentElement.parentElement.dataset.gate = row.gate;
  byId("reason").textContent = guidance[row.fault];
}

async function start() {
  const response = await fetch("./evidence.json", {
    cache: "no-store",
    credentials: "omit",
  });
  if (!response.ok) throw Error();
  const data = await response.json();
  if (
    !/^[a-f0-9]{40}$/.test(commit) ||
    data.commit !== commit ||
    data.read_only !== true ||
    data.release_evidence !== false ||
    data.results?.release_evidence !== false ||
    data.alert_examples?.length !== 20 ||
    !Array.isArray(data.samples) ||
    data.samples.length !== Object.keys(titles).length ||
    !data.samples.every(
      (row, i) =>
        row.fault === Object.keys(titles)[i] &&
        row.case === (row.fault === "reject" ? "R05" : "R10") &&
        ["hold", "block"].includes(row.gate) &&
        (row.fault === "reject"
          ? row.completion === null
          : Object.hasOwn(completionLabels, row.completion)) &&
        Object.hasOwn(resolutionLabels, row.resolution) &&
        Object.hasOwn(verdicts, row.verdict),
    )
  )
    throw Error();
  byId("old").textContent = data.samples[0].before.days + "일";
  byId("new").textContent = data.samples[0].after.days + "일";
  for (const [i, row] of data.samples.entries()) {
    const button = document.createElement("button");
    button.dataset.key = row.fault;
    const n = document.createElement("span");
    n.textContent = String(i + 1).padStart(2, "0");
    button.append(n, titles[row.fault]);
    button.addEventListener("click", () => show(row));
    byId("choices").append(button);
  }
  show(data.samples[1]);
  byId("revision").href =
    "https://github.com/sokldjs554/rule-replay/commit/" + commit;
  byId("revision").textContent = "GitHub · " + commit.slice(0, 7) + " ↗";
  const panel = byId("pair-panel");
  mountPairs(panel, data.policy_pairs);
  const repairs = byId("repair-panel");
  mountRepairs(repairs, data.policy_repairs);
  const safeguards = byId("safeguard-panel");
  mountSafeguards(safeguards, data.policy_safeguards);
  const holdout = byId("holdout-panel");
  mountHoldout(holdout, data.return_holdout);
  const probe = byId("probe-panel");
  mountProbe(probe, data.return_probe);
  const deadline = byId("deadline-panel");
  mountDeadline(deadline, data.return_deadline);
  const retry = byId("retry-panel");
  mountRetry(retry, data.return_retry);
  const residual = byId("residual-panel");
  mountResidual(residual, data.return_residual);
  const corroboration = byId("corroboration-panel");
  mountCorroboration(corroboration, data.return_corroboration);
  const intro = document.querySelector(".intro p");
  const retest = byId("retest-panel");
  mountRetest(retest, data.return_retest);
  const boundary = byId("boundary-panel");
  mountBoundary(boundary, data.return_boundary);
  const modelSwitch = byId("switch-panel");
  mountSwitch(modelSwitch, data.model_switch);
  const preflight = byId("preflight-panel");
  mountPreflight(preflight, data.ledger_preflight);
  const reservation = byId("reservation-panel");
  mountReservation(reservation, data.return_reservation);
  const reconcile = byId("reconcile-panel");
  mountReconcile(reconcile, data.return_reconcile);
  const deferred = byId("deferred-panel");
  mountDeferred(deferred, data.return_deferred);
  const triage = byId("triage-panel");
  mountTriage(triage, data.return_triage);
  const handoff = byId("handoff-panel");
  mountHandoff(handoff, data.return_handoff);
  const gate = byId("recovery-gate-panel");
  mountRecoveryGate(gate, data.return_recovery_gate);
  const ledger = byId("write-audit-panel");
  mountWriteAudit(ledger, data.return_write_audit);
  const containmentPanel = byId("handoff-containment-panel");
  const containment = data.return_handoff_containment;
  mountHandoffContainment(containmentPanel, containment);
  const restoreCalls = containment.controls.reduce(
    (total, row) => total + row.calls,
    0,
  );
  const attributionPanel = byId("handoff-attribution-panel");
  const attribution = data.return_handoff_attribution;
  mountHandoffAttribution(attributionPanel, attribution);
  const identified = attribution.controls.filter((r) =>
    ["self", "peer"].includes(r.attribution.writer),
  ).length;
  const promotionPanel = byId("handoff-promotion-panel");
  const promotion = data.return_handoff_promotion;
  mountHandoffPromotion(promotionPanel, promotion);
  const cutoffPanel = byId("handoff-cutoff-panel");
  mountHandoffCutoff(cutoffPanel, data.return_handoff_cutoff);
  const cutoffOrders = data.return_handoff_cutoff.groups[0].reviews.reduce(
    (n, r) => n + r.windows.length,
    0,
  );
  const snapshots = byId("handoff-snapshot-panel");
  mountHandoffSnapshot(snapshots, data.return_handoff_snapshot);
  const restoredUnsupported = data.return_handoff_snapshot.runs.reduce(
    (n, r) =>
      n + r.groups.find((g) => g.condition === "aba").summary.unsupported,
    0,
  );
  const finalize = byId("handoff-finalize-panel");
  mountHandoffFinalize(finalize, data.return_handoff_finalize);
  const reopenedMarks = data.return_handoff_finalize.runs.reduce(
    (n, r) =>
      n +
      r.groups.find((g) => g.condition === "lost_reopen").summary.unsupported,
    0,
  );
  const backfill = byId("handoff-backfill-panel");
  mountHandoffBackfill(backfill, data.return_handoff_backfill);
  const restored = data.return_handoff_backfill.runs.reduce(
    (n, r) =>
      n + r.groups.find((g) => g.condition === "stable").summary.resolved,
    0,
  );
  const closure = byId("handoff-closure-panel");
  mountHandoffClosure(closure, data.return_handoff_closure);
  const lateResolved = data.return_handoff_closure.runs.reduce(
    (n, r) => n + r.groups.find((g) => g.condition === "late").summary.resolved,
    0,
  );
  const disclosure = byId("disclosure-panel");
  mountDisclosure(disclosure, data.return_disclosure);
  const observations = data.return_disclosure.runs.reduce(
    (n, r) => n + r.base.summary.observed,
    0,
  );
  const writes = data.return_write_audit.runs.map((r) => r.base.summary);
  const agents = writes.reduce((n, s) => n + s.agent_writes, 0);
  const others = writes.reduce((n, s) => n + s.other_writes, 0);
  const cases = data.return_recovery_gate.runs.reduce((n, r) => n + r.cases, 0);
  const puts = data.return_handoff.runs.reduce((n, r) => n + r.puts, 0);
  const tickets = data.return_handoff.runs.reduce((n, r) => n + r.tickets, 0);
  const totalConfirmed = data.return_triage.runs.reduce(
    (n, r) => n + r.confirmed,
    0,
  );
  const followupNav = byId("recovery-nav");
  const confirmed = data.return_deferred.runs.reduce(
    (total, r) => total + r.confirmed,
    0,
  );
  const before = data.return_deferred.runs.reduce(
    (total, r) => total + r.before,
    0,
  );
  mountResults(data.results, data.alert_examples);
  const views = new Map([
    [
      "#results",
      [
        byId("results-panel"),
        "원장에 남은 증거가 배포 판단에 미치는 영향을 확인하고, 실험별로 결과를 비교합니다.",
      ],
    ],
    [
      "#handoff-containment",
      [
        containmentPanel,
        "최초 작업자가 장애를 감지한 시점부터 복구 요청 직후까지 추적합니다. 다른 작업자의 변경과 응답 유실이 결과에 미치는 영향을 확인하세요.",
      ],
    ],
    [
      "#handoff-attribution",
      [
        attributionPanel,
        "전환 응답이 끊긴 뒤 최초 요청의 저장 기록을 한 번 조회합니다. 판정에 쓰인 정보와 별도 연결에서 확인한 DB 상태를 비교해 보세요.",
      ],
    ],
    [
      "#handoff-promotion",
      [
        promotionPanel,
        "심사 판정과 작업자가 받은 응답을 확인한 뒤, 별도 연결에서 읽은 최종 비율과 비교합니다. 모든 전환은 임시 저장소에서 재현했습니다.",
      ],
    ],
    [
      "#handoff-cutoff",
      [
        cutoffPanel,
        "종결을 보고한 사건들의 유효 구간을 겹쳐 봅니다. 같은 기록이라도 심사 시각에 따라 모델별 배포 심사 결과가 달라집니다.",
      ],
    ],
    [
      "#handoff-snapshot",
      [
        snapshots,
        "주문 원장을 읽기 전후로 이관표의 변경 번호를 비교합니다. 번호가 증가하면 원장을 한 번 더 읽어 종결 근거를 확인합니다.",
      ],
    ],
    [
      "#handoff-finalize",
      [
        finalize,
        "종결 요청의 응답이 끊기면 다시 쓰지 않고 저장 상태를 조회합니다. 같은 종결 표시가 남아 있어도 최신 보고에 따라 판정이 달라집니다.",
      ],
    ],
    [
      "#handoff-backfill",
      [
        backfill,
        "2번 보고를 다시 받는 사이에 4번 보고가 생길 수 있습니다. 조회 전후의 마지막 순번과 실제 접수 내역을 비교합니다.",
      ],
    ],
    [
      "#handoff-closure",
      [
        closure,
        `기본 이관 ${tickets}건은 모두 대기 중입니다. 같은 명단에서 추가 저장과 보고 순서를 바꾼 대조 실험 5종을 비교합니다.`,
      ],
    ],
    [
      "#disclosure",
      [
        disclosure,
        `기본 이관 ${tickets}건의 최초 전송, 재전송, DB 저장본을 대조했습니다. 별도 대조에서는 전송 중에만 발생한 노출도 확인할 수 있습니다.`,
      ],
    ],
    [
      "#write-audit",
      [
        ledger,
        `두 모델의 기본 ${cases}건에서 에이전트가 ${agents}건, 다른 요청이 ${others}건을 변경했습니다. 별도 대조는 이 집계에서 제외했습니다.`,
      ],
    ],
    [
      "#recovery-gate",
      [
        gate,
        `두 모델의 기본 ${cases}건 중 ${totalConfirmed}건을 확정하고 ${tickets}건을 이관했습니다. 장애를 주입한 뒤 같은 사건의 판정을 비교합니다.`,
      ],
    ],
    [
      "#handoff",
      [
        handoff,
        `두 모델 합계 · 전달 ${puts}회에서 이관표 ${tickets}건을 보존했습니다. 담당자 응답이 없어 모두 대기 중입니다.`,
      ],
    ],
    [
      "#triage",
      [
        triage,
        `두 모델 합계 · 기존 검토 중 ${totalConfirmed - confirmed}건을 추가 확정했습니다. 대조 사례는 합계에서 제외했습니다.`,
      ],
    ],
    [
      "#deferred",
      [
        deferred,
        `두 모델 합계 · 시간 초과 ${confirmed - before}건을 다시 접수하지 않고 한 번씩 조회했습니다.`,
      ],
    ],
    [
      "#reconcile",
      [
        reconcile,
        "응답이 끊긴 뒤 에이전트가 확인한 정보와 별도 연결에서 읽은 최종 원장을 대조합니다.",
      ],
    ],
    [
      "#reservation",
      [
        reservation,
        "두 요청이 같은 주문을 두고 경쟁하거나 응답이 끊겨 재전송할 때 원장에 몇 건이 남는지 확인합니다.",
      ],
    ],
    [
      "#preflight",
      [
        preflight,
        "기한 안의 반품 신청을 모델이 거절했을 때 주문 원장을 조회해 기존 판정과 비교합니다.",
      ],
    ],
    [
      "#switch",
      [
        modelSwitch,
        "같은 신선식품 반품 신청 32건에서 두 모델의 응답이 언제 달라지고 어디서 일치하는지 비교합니다.",
      ],
    ],
    [
      "#boundary",
      [
        boundary,
        "신선식품 품질 문제로 반품을 신청한 시각만 바꿔 모델과 정책의 판정을 비교합니다.",
      ],
    ],
    [
      "#retest",
      [
        retest,
        "같은 모델 응답에 근거 대조를 추가하면 새 주문에서도 오답이 줄어들까요?",
      ],
    ],
    [
      "#corroboration",
      [
        corroboration,
        "원래 주문 시각과 정책 조항으로 반품 기한을 다시 계산해 반복 거절을 검증합니다.",
      ],
    ],
    [
      "#residual",
      [
        residual,
        "새 주문 48건에서 어떤 오답이 남았는지, 한 판본만 고치면 무엇이 달라지는지 살펴봅니다.",
      ],
    ],
    [
      "#retry",
      [
        retry,
        "기한 안인데 모델이 거절한 주문만 다시 물으면 기존 정답을 지킬 수 있을까요?",
      ],
    ],
    [
      "#deadline",
      [
        deadline,
        "고객 질문을 유지하고 경과량과 기한의 비교식을 한 줄 더하면 판단이 좋아질까요?",
      ],
    ],
    [
      "#probe",
      [
        probe,
        "같은 주문에서 고객 질문만 빼면 기한 안의 반품을 잘못 거절하는 문제가 줄어들까요?",
      ],
    ],
    [
      "#holdout",
      [
        holdout,
        "새 합성 주문 48건에서 같은 모델 응답을 정책과 대조한 전후를 비교합니다.",
      ],
    ],
    ["#replay", [document.querySelector(".layout"), intro.textContent]],
    [
      "#models",
      [
        panel,
        "같은 주문에 두 정책을 적용하고 두 모델의 판단을 정답표와 비교합니다.",
      ],
    ],
    [
      "#repairs",
      [
        repairs,
        "입력을 바꾸면 놓친 승인을 되찾고 기존의 올바른 판단도 지킬 수 있을까요?",
      ],
    ],
    [
      "#safeguards",
      [
        safeguards,
        "모델의 응답을 반품 기한과 대조한 뒤 어떤 판단이 바뀌었는지 확인합니다.",
      ],
    ],
  ]);
  const heading = document.querySelector(".intro h1");
  const period = document.querySelector(".period");
  const periodLabels = [heading, ...period.querySelectorAll("small,strong")];
  const defaults = periodLabels.map((el) => el.textContent);
  const boundaryLabels = [
    "48시간 전후, 판정은 어떻게 바뀔까?",
    "마감 전",
    "승인",
    "마감 후",
    "거절",
  ];
  const switchView = () => {
    const current = views.has(location.hash) ? location.hash : "#replay";
    const deadline = current === "#boundary";
    const comparing = current === "#switch";
    const checking = current === "#preflight";
    const reserving = current === "#reservation";
    const recovering = current === "#reconcile";
    const following = current === "#deferred";
    const triaging = current === "#triage";
    const auditing = current === "#handoff";
    const reviewingRecovery = current === "#recovery-gate";
    const inspectingWrites = current === "#write-audit";
    const inspectingDisclosure = current === "#disclosure";
    const inspectingClosure = current === "#handoff-closure";
    const inspectingBackfill = current === "#handoff-backfill";
    const inspectingFinalize = current === "#handoff-finalize";
    const inspectingSnapshot = current === "#handoff-snapshot";
    const inspectingCutoff = current === "#handoff-cutoff";
    const inspectingPromotion = current === "#handoff-promotion";
    const inspectingAttribution = current === "#handoff-attribution";
    const inspectingContainment = current === "#handoff-containment";
    const recoveryView =
      inspectingContainment ||
      inspectingAttribution ||
      inspectingPromotion ||
      inspectingCutoff ||
      inspectingSnapshot ||
      inspectingFinalize ||
      inspectingBackfill ||
      inspectingClosure ||
      inspectingDisclosure ||
      inspectingWrites ||
      following ||
      recovering ||
      triaging ||
      auditing ||
      reviewingRecovery;
    followupNav.hidden = !recoveryView;
    for (const link of followupNav.children)
      link.setAttribute(
        "aria-current",
        link.hash === current ? "page" : "false",
      );
    period.classList.toggle(
      "independent",
      inspectingPromotion || inspectingAttribution || inspectingContainment,
    );
    period.setAttribute(
      "aria-label",
      inspectingContainment
        ? "합성 대조와 조건부 복구 요청 건수"
        : inspectingAttribution
          ? "합성 대조와 저장 주체 확인 건수"
          : inspectingPromotion
            ? "기존 명단과 합성 대조의 심사 건수"
            : reserving || recoveryView
              ? "두 모델의 전체 실험 규모"
              : checking
                ? "기한 내 거절 처리 방식"
                : comparing
                  ? "비교 모델"
                  : deadline
                    ? "신선식품 품질 문제의 기준 판정"
                    : "정책 변경",
    );
    const recoveryLabels = inspectingWrites
      ? [
          "원상복구한 변경도 찾을 수 있을까?",
          "기본 사건",
          cases + "건",
          "행 변경",
          agents + others + "건",
        ]
      : reviewingRecovery
        ? [
            "확정 건수가 같으면 안전할까?",
            "기존 확정",
            before + "건",
            "복구 후",
            totalConfirmed + "건",
          ]
        : auditing
          ? [
              "완료 보고를 믿어도 될까?",
              "전달",
              puts + "회",
              "이관표",
              tickets + "건",
            ]
          : triaging
            ? [
                "잠금이 풀리면 접수해도 될까?",
                "기존 확정",
                confirmed + "건",
                "복구 후",
                totalConfirmed + "건",
              ]
            : following
              ? [
                  "시간 초과 뒤, 접수를 확인할 수 있을까?",
                  "기존 확정",
                  before + "건",
                  "재확인 후",
                  confirmed + "건",
                ]
              : recovering
                ? [
                    "응답이 없어도 접수됐을까?",
                    "재시도",
                    "66회",
                    "저장",
                    "33건",
                  ]
                : reserving
                  ? [
                      "다시 보내도 한 번만 접수될까?",
                      "시나리오",
                      "165개",
                      "시도",
                      "209회",
                    ]
                  : checking
                    ? [
                        "다시 묻기 전에 원장을 확인하면?",
                        "기존",
                        "재질의",
                        "후보",
                        "조회",
                      ]
                    : comparing
                      ? [
                          "모델을 바꾸면 정답이 늘어날까?",
                          "기준",
                          "0.5B",
                          "후보",
                          "1.5B",
                        ]
                      : deadline
                        ? boundaryLabels
                        : defaults;
    const auditLabels = inspectingDisclosure
      ? [
          "저장본이 정상이면 전송도 안전할까?",
          "기본 이관",
          tickets + "건",
          "관측 지점",
          observations + "개",
        ]
      : recoveryLabels;
    const closureLabels = inspectingFinalize
      ? [
          "저장된 종결 표시는 아직 유효할까?",
          "기본 이관",
          tickets + "건",
          "재개 후 근거 부족",
          reopenedMarks + "건",
        ]
      : inspectingBackfill
        ? [
            "빠진 보고를 찾으면 사건을 닫아도 될까?",
            "기본 이관",
            tickets + "건",
            "원본 유지 시 해결",
            restored + "건",
          ]
        : inspectingClosure
          ? [
              "마지막에 도착한 보고가 최신일까?",
              "기본 이관",
              tickets + "건",
              "추가 저장 대조 해결",
              lateResolved + "건",
            ]
          : auditLabels;
    const snapshotLabels = inspectingSnapshot
      ? [
          "두 기록은 같은 시점에 유효했을까?",
          "기본 이관",
          tickets + "건",
          "표시 복구 후 근거 부족",
          restoredUnsupported + "건",
        ]
      : closureLabels;
    const labels = inspectingContainment
      ? [
          "지금 이 경로를 복구해도 될까?",
          "합성 대조",
          containment.controls.length + "건",
          "복구 요청",
          restoreCalls + "회",
        ]
      : inspectingAttribution
        ? [
            "같은 5%라도 누가 저장했을까?",
            "합성 대조",
            attribution.controls.length + "건",
            "주체 확인",
            identified + "건",
          ]
        : inspectingPromotion
          ? [
              "응답이 끊겨도 전환은 저장됐을까?",
              "기존 명단 심사",
              promotion.observed.length + "건",
              "합성 대조",
              promotion.controls.length + "건",
            ]
          : inspectingCutoff
            ? [
                "모든 종결 근거가 함께 유효한 때는?",
                "기본 이관",
                tickets + "건",
                "종결 보고",
                cutoffOrders + "건",
              ]
            : snapshotLabels;
    periodLabels.forEach((el, i) => {
      el.textContent = labels[i];
    });
    byId("more-replays").hidden = current !== "#replay";
    period.hidden = current === "#results";
    if (period.hidden) heading.textContent = "정책 변경부터 배포 판단까지";
    byId("results-link").setAttribute(
      "aria-current",
      period.hidden ? "page" : "false",
    );
    for (const [hash, [section, summary]] of views) {
      section.hidden = hash !== current;
      if (hash === current) intro.textContent = summary;
    }
    for (const link of byId("views").children)
      link.setAttribute(
        "aria-current",
        link.hash === current
          ? "page"
          : recoveryView && link.hash === "#reconcile"
            ? "location"
            : "false",
      );
  };
  switchView();
  window.addEventListener("hashchange", () => {
    switchView();
    heading.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  });
  byId("results-link").hidden = false;
  byId("views").hidden = false;
  byId("loading").hidden = true;
}
start().catch(() => {
  byId("loading").setAttribute("role", "alert");
  byId("loading").textContent =
    "검증 기록을 확인할 수 없습니다. 페이지와 데이터의 버전을 확인해 주세요.";
});
