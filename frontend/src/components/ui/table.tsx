import { type HTMLAttributes, type TdHTMLAttributes, type ThHTMLAttributes } from"react";
import { cn } from"@/lib/utils";

export function Table({ className, ...props }: HTMLAttributes<HTMLTableElement>) {
 return (
  <div className="w-full overflow-x-auto">
   <table className={cn("w-full border-collapse text-sm", className)} {...props} />
  </div>
 );
}

export function THead({ className, ...props }: HTMLAttributes<HTMLTableSectionElement>) {
 return <thead className={cn("", className)} {...props} />;
}

export function TBody({ className, ...props }: HTMLAttributes<HTMLTableSectionElement>) {
 return <tbody className={cn("", className)} {...props} />;
}

export function TR({ className, ...props }: HTMLAttributes<HTMLTableRowElement>) {
 return (
  <tr
   className={cn("border-b border-outline-variant last:border-0 hover:bg-surface/70", className)}
   {...props}
  />
 );
}

export function TH({ className, ...props }: ThHTMLAttributes<HTMLTableCellElement>) {
 return (
  <th
   className={cn(
   "eyebrow whitespace-nowrap px-3 py-2.5 text-left align-top",
    className
   )}
   {...props}
  />
 );
}

export function TD({ className, ...props }: TdHTMLAttributes<HTMLTableCellElement>) {
 return <td className={cn("px-3 py-2.5 align-top text-on-surface", className)} {...props} />;
}
