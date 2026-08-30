import { KeyRound, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input } from "./ui/input";

/**
 * Step-up MFA challenge shown before a high-consequence action (approving a
 * plan). The backend enforces the TOTP check; this only collects the 6-digit
 * code and hands it to `onConfirm`.
 */
export function MfaDialog({
  open,
  onOpenChange,
  onConfirm,
  busy,
  error,
  title = "Confirm with MFA",
  description = "Approving a plan is a signed, audit-logged action. Enter the 6-digit code from your authenticator to continue.",
  confirmLabel = "Approve plan",
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onConfirm: (code: string) => void;
  busy?: boolean;
  error?: string | null;
  title?: string;
  description?: string;
  confirmLabel?: string;
}) {
  const [code, setCode] = useState("");

  // Reset the field whenever the dialog reopens.
  useEffect(() => {
    if (open) setCode("");
  }, [open]);

  const valid = /^\d{6}$/.test(code);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <div className="mb-1 flex h-10 w-10 items-center justify-center rounded-xl bg-rail-light text-rail">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (valid && !busy) onConfirm(code);
          }}
        >
          <div className="relative">
            <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-steel" />
            <Input
              autoFocus
              inputMode="numeric"
              pattern="\d{6}"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              placeholder="000000"
              className="pl-9 text-center text-lg tracking-[0.4em] tabular"
              aria-label="6-digit authentication code"
            />
          </div>

          {error ? (
            <p className="mt-2 text-sm text-signal-red">{error}</p>
          ) : null}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={busy}>
              Cancel
            </Button>
            <Button type="submit" disabled={!valid || busy}>
              {busy ? "Verifying…" : confirmLabel}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
