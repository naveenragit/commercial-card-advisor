import { useQuery } from "@tanstack/react-query";
import { Building2, ChevronLeft, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";

import { AccountActivity } from "../features/account/AccountActivity";
import { api } from "../lib/api";
import { queryKeys } from "../lib/query-client";
import { readSessionPreferences } from "../lib/session";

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

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  }).format(new Date(value));
}

export function AccountDetailsPage() {
  const { sessionId } = readSessionPreferences(sessionStorage);
  const accountQuery = useQuery({
    queryKey: sessionId
      ? [...queryKeys.account(sessionId), "details"]
      : ["midmarket-cards", "account", "none"],
    queryFn: () => api.account(sessionId!),
    enabled: Boolean(sessionId),
    retry: false,
  });
  const account = accountQuery.data;

  return (
    <main className="detail-page" aria-labelledby="account-detail-heading">
      <div className="detail-topbar">
        <Link className="icon-text-button back-button" to="/">
          <ChevronLeft aria-hidden="true" size={17} /> Back to call
        </Link>
        <span className="synthetic-badge">Synthetic data</span>
      </div>

      <header className="detail-header">
        <div className="brand-block">
          <Building2 aria-hidden="true" size={22} />
          <div>
            <p className="eyebrow">Account details</p>
            <h1 id="account-detail-heading">
              {account ? account.companyName.replace(" (Synthetic)", "") : "Account information"}
            </h1>
          </div>
        </div>
        {account ? (
          <span className="caller-name">
            {account.customer.fullName} · {account.customer.role}
          </span>
        ) : null}
      </header>

      {!sessionId ? (
        <div className="inline-alert" role="alert">
          <strong>No active session.</strong>
          <span>Start a call from the live workspace to view account details.</span>
        </div>
      ) : accountQuery.isError ? (
        <div className="inline-alert" role="alert">
          <strong>Account details are temporarily unavailable.</strong>
          <button onClick={() => void accountQuery.refetch()} type="button">Retry</button>
        </div>
      ) : accountQuery.isPending ? (
        <p className="empty-state">Loading account details…</p>
      ) : account ? (
        <div className="detail-grid">
          <section className="detail-card">
            <div className="region-heading compact">
              <div><p className="eyebrow">Balances</p><h2>Available credit</h2></div>
              <ShieldCheck aria-hidden="true" size={18} />
            </div>
            <strong className="metric">{formatMoney(account.aggregateAvailableCredit.amount)}</strong>
            <div className="metric-row"><span>Current balance</span><strong>{formatMoney(account.aggregateCurrentBalance.amount)}</strong></div>
            <div className="metric-row"><span>Credit limit</span><strong>{formatMoney(account.aggregateCreditLimit.amount)}</strong></div>
            <div className="metric-row"><span>Trailing 12-month spend</span><strong>{formatMoney(account.trailingTwelveMonthSpend.amount)}</strong></div>
            <div className="metric-row"><span>Active cards</span><strong>{account.activeCardCount}</strong></div>
            <div className="metric-row"><span>Cardholders</span><strong>{account.cardholderCount}</strong></div>
          </section>

          <section className="detail-card">
            <div className="region-heading compact"><div><p className="eyebrow">Company profile</p><h2>Profile</h2></div></div>
            <div className="metric-row"><span>Industry</span><strong>{account.industry}</strong></div>
            <div className="metric-row"><span>Headquarters</span><strong>{account.headquartersRegion}</strong></div>
            <div className="metric-row"><span>Annual revenue</span><strong>{formatLabel(account.annualRevenueBand)}</strong></div>
            <div className="metric-row"><span>Employees</span><strong>{formatLabel(account.employeeCountBand)}</strong></div>
            <div className="metric-row"><span>Relationship</span><strong>{formatLabel(account.relationshipStatus)}</strong></div>
            <div className="metric-row"><span>Account status</span><strong>{formatLabel(account.accountStatus)}</strong></div>
            <div className="metric-row"><span>Delinquency</span><strong>{formatLabel(account.delinquencyStatus)}</strong></div>
            <div className="metric-row"><span>Review date</span><strong>{formatDate(account.reviewDate)}</strong></div>
          </section>

          <section className="detail-card wide">
            <div className="region-heading compact"><div><p className="eyebrow">Current cards</p><h2>Issued products</h2></div></div>
            <div className="table-scroll activity-table" tabIndex={0} role="group" aria-label="Issued products">
              <table>
                <thead><tr><th scope="col">Product</th><th scope="col">Tier</th><th scope="col">Last 4</th><th scope="col">Payment</th><th scope="col">Opened</th><th scope="col">Annual fee</th></tr></thead>
                <tbody>
                  {account.currentCards.map((card) => (
                    <tr key={card.cardLastFour}>
                      <td><strong>{card.productName}</strong></td>
                      <td>{formatLabel(card.cardTier)}</td>
                      <td>•••• {card.cardLastFour}</td>
                      <td>{formatLabel(card.paymentType)}</td>
                      <td>{formatDate(card.openedOn)}</td>
                      <td>{formatMoney(card.annualFeeAmount.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="detail-card wide">
            <AccountActivity fees={account.feeAssessments} transactions={account.recentTransactions} />
          </section>

          <section className="detail-card">
            <div className="region-heading compact"><div><p className="eyebrow">Spend by category</p><h2>Distribution</h2></div></div>
            {Object.entries(account.spendByCategory).map(([category, percent]) => (
              <div className="metric-row" key={category}><span>{formatLabel(category)}</span><strong>{percent}%</strong></div>
            ))}
          </section>

          <section className="detail-card">
            <div className="region-heading compact"><div><p className="eyebrow">Needs &amp; gaps</p><h2>Servicing context</h2></div></div>
            {account.requestedCapabilities.length ? (
              <div className="detail-list-block"><span className="detail-list-label">Requested capabilities</span><ul className="reason-list">{account.requestedCapabilities.map((item) => <li key={item}>{item}</li>)}</ul></div>
            ) : null}
            {account.currentCapabilityGaps.length ? (
              <div className="detail-list-block"><span className="detail-list-label">Capability gaps</span><ul className="reason-list">{account.currentCapabilityGaps.map((item) => <li key={item}>{item}</li>)}</ul></div>
            ) : null}
            {account.currentPainPoints.length ? (
              <div className="detail-list-block"><span className="detail-list-label">Pain points</span><ul className="reason-list">{account.currentPainPoints.map((item) => <li key={item}>{item}</li>)}</ul></div>
            ) : null}
          </section>
        </div>
      ) : null}
    </main>
  );
}
