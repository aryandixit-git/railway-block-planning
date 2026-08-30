import { cva, type VariantProps } from "class-variance-authority";
import { type HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium",
  {
    variants: {
      tone: {
        neutral: "border-line bg-line/40 text-steel",
        rail: "border-rail/30 bg-rail/10 text-rail-dark",
        green: "border-signal-green/30 bg-signal-green/10 text-signal-green",
        amber: "border-signal-amber/40 bg-signal-amber/15 text-[#9A6800]",
        red: "border-signal-red/30 bg-signal-red/10 text-signal-red",
        ink: "border-ink/20 bg-ink/5 text-ink",
      },
    },
    defaultVariants: { tone: "neutral" },
  }
);

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}

export { badgeVariants };
