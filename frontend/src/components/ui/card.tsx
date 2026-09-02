import { forwardRef, type HTMLAttributes } from"react";
import { cn } from"@/lib/utils";

export const Card = forwardRef<HTMLDivElement, HTMLAttributes<HTMLDivElement>>(
 ({ className, ...props }, ref) => (
  <div ref={ref} className={cn("panel", className)} {...props} />
 )
);
Card.displayName ="Card";

export function CardHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
 return (
  <div
   className={cn("flex items-start justify-between gap-4 border-b border-outline-variant px-5 py-4", className)}
   {...props}
  />
 );
}

export function CardTitle({ className, ...props }: HTMLAttributes<HTMLHeadingElement>) {
 return <h3 className={cn("text-base font-semibold text-on-surface", className)} {...props} />;
}

export function CardDescription({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
 return <p className={cn("mt-0.5 text-sm text-on-surface-variant", className)} {...props} />;
}

export function CardContent({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
 return <div className={cn("px-5 py-4", className)} {...props} />;
}

export function CardFooter({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
 return (
  <div className={cn("flex items-center gap-3 border-t border-outline-variant px-5 py-3", className)} {...props} />
 );
}
