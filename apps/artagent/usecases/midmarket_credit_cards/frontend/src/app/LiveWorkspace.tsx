import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Building2,
  ChevronLeft,
  CircleStop,
  PhoneCall,
  RotateCcw,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { CurrentCardsTable } from "../features/account/CurrentCardsTable";
import { AccountActivity } from "../features/account/AccountActivity";
import { ProductComparison } from "../features/products/ProductComparison";
import { ReferralConsent } from "../features/referrals/ReferralConsent";
import { useProjectionSession } from "../hooks/useProjectionSession";
import { api, type LiveSession } from "../lib/api";
import { parseSearchedProductNames, productIdFromName } from "../lib/product-links";
import { projectActivity, projectResourceReferences, projectTimeline } from "../lib/projection";
import { queryKeys } from "../lib/query-client";
import { clearSessionPreferences,
  readSessionPreferences,
  saveSessionPreferences,
  type OrchestrationMode,
} from "../lib/session";
import { formatUsPhone, isValidUsPhone, toE164Us } from "../lib/us-phone";

const CONSENT_TEXT = "I agree to a non-binding follow-up about the selected demo products.";
const demoLogPrefix = "[Midmarket Cards Demo]";

function formatMoney(amount: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(Number(amount));
}

function formatToolPayload(raw: string): string {
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

// The seeded product catalog labels items "fictional"; the demo shows real
// tool results, so drop that qualifier from any product text we display.
function stripDemoQualifier(text: string | undefined | null): string {
  return (text ?? "").replace(/\bfictional\b\s*/gi, "").trim();
}

function toApiMode(mode: OrchestrationMode): "voice_live" | "speech_cascade" {
  return mode === "voice-live" ? "voice_live" : "speech_cascade";
}

function idempotencyKey(sessionId: string, recommendationId: string): string {
  return `${sessionId}:${recommendationId}:${crypto.randomUUID()}`;
}

export function LiveWorkspace() {
  const stored = readSessionPreferences(sessionStorage);
  const [mode, setMode] = useState<OrchestrationMode>(stored.mode);
  const [session, setSession] = useState<LiveSession | null>(null);
  const [selectedAccountId, setSelectedAccountId] = useState("");
  const [mobileTab, setMobileTab] = useState("conversation");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [callBaselineSequence, setCallBaselineSequence] = useState(0);
  const [startupError, setStartupError] = useState<string | null>(null);
  const [createdReferralId, setCreatedReferralId] = useState<string | null>(null);
  const [isResetting, setIsResetting] = useState(false);
  const queryClient = useQueryClient();

  const companiesQuery = useQuery({
    queryKey: ["midmarket-cards", "demo-companies"],
    queryFn: api.companies,
    staleTime: 300_000,
    retry: false,
  });

  useEffect(() => {
    if (companiesQuery.data) {
      console.info(`${demoLogPrefix} company catalog loaded count=${companiesQuery.data.length}`);
      setSelectedAccountId((current) => current || companiesQuery.data[0]?.accountId || "");
    }
  }, [companiesQuery.data]);

  useEffect(() => {
    if (!stored.sessionId) return;
    let active = true;
    void api.refreshSession(stored.sessionId)
      .then((restored) => {
        if (!active) return;
        if (restored.orchestrationMode !== "voice_live") {
          sessionStorage.removeItem("midmarket-cards.session-id");
          setMode("voice-live");
          return;
        }
        setSession(restored);
        setSelectedAccountId(restored.accountId);
        setMode("voice-live");
      })
      .catch(() => {
        if (active) setStartupError("The saved session expired. Start a new authenticated session.");
        sessionStorage.removeItem("midmarket-cards.session-id");
      });
    return () => { active = false; };
    // Rehydrate once from the browser-owned session hint.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const createSession = useMutation({
    mutationFn: () => {
      if (!selectedAccountId) {
        throw new Error("Select a synthetic account");
      }
      return api.createSession(selectedAccountId, "voice_live");
    },
    onSuccess: (created) => {
      setStartupError(null);
      setSession(created);
      setMode("voice-live");
      saveSessionPreferences(sessionStorage, created.sessionId, "voice-live");
      console.info(`${demoLogPrefix} session ready mode=${created.orchestrationMode}`);
    },
    onError: () => setStartupError("The authenticated session could not be started."),
  });

  const projection = useProjectionSession(session);

  const warmupSessionId = session?.sessionId;
  useEffect(() => {
    if (!warmupSessionId) return;
    let active = true;
    void api.prewarmVoiceLive(warmupSessionId)
      .then(({ ready }) => {
        if (active) console.info(`${demoLogPrefix} realtime warmup ready=${ready}`);
      })
      .catch(() => {
        if (active) console.info(`${demoLogPrefix} realtime warmup deferred to call start`);
      });
    return () => { active = false; };
  }, [warmupSessionId]);

  useEffect(() => {
    console.info(`${demoLogPrefix} projection state=${projection.state}`);
  }, [projection.state]);
  const projected = useMemo(() => projectActivity(projection.events), [projection.events]);
  const timeline = useMemo(() => projectTimeline(projection.events), [projection.events]);
  const references = useMemo(
    () => projectResourceReferences(projection.events),
    [projection.events],
  );

  const initiateCall = useMutation({
    mutationFn: async () => {
      try {
        await api.prewarmVoiceLive(session!.sessionId);
      } catch {
        console.info(`${demoLogPrefix} realtime warmup unavailable; dialing with fallback`);
      }
      return api.initiatePhoneCall(session!.sessionId, toE164Us(phoneNumber));
    },
    onMutate: () => {
      setStartupError(null);
      setCallBaselineSequence(
        projection.events.reduce((latest, event) => Math.max(latest, event.sequence), 0),
      );
    },
    onError: () => setStartupError("The phone call could not be started."),
    onSuccess: (call) => {
      console.info(`${demoLogPrefix} outbound call accepted status=${call.status}`);
    },
  });
  const terminateCall = useMutation({
    mutationFn: () => api.terminatePhoneCall(
      session!.sessionId,
      initiateCall.data!.call_id,
    ),
    onError: () => setStartupError("The phone call could not be ended from the console."),
  });
  const callLifecycle = useMemo(
    () => projection.events.filter(
      (event) => event.sequence > callBaselineSequence
        && ["RUN_STARTED", "RUN_FINISHED", "RUN_ERROR"].includes(event.type),
    ).at(-1),
    [callBaselineSequence, projection.events],
  );
  const callState = terminateCall.isSuccess || callLifecycle?.type === "RUN_FINISHED"
    ? "ended"
    : callLifecycle?.type === "RUN_ERROR"
      ? "failed"
      : callLifecycle?.type === "RUN_STARTED"
        ? "connected"
        : initiateCall.isPending || initiateCall.isSuccess
          ? "dialing"
          : "ready";
  const callStateLabel = {
    ready: "Ready to call",
    dialing: "Dialing phone",
    connected: "Phone connected",
    ended: "Call ended",
    failed: "Call failed",
  }[callState];

  useEffect(() => {
    console.info(`${demoLogPrefix} call state=${callState}`);
  }, [callState]);
  const accountQuery = useQuery({
    queryKey: [
      ...queryKeys.account(session?.sessionId ?? "pending"),
      references.account?.resourceVersion ?? "pending",
    ],
    queryFn: () => api.account(session!.sessionId),
    enabled: Boolean(session && callState === "connected" && references.account),
    retry: false,
  });
  const recommendationReference = references.recommendation;
  const recommendationQuery = useQuery({
    queryKey: queryKeys.recommendation(
      session?.sessionId ?? "pending",
      recommendationReference?.resourceId ?? "pending",
    ),
    queryFn: () => api.recommendation(session!.sessionId, recommendationReference!.resourceId),
    enabled: Boolean(session && recommendationReference),
    placeholderData: (previous) => previous,
    retry: false,
  });
  const recommendation = recommendationQuery.data;
  const recommendationProductIds = recommendation?.items.map((item) => item.productId) ?? [];
  const productsQuery = useQuery({
    queryKey: [
      ...queryKeys.products(recommendation?.catalogVersion ?? "pending"),
      session?.sessionId ?? "pending",
      ...recommendationProductIds,
    ],
    queryFn: async () => {
      console.info(
        `${demoLogPrefix} product details requested count=${recommendationProductIds.length}`,
      );
      const results = await Promise.allSettled(
        recommendationProductIds.map((productId) => api.product(session!.sessionId, productId)),
      );
      const products = results.flatMap((result) =>
        result.status === "fulfilled" ? [result.value] : []
      );
      console.info(`${demoLogPrefix} product details loaded count=${products.length}`);
      return products;
    },
    enabled: Boolean(session && recommendationProductIds.length > 0),
    placeholderData: (previous) => previous,
    staleTime: 300_000,
    retry: false,
  });
  const products = productsQuery.data ?? [];
  const account = accountQuery.data;
  const topProduct = products.find(
    (product) => product.productId === recommendation?.items[0]?.productId,
  );

  const referralMutation = useMutation({
    mutationFn: async () => {
      if (!session || !recommendation || recommendation.items.length === 0) {
        throw new Error("A recommendation is required");
      }
      const productIds = recommendation.items.map((item) => item.productId);
      const consent = await api.consent(session.sessionId, recommendation.recommendationId, productIds);
      return api.referral(
        session.sessionId,
        recommendation.recommendationId,
        productIds,
        ["controls"],
        consent,
        idempotencyKey(session.sessionId, recommendation.recommendationId),
      );
    },
    onSuccess: (referral) => {
      queryClient.setQueryData(
        queryKeys.referral(session!.sessionId, referral.referralId),
        referral,
      );
      setCreatedReferralId(referral.referralId);
    },
  });
  const receiptReferralId = createdReferralId ?? references.referral?.resourceId ?? "pending";
  const referralQuery = useQuery({
    queryKey: queryKeys.referral(session?.sessionId ?? "pending", receiptReferralId),
    queryFn: () => api.referralReceipt(session!.sessionId, receiptReferralId),
    enabled: Boolean(session && receiptReferralId !== "pending"),
    retry: false,
  });

  const resetDemo = async (): Promise<void> => {
    if (!session) return;
    setIsResetting(true);
    setStartupError(null);
    try {
      const sessionId = session.sessionId;
      if (initiateCall.data && (callState === "dialing" || callState === "connected")) {
        await api.terminatePhoneCall(sessionId, initiateCall.data.call_id);
      }
      await api.resetSession(sessionId);
      clearSessionPreferences(sessionStorage);
      setSession(null);
      await queryClient.cancelQueries({
        predicate: (query) => query.queryKey.includes(sessionId),
      });
      queryClient.removeQueries({
        predicate: (query) => query.queryKey.includes(sessionId),
      });
      createSession.reset();
      initiateCall.reset();
      terminateCall.reset();
      referralMutation.reset();
      setMode("speech-cascade");
      setMobileTab("conversation");
      setPhoneNumber("");
      setCallBaselineSequence(0);
      setCreatedReferralId(null);
      console.info(`${demoLogPrefix} demo reset completed`);
    } catch {
      setStartupError("The demo could not be reset. Try again.");
    } finally {
      setIsResetting(false);
    }
  };

  if (!session) {
    return (
      <main className="workspace-shell start-shell">
        <header className="topbar">
          <div className="brand-block">
            <ShieldCheck aria-hidden="true" size={22} />
            <div><h1>Commercial Card Advisor</h1><span className="synthetic-badge">Synthetic data</span></div>
          </div>
          <a className="icon-text-button" href="/" aria-label="Return to ART Voice">
            <ChevronLeft aria-hidden="true" size={17} /> Exit
          </a>
        </header>
        <section className="start-panel" aria-labelledby="start-heading">
          <p className="eyebrow">Authenticated demo</p>
          <h2 id="start-heading">Start a commercial card session</h2>
          <p>Select the synthetic account to match when the phone call connects. Account information stays hidden until that connection is detected.</p>
          {companiesQuery.isError || startupError ? (
            <div className="inline-alert" role="alert">
              <strong>{startupError ?? "Synthetic companies are unavailable."}</strong>
              <button onClick={() => void companiesQuery.refetch()} type="button">Retry</button>
            </div>
          ) : null}
          <label className="field-label" htmlFor="demo-account">Demo account</label>
          <select
            disabled={companiesQuery.isPending || createSession.isPending}
            id="demo-account"
            onChange={(event) => setSelectedAccountId(event.target.value)}
            value={selectedAccountId}
          >
            {(companiesQuery.data ?? []).map((company) => (
              <option key={company.accountId} value={company.accountId}>
                {company.companyName.replace(" (Synthetic)", "")} - {company.customerName}
              </option>
            ))}
          </select>
          <button
            className="primary-button"
            disabled={!selectedAccountId || createSession.isPending}
            onClick={() => createSession.mutate()}
            type="button"
          >
            {createSession.isPending ? "Starting..." : "Start session"}
          </button>
        </section>
      </main>
    );
  }

  return (
    <main className="workspace-shell">
      <header className="topbar">
        <div className="brand-block">
          <ShieldCheck aria-hidden="true" size={22} />
          <div><h1>Commercial Card Advisor</h1><span className="synthetic-badge">Synthetic data</span></div>
        </div>
        <div className="topbar-actions">
          <span className="connection-status" role="status">
            <span aria-hidden="true" className="status-dot" data-state={projection.state} />
            Projection {projection.state} · {callStateLabel}
          </span>
          <button
            className="icon-text-button reset-button"
            disabled={isResetting || initiateCall.isPending || terminateCall.isPending}
            onClick={() => void resetDemo()}
            type="button"
          >
            <RotateCcw aria-hidden="true" size={16} />
            {isResetting ? "Resetting" : "Reset demo"}
          </button>
          <a className="icon-text-button" href="/" aria-label="Return to ART Voice"><ChevronLeft aria-hidden="true" size={17} /> Exit</a>
        </div>
      </header>

      <nav className="mobile-tabs" aria-label="Workspace views" role="tablist">
        {["conversation", "account", "recommendations"].map((tab) => (
          <button aria-selected={mobileTab === tab} className={mobileTab === tab ? "active" : ""} key={tab} onClick={() => setMobileTab(tab)} role="tab" type="button">{tab}</button>
        ))}
      </nav>

      <div className="workspace-grid">
        <aside className="control-rail" data-mobile-active={mobileTab === "account"}>
          <section aria-labelledby="company-heading">
            <p className="eyebrow" id="company-heading">Demo company</p>
            <div className="company-name"><Building2 aria-hidden="true" size={19} /><span>{account?.companyName ?? (callState === "connected" ? "Matching phone number" : "Waiting for call")}</span></div>
            <span className="caller-name">{account ? `${account.customer.fullName} · ${account.customer.role}` : "Account loads after the call connects"}</span>
          </section>
          <section aria-labelledby="mode-heading">
            <p className="eyebrow" id="mode-heading">Orchestration mode</p>
            <strong>Voice Live</strong>
          </section>
          <section className="call-state" aria-labelledby="call-heading">
            <p className="eyebrow" id="call-heading">Call state</p>
            <strong>{callStateLabel}</strong>
            <span className="phone-audio-note">Audio plays on the phone speaker.</span>
          </section>
          <div className="phone-controls">
            <label className="field-label" htmlFor="phone-number">Phone number (US)</label>
            <div className="phone-input-group">
              <span className="phone-prefix" aria-hidden="true">+1</span>
              <input
                autoComplete="tel-national"
                disabled={callState === "dialing" || callState === "connected"}
                id="phone-number"
                inputMode="tel"
                maxLength={14}
                onChange={(event) => setPhoneNumber(formatUsPhone(event.target.value))}
                placeholder="(555) 010-0123"
                type="tel"
                value={phoneNumber}
              />
            </div>
            <button
              className="primary-button"
              disabled={
                projection.state !== "connected"
                || !isValidUsPhone(phoneNumber)
                || callState === "dialing"
                || callState === "connected"
              }
              onClick={() => initiateCall.mutate()}
              type="button"
            >
              <PhoneCall aria-hidden="true" size={18} /> Call phone
            </button>
            <button
              className="secondary-button danger-action"
              disabled={!initiateCall.data || callState !== "connected" || terminateCall.isPending}
              onClick={() => terminateCall.mutate()}
              type="button"
            >
              <CircleStop aria-hidden="true" size={18} /> End call
            </button>
          </div>
          {startupError ? <div className="inline-alert" role="alert"><strong>{startupError}</strong></div> : null}
        </aside>

        <section className="conversation-region" data-mobile-active={mobileTab === "conversation"} aria-labelledby="conversation-heading">
          <div className="region-heading"><div><p className="eyebrow">Live conversation</p><h2 id="conversation-heading">Midmarket Card Representative</h2></div><span className="agent-label">{timeline.activeAgent} active</span></div>
          <div className="transcript" role="log" aria-live="polite" aria-relevant="additions">
            {timeline.items.map((item) => (
              item.kind === "message" ? (
                <article className="transcript-message" data-role={item.role} key={`m-${item.id}`}><strong>{item.role === "user" ? "Caller" : timeline.activeAgent}</strong><p>{item.text}{item.complete ? "" : "…"}</p></article>
              ) : (
                <div className="transcript-tool" key={`t-${item.id}`}>
                  <details>
                    <summary>
                      <span className="tool-activity-icon" aria-hidden="true"><Wrench size={13} /></span>
                      <span className="tool-activity-label">{item.label}</span>
                      <span className={`tool-activity-status tool-activity-status--${item.status}`}>
                        {item.status === "completed" ? "Completed" : "Running…"}
                      </span>
                    </summary>
                    {item.args ? <div className="tool-activity-detail"><span className="tool-activity-detail-label">Request</span><pre>{formatToolPayload(item.args)}</pre></div> : null}
                    <div className="tool-activity-detail"><span className="tool-activity-detail-label">Response</span><pre>{item.result ? formatToolPayload(item.result) : (item.status === "completed" ? "No details returned." : "Awaiting result…")}</pre></div>
                    {item.toolName === "midmarket_card_account_get" ? (
                      <div className="tool-activity-links">
                        <Link className="tool-activity-link" to="/account">View account details →</Link>
                      </div>
                    ) : null}
                    {(item.toolName === "midmarket_card_products_search" || item.toolName === "midmarket_card_recommendations_create") && parseSearchedProductNames(item.result).length > 0 ? (
                      <div className="tool-activity-links">
                        <span className="tool-activity-detail-label">Open product details</span>
                        <ul className="tool-activity-link-list">
                          {parseSearchedProductNames(item.result).map((name) => (
                            <li key={name}>
                              <Link className="tool-activity-link" to={`/product/${productIdFromName(name)}`}>{stripDemoQualifier(name)} →</Link>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </details>
                </div>
              )
            ))}
            {timeline.items.length === 0 ? <p className="empty-state">Start a phone call to see the live conversation.</p> : null}
            <div className="activity-row" aria-busy={projection.state !== "connected"}><ShieldCheck aria-hidden="true" size={16} />{projected.activity.at(-1) ?? `Projection ${projection.state}`}</div>
          </div>
        </section>

        <aside className="insight-region" data-mobile-active={mobileTab === "recommendations"} aria-label="Account and recommendations">
          <section className="account-summary">
            <div className="region-heading compact"><div><p className="eyebrow">Account snapshot</p><h2>Available credit</h2></div><span>Synthetic account</span></div>
            {accountQuery.isError ? <div className="inline-alert" role="alert"><strong>Account details are temporarily unavailable.</strong><button onClick={() => void accountQuery.refetch()} type="button">Retry</button></div> : <strong className="metric">{account ? formatMoney(account.aggregateAvailableCredit.amount) : "Waiting"}</strong>}
            <div className="metric-row"><span>Current balance</span><strong>{account ? formatMoney(account.aggregateCurrentBalance.amount) : "—"}</strong></div>
            <div className="metric-row"><span>Active cards</span><strong>{account?.activeCardCount ?? "—"}</strong></div>
            {account ? <CurrentCardsTable data={account.currentCards.map((card) => ({ product: `${card.productName} · ${card.cardTier}`, cards: account.activeCardCount, annualSpend: formatMoney(account.trailingTwelveMonthSpend.amount) }))} /> : null}
          </section>
          {account ? <AccountActivity fees={account.feeAssessments} transactions={account.recentTransactions} /> : null}
          <section
            aria-busy={recommendationQuery.isFetching || productsQuery.isFetching}
            aria-live="polite"
            className="recommendation-section"
          >
            <div className="region-heading compact"><div><p className="eyebrow">{recommendationQuery.isFetching ? "Updating live fit" : "Top match"}</p><h2>{topProduct?.name ?? "Waiting for recommendation"}</h2></div><span className="score">{recommendation?.items[0] ? `${Math.round(recommendation.items[0].totalScore * 100)}%` : "—"}</span></div>
            {recommendationQuery.isError ? <div className="inline-alert" role="alert"><strong>Recommendation details are temporarily unavailable.</strong><button onClick={() => void recommendationQuery.refetch()} type="button">Retry</button></div> : <p>{stripDemoQualifier(topProduct?.summary) || "Discuss the company goals to generate a ranked product set."}</p>}
            <ul className="reason-list">{recommendation?.items[0]?.reasons.map((reason) => <li key={reason}>{stripDemoQualifier(reason)}</li>)}</ul>
            {recommendation?.items[0] ? <div className="tradeoff"><strong>Tradeoff</strong><span>{stripDemoQualifier(recommendation.items[0].tradeoff)}</span></div> : null}
            {recommendation ? <div className="recommendation-actions"><ProductComparison products={products} currentCard={account?.currentCards[0]} /><ReferralConsent consentText={CONSENT_TEXT} receiptReady={Boolean(referralQuery.data)} onConfirm={() => referralMutation.mutate()} /></div> : null}
            {referralMutation.isError ? <div className="inline-alert" role="alert"><strong>The follow-up request was not created. Consent was not reused.</strong></div> : null}
          </section>
        </aside>
      </div>
    </main>
  );
}
