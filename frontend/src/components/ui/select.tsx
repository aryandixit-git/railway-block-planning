import { ChevronDown } from "lucide-react";
import { forwardRef, type SelectHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/*
  A native <select> styled to match the console. We use the platform control
  (rather than a Radix listbox) deliberately: it is fully keyboard/AT-accessible
  for free, has zero portal/z-index pitfalls inside dialogs, and the option set
  here is short. Swap to a Radix Select only if we need custom option rendering.
*/
export interface SelectOption {
  value: string;
  label: string;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  options: SelectOption[];
  placeholder?: string;
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(
  ({ className, options, placeholder, ...props }, ref) => (
    <div className="relative">
      <select
        ref={ref}
        className={cn(
          "focusable h-10 w-full appearance-none rounded-xl border border-line bg-white px-3 pr-9 text-sm text-ink disabled:cursor-not-allowed disabled:opacity-60",
          className
        )}
        {...props}
      >
        {placeholder ? (
          <option value="" disabled>
            {placeholder}
          </option>
        ) : null}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-steel" />
    </div>
  )
);
Select.displayName = "Select";
