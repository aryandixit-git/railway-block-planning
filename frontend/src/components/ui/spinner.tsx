import { Loader2 } from"lucide-react";
import { cn } from"@/lib/utils";

export function Spinner({ className }: { className?: string }) {
 return <Loader2 className={cn("animate-spin", className)} aria-hidden />;
}

export function FullScreenLoader({ label }: { label?: string }) {
 return (
  <div
   className="flex h-full min-h-screen w-full flex-col items-center justify-center gap-3 bg-surface text-on-surface-variant"
   role="status"
   aria-live="polite"
  >
   <Spinner className="h-6 w-6 text-primary"/>
   {label ? <p className="text-sm">{label}</p> : null}
  </div>
 );
}
