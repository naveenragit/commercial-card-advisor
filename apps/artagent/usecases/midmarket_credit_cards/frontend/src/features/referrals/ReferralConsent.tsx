import { CheckCircle2, Send } from "lucide-react";
import { useState } from "react";

import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogTrigger,
} from "../../components/ui/dialog";
export function ReferralConsent({
  consentText,
  receiptReady,
  onConfirm,
}: {
  consentText: string;
  receiptReady: boolean;
  onConfirm: () => void;
}) {
  const [confirmed, setConfirmed] = useState(false);

  if (receiptReady) {
    return (
      <div className="receipt-status" role="status" tabIndex={-1}>
        <CheckCircle2 aria-hidden="true" size={20} />
        <div>
          <strong>Follow-up requested</strong>
          <span>A non-binding secure-message referral receipt is ready.</span>
        </div>
      </div>
    );
  }

  return (
    <Dialog onOpenChange={(open) => !open && setConfirmed(false)}>
      <DialogTrigger asChild>
        <button className="secondary-button" type="button">
          <Send aria-hidden="true" size={17} /> Request follow-up
        </button>
      </DialogTrigger>
      <DialogContent
        title="Confirm non-binding follow-up"
        description="Review the exact consent statement before creating a one-use consent event."
      >
        <div className="consent-copy">
          <strong>Consent statement</strong>
          <p>{consentText}</p>
          <p className="disclosure">
            This does not submit an application, make a credit decision, or approve a product.
          </p>
        </div>
        <label className="consent-check">
          <input
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
            type="checkbox"
          />
          I confirm this exact statement for the selected product.
        </label>
        <div className="dialog-actions">
          <DialogClose asChild>
            <button className="tertiary-button" type="button">Cancel</button>
          </DialogClose>
          <DialogClose asChild>
            <button
              className="primary-button"
              disabled={!confirmed}
              onClick={onConfirm}
              type="button"
            >
              Confirm and request
            </button>
          </DialogClose>
        </div>
      </DialogContent>
    </Dialog>
  );
}