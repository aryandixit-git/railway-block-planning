import { AlertTriangle, Inbox, RefreshCw } from"lucide-react";
import { Button } from"./button";
import { cn } from"@/lib/utils";

export function EmptyState({
 title,
 description,
 icon: Icon = Inbox,
 className,
}: {
 title: string;
 description?: string;
 icon?: typeof Inbox;
 className?: string;
}) {
 return (
  <div className={cn("flex flex-col items-center justify-center gap-2 px-6 py-14 text-center", className)}>
   <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-outline-variant/50 text-on-surface-variant">
    <Icon className="h-5 w-5"/>
   </div>
   <p className="text-sm font-medium text-on-surface">{title}</p>
   {description ? <p className="max-w-sm text-sm text-on-surface-variant">{description}</p> : null}
  </div>
 );
}

export function ErrorState({
 error,
 onRetry,
 className,
}: {
 error: Error;
 onRetry?: () => void;
 className?: string;
}) {
 return (
  <div className={cn("flex flex-col items-center justify-center gap-3 px-6 py-12 text-center", className)}>
   <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-safety-critical/10 text-safety-critical">
    <AlertTriangle className="h-5 w-5"/>
   </div>
   <div>
    <p className="text-sm font-medium text-on-surface">Couldn't load this data</p>
    <p className="mx-auto mt-1 max-w-md text-sm text-on-surface-variant">{error.message}</p>
   </div>
   {onRetry ? (
    <Button variant="outline"size="sm"onClick={onRetry}>
     <RefreshCw className="h-4 w-4"/> Retry
    </Button>
   ) : null}
  </div>
 );
}

/** Skeleton rows for a loading table. */
export function SkeletonRows({ rows = 5, cols = 4 }: { rows?: number; cols?: number }) {
 return (
  <div className="space-y-2 p-4">
   {Array.from({ length: rows }).map((_, r) => (
    <div key={r} className="flex gap-3">
     {Array.from({ length: cols }).map((_, c) => (
      <div
       key={c}
       className="skeleton h-6 rounded-md"
       style={{ width: `${100 / cols}%` }}
      />
     ))}
    </div>
   ))}
  </div>
 );
}
