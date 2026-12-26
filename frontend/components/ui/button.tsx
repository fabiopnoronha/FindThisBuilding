import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { twMerge } from "tailwind-merge";
const variants = cva(
  "inline-flex cursor-pointer items-center justify-center gap-2 whitespace-nowrap rounded-xl font-semibold transition-colors disabled:pointer-events-none disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-700",
  {
    variants: {
      variant: {
        default: "bg-brand hover:bg-deep text-white shadow-sm px-5 py-3",
        outline: "bg-white border border-line hover:bg-wash px-3 py-2",
        ghost: "hover:bg-wash px-2 py-2",
        danger: "text-red-700 hover:bg-red-50 p-2",
      },
    },
    defaultVariants: { variant: "default" },
  },
);
export function Button({
  className,
  variant,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof variants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp
      data-slot="button"
      className={twMerge(variants({ variant }), className)}
      {...props}
    />
  );
}
