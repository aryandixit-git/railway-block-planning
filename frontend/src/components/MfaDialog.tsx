import { KeyRound, ShieldCheck, QrCode } from "lucide-react";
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
import { getMfaSetup } from "@/lib/api";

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
 const [setupMode, setSetupMode] = useState(false);
 const [setupUri, setSetupUri] = useState<string | null>(null);
 const [setupLoading, setSetupLoading] = useState(false);

 // Reset the field whenever the dialog reopens.
 useEffect(() => {
  if (open) {
   setCode("");
   setSetupMode(false);
   setSetupUri(null);
  }
 }, [open]);

 const valid = /^\d{6}$/.test(code);

 const handleSetup = async () => {
  setSetupMode(true);
  setSetupLoading(true);
  try {
   const res = await getMfaSetup();
   setSetupUri(res.uri);
  } catch (err) {
   console.error("Failed to fetch MFA setup URI", err);
  } finally {
   setSetupLoading(false);
  }
 };

 return (
  <Dialog open={open} onOpenChange={onOpenChange}>
   <DialogContent className="max-w-md">
    <DialogHeader>
     <div className="mb-1 flex h-10 w-10 items-center justify-center rounded-xl bg-primary-fixed text-primary">
      <ShieldCheck className="h-5 w-5" />
     </div>
     <DialogTitle>{title}</DialogTitle>
     <DialogDescription>{description}</DialogDescription>
    </DialogHeader>

    {setupMode ? (
     <div className="flex flex-col items-center justify-center space-y-4 py-4">
      <p className="text-sm font-medium text-on-surface">Scan this QR code with Google Authenticator or Authy</p>
      {setupLoading ? (
       <div className="flex h-[150px] w-[150px] items-center justify-center rounded bg-slate-100 dark:bg-slate-800">
        <span className="text-sm text-slate-500">Loading...</span>
       </div>
      ) : setupUri ? (
       <img
        src={`https://api.qrserver.com/v1/create-qr-code/?size=150x150&data=${encodeURIComponent(setupUri)}`}
        alt="MFA QR Code"
        width={150}
        height={150}
        className="rounded bg-white p-2"
       />
      ) : (
       <p className="text-sm text-safety-critical">Failed to load setup code.</p>
      )}
      <Button variant="outline" size="sm" onClick={() => setSetupMode(false)}>
       Done Scanning
      </Button>
     </div>
    ) : (
     <form
      onSubmit={(e) => {
       e.preventDefault();
       if (valid && !busy) onConfirm(code);
      }}
     >
      <div className="relative">
       <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-on-surface-variant" />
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
       <p className="mt-2 text-sm text-safety-critical">{error}</p>
      ) : null}

      <div className="mt-4 flex items-center justify-between">
       <Button type="button" variant="ghost" size="sm" onClick={handleSetup} className="text-xs text-primary">
        <QrCode className="mr-1.5 h-3.5 w-3.5" />
        Setup Authenticator
       </Button>
       
       <DialogFooter>
        <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={busy}>
         Cancel
        </Button>
        <Button type="submit" disabled={!valid || busy}>
         {busy ? "Verifying…" : confirmLabel}
        </Button>
       </DialogFooter>
      </div>
     </form>
    )}
   </DialogContent>
  </Dialog>
 );
}
