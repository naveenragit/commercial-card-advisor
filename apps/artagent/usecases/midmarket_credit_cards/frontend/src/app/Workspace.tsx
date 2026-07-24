import { useQuery } from "@tanstack/react-query";
import {
  Building2,
  ChevronLeft,
  CircleStop,
  Mic,
  MicOff,
  ShieldCheck,
} from "lucide-react";
import { useState } from "react";

import { CurrentCardsTable } from "../features/account/CurrentCardsTable";
import { AccountActivity } from "../features/account/AccountActivity";
import { ProductComparison } from "../features/products/ProductComparison";
import { ReferralConsent } from "../features/referrals/ReferralConsent";
import { workspaceFixture } from "../fixtures";
import { queryKeys } from "../lib/query-client";
import { projectActivity } from "../lib/projection";
import type { OrchestrationMode } from "../lib/session";
import { LiveWorkspace } from "./LiveWorkspace";

function formatMoney(amount: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(Number(amount));
}

function FixtureWorkspace() {
  const [muted, setMuted] = useState(false);
  const [mode, setMode] = useState<OrchestrationMode>("voice-live");
  const [mobileTab, setMobileTab] = useState("conversation");
  const [referralRequested, setReferralRequested] = useState(false);
  const fixtureState = new URLSearchParams(window.location.search).get("fixture");
  const sessionId = workspaceFixture.recommendation.sessionId;
  const projection = projectActivity(workspaceFixture.projectionEvents);
  const accountQuery = useQuery({
    queryKey: queryKeys.account(sessionId),
    queryFn: async () => {
      if (fixtureState === "account-error") {
        throw new Error("Fixture account service unavailable");
      }
      return workspaceFixture.account;
    },
    staleTime: 30_000,
    retry: false,
  });
  const productQuery = useQuery({
    queryKey: queryKeys.products(workspaceFixture.product.catalogVersion),
    queryFn: async () => {
      if (fixtureState === "search-error") {
        throw new Error("Fixture search service unavailable");
      }
      return fixtureState === "no-results" ? [] : workspaceFixture.products;
    },
    staleTime: 300_000,
    retry: false,
  });
  const recommendationQuery = useQuery({
    queryKey: queryKeys.recommendation(
      sessionId,
      workspaceFixture.recommendation.recommendationId,
    ),
    queryFn: async () => workspaceFixture.recommendation,
    staleTime: 30_000,
  });
  const referralQuery = useQuery({
    queryKey: queryKeys.referral(sessionId, workspaceFixture.referral.referralId),
    queryFn: async () => workspaceFixture.referral,
    enabled: referralRequested,
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  });

  const account = accountQuery.data;
  const products = productQuery.data;
  const product = products?.find(
    (item) => item.productId === workspaceFixture.recommendation.items[0]?.productId,
  );
  const recommendation = recommendationQuery.data;

  return (
    <main className="workspace-shell">
      <header className="topbar">
        <div className="brand-block">
          <ShieldCheck aria-hidden="true" size={22} />
          <div>
            <h1>Commercial Card Advisor</h1>
            <span className="synthetic-badge">Synthetic data</span>
          </div>
        </div>
        <div className="topbar-actions">
          <span className="connection-status" role="status">
            <span aria-hidden="true" className="status-dot" /> Fixture connected
          </span>
          <a className="icon-text-button" href="/" aria-label="Return to ART Voice">
            <ChevronLeft aria-hidden="true" size={17} /> Exit
          </a>
        </div>
      </header>

      <nav className="mobile-tabs" aria-label="Workspace views" role="tablist">
        {["conversation", "account", "recommendations"].map((tab) => (
          <button
            aria-selected={mobileTab === tab}
            className={mobileTab === tab ? "active" : ""}
            key={tab}
            onClick={() => setMobileTab(tab)}
            role="tab"
            type="button"
          >
            {tab}
          </button>
        ))}
      </nav>

      <div className="workspace-grid">
        <aside className="control-rail" data-mobile-active={mobileTab === "account"}>
          <section aria-labelledby="company-heading">
            <p className="eyebrow" id="company-heading">Demo company</p>
            <div className="company-name">
              <Building2 aria-hidden="true" size={19} />
              <span>{account?.companyName ?? "Loading company"}</span>
            </div>
            <span className="caller-name">{account ? `${account.customer.fullName} · ${account.customer.role}` : "Loading caller"}</span>
          </section>

          <section aria-labelledby="mode-heading">
            <p className="eyebrow" id="mode-heading">Orchestration mode</p>
            <div className="segmented-control">
              <button
                aria-pressed={mode === "voice-live"}
                onClick={() => setMode("voice-live")}
                type="button"
              >
                Voice Live
              </button>
              <button
                aria-pressed={mode === "speech-cascade"}
                onClick={() => setMode("speech-cascade")}
                type="button"
              >
                Cascade
              </button>
            </div>
          </section>

          <section className="call-state" aria-labelledby="call-heading">
            <p className="eyebrow" id="call-heading">Call state</p>
            <strong>Card advisor is speaking</strong>
            <div className="level-meter" aria-label="Input level: quiet" role="img">
              {Array.from({ length: 12 }, (_, index) => (
                <span key={index} style={{ height: `${8 + (index % 5) * 4}px` }} />
              ))}
            </div>
          </section>

          <div className="call-controls">
            <button
              aria-label={muted ? "Unmute microphone" : "Mute microphone"}
              className="icon-button"
              onClick={() => setMuted((value) => !value)}
              title={muted ? "Unmute microphone" : "Mute microphone"}
              type="button"
            >
              {muted ? <MicOff aria-hidden="true" /> : <Mic aria-hidden="true" />}
            </button>
            <button
              aria-label="End fixture call"
              className="icon-button danger"
              title="End fixture call"
              type="button"
            >
              <CircleStop aria-hidden="true" />
            </button>
          </div>
        </aside>

        <section
          className="conversation-region"
          data-mobile-active={mobileTab === "conversation"}
          aria-labelledby="conversation-heading"
        >
          <div className="region-heading">
            <div>
              <p className="eyebrow">Live conversation</p>
              <h2 id="conversation-heading">Midmarket Card Representative</h2>
            </div>
            <span className="agent-label">{projection.activeAgent} active</span>
          </div>
          <div className="transcript" role="log" aria-live="polite" aria-relevant="additions">
            <article className="transcript-message" data-role="user">
              <strong>You</strong>
              <p>We need stronger purchasing controls and single-use virtual cards.</p>
            </article>
            {projection.messages.filter((message) => message.complete).map((message) => (
              <article className="transcript-message" data-role={message.role === "user" ? "user" : "assistant"} key={message.messageId}>
                <strong>{message.role === "user" ? "You" : "Card advisor"}</strong>
                <p>{message.text}</p>
              </article>
            ))}
            <div className="activity-row" aria-busy="false">
              <ShieldCheck aria-hidden="true" size={16} />
              {projection.activity.at(-1) ?? "Account verified"} · recommendation ready
            </div>
          </div>
          <form className="composer" onSubmit={(event) => event.preventDefault()}>
            <label className="sr-only" htmlFor="message">Message the card advisor</label>
            <input id="message" placeholder="Ask about controls, fees, or tradeoffs" />
            <button type="submit">Send</button>
          </form>
        </section>

        <aside
          className="insight-region"
          data-mobile-active={mobileTab === "recommendations"}
          aria-label="Account and recommendations"
        >
          <section className="account-summary">
            <div className="region-heading compact">
              <div>
                <p className="eyebrow">Account snapshot</p>
                <h2>Available credit</h2>
              </div>
              <span>Synthetic account</span>
            </div>
            {accountQuery.isError ? (
              <div className="inline-alert" role="alert">
                <strong>Account details are temporarily unavailable.</strong>
                <button onClick={() => void accountQuery.refetch()} type="button">Retry</button>
              </div>
            ) : (
              <strong className="metric">
                {account ? formatMoney(account.aggregateAvailableCredit.amount) : "—"}
              </strong>
            )}
            <div className="metric-row">
              <span>Current balance</span>
              <strong>{account ? formatMoney(account.aggregateCurrentBalance.amount) : "—"}</strong>
            </div>
            <div className="metric-row">
              <span>Active cards</span>
              <strong>{account?.activeCardCount ?? "—"}</strong>
            </div>
            {account ? (
              <CurrentCardsTable
                data={account.currentCards.map((currentCard) => ({
                  product: `${currentCard.productName} · ${currentCard.cardTier}`,
                  cards: account.activeCardCount,
                  annualSpend: formatMoney(account.trailingTwelveMonthSpend.amount),
                }))}
              />
            ) : null}
          </section>

          {account ? (
            <AccountActivity
              fees={account.feeAssessments}
              transactions={account.recentTransactions}
            />
          ) : null}

          <section className="recommendation-section">
            <div className="region-heading compact">
              <div>
                <p className="eyebrow">Top match</p>
                <h2>{product?.name ?? "Loading recommendation"}</h2>
              </div>
              <span className="score">
                {recommendation ? `${Math.round(recommendation.items[0].totalScore * 100)}%` : "—"}
              </span>
            </div>
            {productQuery.isError ? (
              <div className="inline-alert" role="alert">
                <strong>Product search is temporarily unavailable.</strong>
                <button onClick={() => void productQuery.refetch()} type="button">Retry</button>
              </div>
            ) : products?.length === 0 ? (
              <div className="inline-alert" role="status">
                <strong>No products match the current needs.</strong>
                <span>Refine the goals in the conversation and search again.</span>
              </div>
            ) : (
              <p>{product?.summary}</p>
            )}
            <ul className="reason-list">
              {recommendation?.items[0].reasons.map((reason) => <li key={reason}>{reason}</li>)}
            </ul>
            <div className="tradeoff">
              <strong>Tradeoff</strong>
              <span>{recommendation?.items[0].tradeoff}</span>
            </div>
            <div className="recommendation-actions">
              <ProductComparison
                products={(products ?? []).slice(0, 5)}
                currentCard={account?.currentCards[0]}
              />
              <ReferralConsent
                consentText={workspaceFixture.consent.consentText}
                receiptReady={Boolean(referralQuery.data)}
                onConfirm={() => setReferralRequested(true)}
              />
            </div>
          </section>
        </aside>
      </div>
    </main>
  );
}

export function Workspace() {
  const fixtureState = new URLSearchParams(window.location.search).get("fixture");
  return fixtureState ? <FixtureWorkspace /> : <LiveWorkspace />;
}