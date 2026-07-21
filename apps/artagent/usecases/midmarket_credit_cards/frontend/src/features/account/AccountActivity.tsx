import { ReceiptText, ShoppingCart } from "lucide-react";

import type {
  CommercialCardFeeAssessment,
  CommercialCardTransaction,
} from "../../types/domain";

function formatMoney(amount: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
  }).format(Number(amount));
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" }).format(
    new Date(value),
  );
}

function formatLabel(value: string): string {
  return value.replaceAll("_", " ");
}

export function AccountActivity({
  fees,
  transactions,
}: {
  fees: CommercialCardFeeAssessment[];
  transactions: CommercialCardTransaction[];
}) {
  return (
    <section className="account-activity" aria-labelledby="activity-heading">
      <div className="activity-heading">
        <ReceiptText aria-hidden="true" size={17} />
        <div><p className="eyebrow">Recent account activity</p><h2 id="activity-heading">Assessed fees</h2></div>
      </div>
      <div className="table-scroll activity-table" tabIndex={0} role="group" aria-label="Assessed fees">
        <table>
          <thead><tr><th scope="col">Date</th><th scope="col">Fee</th><th scope="col">Amount</th><th scope="col">Status</th><th scope="col">Why it posted</th></tr></thead>
          <tbody>
            {fees.map((fee) => (
              <tr key={fee.feeId}>
                <td>{formatDate(fee.assessedAt)}</td>
                <td className="fee-name">{formatLabel(fee.feeType)}</td>
                <td><strong>{formatMoney(fee.amount.amount)}</strong></td>
                <td><span className="fee-status" data-status={fee.status}>{formatLabel(fee.status)}</span></td>
                <td>{fee.explanation}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="activity-heading purchases-heading">
        <ShoppingCart aria-hidden="true" size={17} />
        <h2>Business purchases</h2>
      </div>
      <div className="table-scroll activity-table" tabIndex={0} role="group" aria-label="Business purchases">
        <table>
          <thead><tr><th scope="col">Date</th><th scope="col">Merchant</th><th scope="col">Category</th><th scope="col">Amount</th></tr></thead>
          <tbody>
            {transactions.map((transaction) => (
              <tr key={transaction.transactionId}>
                <td>{formatDate(transaction.postedAt)}</td>
                <td><strong>{transaction.merchantName}</strong><span className="transaction-location">{transaction.merchantCity}, {transaction.merchantCountry}</span></td>
                <td>{formatLabel(transaction.category)}</td>
                <td>{formatMoney(transaction.amount.amount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}