import * as React from"react";
import * as TabsPrimitive from"@radix-ui/react-tabs";
import { forwardRef } from"react";
import { cn } from"@/lib/utils";

export const Tabs = TabsPrimitive.Root;

export const TabsList = forwardRef<
 React.ElementRef<typeof TabsPrimitive.List>,
 React.ComponentPropsWithoutRef<typeof TabsPrimitive.List>
>(({ className, ...props }, ref) => (
 <TabsPrimitive.List
  ref={ref}
  className={cn("inline-flex items-center gap-1 rounded-xl border border-outline-variant bg-surface-container p-1", className)}
  {...props}
 />
));
TabsList.displayName ="TabsList";

export const TabsTrigger = forwardRef<
 React.ElementRef<typeof TabsPrimitive.Trigger>,
 React.ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger>
>(({ className, ...props }, ref) => (
 <TabsPrimitive.Trigger
  ref={ref}
  className={cn(
  "focusable inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium text-on-surface-variant transition-colors hover:text-on-surface data-[state=active]:bg-primary data-[state=active]:text-white",
   className
  )}
  {...props}
 />
));
TabsTrigger.displayName ="TabsTrigger";

export const TabsContent = forwardRef<
 React.ElementRef<typeof TabsPrimitive.Content>,
 React.ComponentPropsWithoutRef<typeof TabsPrimitive.Content>
>(({ className, ...props }, ref) => (
 <TabsPrimitive.Content
  ref={ref}
  className={cn("focusable mt-4 animate-fade-in", className)}
  {...props}
 />
));
TabsContent.displayName ="TabsContent";
