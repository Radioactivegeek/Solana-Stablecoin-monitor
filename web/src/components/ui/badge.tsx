import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 w-fit shrink-0 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold leading-tight transition-colors",
  {
    variants: {
      variant: {
        default: "border-primary/40 bg-primary/15 text-primary-foreground",
        secondary: "border-border bg-secondary text-secondary-foreground",
        outline: "border-border bg-transparent text-foreground",
        normal: "border-[#34D399]/35 bg-[#34D399]/12 text-[#34D399]",
        watch: "border-[#F3A257]/35 bg-[#F3A257]/12 text-[#F3A257]",
        warning: "border-[#BB7125]/45 bg-[#BB7125]/15 text-[#F3A257]",
        critical: "border-[#F87171]/40 bg-[#F87171]/12 text-[#F87171]",
        unknown: "border-[#6E7681]/40 bg-[#6E7681]/15 text-[#9BA4B0]",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

function Badge({
  className,
  variant,
  ...props
}: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return (
    <span
      data-slot="badge"
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  );
}

export { Badge, badgeVariants };
