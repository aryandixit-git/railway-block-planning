import { Slot } from"@radix-ui/react-slot";
import { cva, type VariantProps } from"class-variance-authority";
import { forwardRef, type ButtonHTMLAttributes } from"react";
import { cn } from"@/lib/utils";

const buttonVariants = cva(
"focusable inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 [&_svg]:h-4 [&_svg]:w-4 [&_svg]:shrink-0",
 {
  variants: {
   variant: {
    primary:"bg-primary text-on-primary hover:bg-primary/90 shadow-sm",
    secondary:"bg-secondary text-on-secondary hover:bg-secondary/90",
    outline:"border border-outline-variant bg-surface-container text-on-surface hover:bg-outline-variant/40",
    ghost:"text-on-surface-variant hover:bg-outline-variant/50 hover:text-on-surface",
    danger:"bg-safety-critical text-white hover:bg-safety-critical/90",
    subtle:"bg-primary/10 text-on-surface hover:bg-primary/20",
   },
   size: {
    sm:"h-8 px-3 text-[13px]",
    md:"h-10 px-4",
    lg:"h-11 px-6 text-[15px]",
    icon:"h-9 w-9",
   },
  },
  defaultVariants: { variant:"primary", size:"md"},
 }
);

export interface ButtonProps
 extends ButtonHTMLAttributes<HTMLButtonElement>,
  VariantProps<typeof buttonVariants> {
 asChild?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
 ({ className, variant, size, asChild = false, ...props }, ref) => {
  const Comp = asChild ? Slot :"button";
  return (
   <Comp ref={ref} className={cn(buttonVariants({ variant, size }), className)} {...props} />
  );
 }
);
Button.displayName ="Button";

export { buttonVariants };
