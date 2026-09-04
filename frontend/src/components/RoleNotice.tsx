import { ShieldCheck } from"lucide-react";
import { useAuth } from"@/lib/auth";
import type { Role } from"@/lib/types";
import { titleCase } from"@/lib/utils";

/*
  "This page is read-only for you" banner.

  House rule (see GuideDialog): a page you lack rights for SAYS so rather than
  hiding. Everyone shares the same operating picture; only the write action is
  withheld. So each page disables its write control AND explains why in the same
  place, instead of leaving a dead button that answers with a 403 toast.

  `allowed` must mirror the backend's require_role(...) for that action — the
  banner is a courtesy, the 403 is the enforcement.
*/
export function RoleNotice({
 allowed,
 action,
 className,
}: {
 allowed: Role[];
 action: string;
 className?: string;
}) {
 const { user, hasRole } = useAuth();
 if (hasRole(...allowed)) return null;

 const roles = allowed.map((r) => titleCase(r));
 const list =
  roles.length <= 1
   ? roles.join("")
   : `${roles.slice(0, -1).join(", ")} or ${roles[roles.length - 1]}`;

 return (
  <div
   className={
    "mb-5 flex items-start gap-2 rounded-xl border border-warning-impact/40 bg-warning-impact/10 px-4 py-3 text-sm text-slate-700 dark:text-slate-200 "+
    (className ??"")
   }
  >
   <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-warning-impact"/>
   <span>
    You're signed in as <strong>{titleCase(user?.role ??"")}</strong>. You can read everything
    here, but {action} requires the <strong>{list}</strong> role.
   </span>
  </div>
 );
}
