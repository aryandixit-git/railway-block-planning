import * as React from"react";
import { forwardRef, type InputHTMLAttributes, type TextareaHTMLAttributes } from"react";
import { cn } from"@/lib/utils";

const base =
"focusable w-full rounded-xl bg-surface-container border border-outline-variant shadow-sm px-3 py-2 text-sm text-on-surface placeholder:text-on-surface-variant/50 disabled:cursor-not-allowed disabled:opacity-60";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
 ({ className, ...props }, ref) => (
  <input ref={ref} className={cn(base,"h-10", className)} {...props} />
 )
);
Input.displayName ="Input";

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
 ({ className, ...props }, ref) => (
  <textarea ref={ref} className={cn(base,"min-h-[80px] resize-y", className)} {...props} />
 )
);
Textarea.displayName ="Textarea";

export function Label({ className, ...props }: React.LabelHTMLAttributes<HTMLLabelElement>) {
 return (
  <label
   className={cn("mb-1.5 block text-sm font-medium text-on-surface", className)}
   {...props}
  />
 );
}

export function Field({
 label,
 hint,
 htmlFor,
 children,
 className,
}: {
 label: string;
 hint?: string;
 htmlFor?: string;
 children: React.ReactNode;
 className?: string;
}) {
 return (
  <div className={className}>
   <Label htmlFor={htmlFor}>{label}</Label>
   {children}
   {hint ? <p className="mt-1 text-xs text-on-surface-variant">{hint}</p> : null}
  </div>
 );
}
