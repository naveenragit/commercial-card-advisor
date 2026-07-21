import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, CreditCard } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { api } from "../lib/api";
import { readSessionPreferences } from "../lib/session";

function stripDemoQualifier(text: string | undefined | null): string {
  return (text ?? "").replace(/\bfictional\b\s*/gi, "").trim();
}

function formatMoney(amount: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(Number(amount));
}

function formatLabel(value: string): string {
  return value.replaceAll("_", " ");
}

function ListBlock({ label, items }: { label: string; items: readonly string[] }) {
  if (!items.length) return null;
  return (
    <div className="detail-list-block">
      <span className="detail-list-label">{label}</span>
      <ul className="reason-list">{items.map((item) => <li key={item}>{stripDemoQualifier(item)}</li>)}</ul>
    </div>
  );
}

export function ProductDetailsPage() {
  const { productId = "" } = useParams();
  const { sessionId } = readSessionPreferences(sessionStorage);
  const productQuery = useQuery({
    queryKey: ["midmarket-cards", "product-detail", sessionId ?? "none", productId],
    queryFn: () => api.product(sessionId!, productId),
    enabled: Boolean(sessionId && productId),
    retry: false,
  });
  const product = productQuery.data;

  return (
    <main className="detail-page" aria-labelledby="product-detail-heading">
      <div className="detail-topbar">
        <Link className="icon-text-button back-button" to="/">
          <ChevronLeft aria-hidden="true" size={17} /> Back to call
        </Link>
        <span className="synthetic-badge">Synthetic data</span>
      </div>

      <header className="detail-header">
        <div className="brand-block">
          <CreditCard aria-hidden="true" size={22} />
          <div>
            <p className="eyebrow">Product details</p>
            <h1 id="product-detail-heading">{product ? stripDemoQualifier(product.name) : "Product information"}</h1>
          </div>
        </div>
        {product ? <span className="synthetic-badge">{formatLabel(product.category)}</span> : null}
      </header>

      {!sessionId ? (
        <div className="inline-alert" role="alert">
          <strong>No active session.</strong>
          <span>Start a call from the live workspace to view product details.</span>
        </div>
      ) : productQuery.isError ? (
        <div className="inline-alert" role="alert">
          <strong>Product details are temporarily unavailable.</strong>
          <button onClick={() => void productQuery.refetch()} type="button">Retry</button>
        </div>
      ) : productQuery.isPending ? (
        <p className="empty-state">Loading product details…</p>
      ) : product ? (
        <div className="detail-grid">
          <section className="detail-card wide">
            <div className="region-heading compact"><div><p className="eyebrow">Overview</p><h2>Summary</h2></div></div>
            <p>{stripDemoQualifier(product.summary)}</p>
            <div className="metric-row"><span>Card tier</span><strong>{formatLabel(product.cardTier)}</strong></div>
            <div className="metric-row"><span>Payment type</span><strong>{formatLabel(product.paymentType)}</strong></div>
            <div className="metric-row"><span>Reward type</span><strong>{formatLabel(product.rewardType)}</strong></div>
            <div className="metric-row"><span>Base reward rate</span><strong>{product.baseRewardRate}%</strong></div>
            <ListBlock label="Ideal for" items={product.idealFor} />
            <ListBlock label="Key features" items={product.features} />
          </section>

          <section className="detail-card">
            <div className="region-heading compact"><div><p className="eyebrow">Fees</p><h2>Fee schedule</h2></div></div>
            <div className="metric-row"><span>Annual fee</span><strong>{formatMoney(product.annualFeeAmount)}</strong></div>
            <div className="metric-row"><span>Additional card fee</span><strong>{formatMoney(product.additionalCardFeeAmount)}</strong></div>
            <div className="metric-row"><span>Foreign transaction</span><strong>{product.foreignTransactionFeePercent}%</strong></div>
            <div className="metric-row"><span>Balance transfer</span><strong>{product.balanceTransferFeePercent}%</strong></div>
            <div className="metric-row"><span>Cash advance</span><strong>{product.cashAdvanceFeePercent}%</strong></div>
            <div className="metric-row"><span>Late payment</span><strong>{formatMoney(product.latePaymentFeeAmount)}</strong></div>
            <div className="metric-row"><span>Returned payment</span><strong>{formatMoney(product.returnedPaymentFeeAmount)}</strong></div>
            <ListBlock label="Fee details" items={product.feeDetails} />
          </section>

          <section className="detail-card">
            <div className="region-heading compact"><div><p className="eyebrow">Interest</p><h2>APR terms</h2></div></div>
            <div className="metric-row"><span>Purchase APR</span><strong>{product.purchaseAprMinPercent ?? "—"}–{product.purchaseAprMaxPercent ?? "—"}%</strong></div>
            <div className="metric-row"><span>Intro purchase APR</span><strong>{product.introPurchaseAprPercent ?? "—"}% · {product.introPurchaseAprMonths} mo</strong></div>
            <div className="metric-row"><span>Cash advance APR</span><strong>{product.cashAdvanceAprPercent ?? "—"}%</strong></div>
            <div className="metric-row"><span>Penalty APR</span><strong>{product.penaltyAprPercent ?? "—"}%</strong></div>
            <div className="metric-row"><span>Grace period</span><strong>{product.gracePeriodDays} days</strong></div>
            <div className="metric-row"><span>Min. interest charge</span><strong>{formatMoney(product.minimumInterestChargeAmount)}</strong></div>
          </section>

          <section className="detail-card">
            <div className="region-heading compact"><div><p className="eyebrow">Rewards</p><h2>Rewards &amp; welcome offer</h2></div></div>
            <ListBlock label="Reward details" items={product.rewardDetails} />
            <p>{stripDemoQualifier(product.welcomeOfferSummary)}</p>
            <div className="metric-row"><span>Welcome bonus</span><strong>{product.welcomeBonusPoints.toLocaleString()} pts</strong></div>
            <div className="metric-row"><span>Bonus value</span><strong>{formatMoney(product.welcomeBonusValueAmount)}</strong></div>
            <div className="metric-row"><span>Spend requirement</span><strong>{formatMoney(product.welcomeBonusSpendAmount)} · {product.welcomeBonusSpendMonths} mo</strong></div>
          </section>

          <section className="detail-card">
            <div className="region-heading compact"><div><p className="eyebrow">Capabilities</p><h2>Controls &amp; integrations</h2></div></div>
            <ListBlock label="Controls" items={product.controls} />
            <ListBlock label="Integrations" items={product.integrations} />
            <ListBlock label="Travel benefits" items={product.travelBenefits} />
            <ListBlock label="Protection benefits" items={product.protectionBenefits} />
          </section>

          <section className="detail-card wide">
            <div className="region-heading compact"><div><p className="eyebrow">Terms</p><h2>Terms &amp; disclosures</h2></div></div>
            <p>{stripDemoQualifier(product.termsSummary)}</p>
            <div className="metric-row"><span>Credit limit terms</span><strong>{stripDemoQualifier(product.creditLimitTerms)}</strong></div>
            <ListBlock label="Tradeoffs" items={product.tradeoffs} />
            <ListBlock label="Disclosures" items={product.disclosures} />
            <div className="metric-row"><span>Catalog version</span><strong>{product.catalogVersion}</strong></div>
            <div className="metric-row"><span>Terms version</span><strong>{product.termsVersion}</strong></div>
          </section>
        </div>
      ) : null}
    </main>
  );
}
