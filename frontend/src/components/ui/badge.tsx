import { cva, type VariantProps } from"class-variance-authority";
import { type HTMLAttributes } from"react";
import { cn } from"@/lib/utils";

const badgeVariants = cva(
"inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium",
 {
  variants: {
   tone: {
    neutral:"border-outline-variant bg-outline-variant/40 text-on-surface-variant",
    rail:"border-primary/30 bg-primary/10 text-on-primary-container",
    green:"border-signal-green/30 bg-success-optimized/10 text-success-optimized",
    amber:"border-signal-amber/40 bg-warning-impact/15 text-[#9A6800]",
    red:"border-signal-red/30 bg-safety-critical/10 text-safety-critical",
    ink:"border-ink/20 bg-ink/5 text-on-surface",
    secondary:"border-secondary/30 bg-secondary/10 text-secondary",
   },
  },
  defaultVariants: { tone:"neutral"},
 }
);

export interface BadgeProps
 extends HTMLAttributes<HTMLSpanElement>,
  VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
 return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}

export { badgeVariants };
