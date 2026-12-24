import React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, Check, Copy } from "lucide-react";
import { toast } from "sonner";
import { cn, copyToClipboard, shortId } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-1.5 rounded-md text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-zinc-400 disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        primary: "bg-zinc-100 text-zinc-950 hover:bg-zinc-200",
        secondary: "border border-zinc-800 bg-zinc-900 text-zinc-100 hover:bg-zinc-800",
        ghost: "text-zinc-400 hover:bg-zinc-800/70 hover:text-zinc-100",
        danger: "border border-rose-900/60 bg-rose-950/50 text-rose-300 hover:bg-rose-900/50",
      },
      size: {
        sm: "h-7 px-2.5 text-xs",
        md: "h-8 px-3 text-xs",
        lg: "h-9 px-4 text-sm",
      },
    },
    defaultVariants: {
      variant: "secondary",
      size: "md",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  )
);
Button.displayName = "Button";

export function Input({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "h-8 w-full rounded-md border border-zinc-800 bg-zinc-950 px-2.5 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none",
        className
      )}
      {...props}
    />
  );
}

export function Textarea({
  className,
  ...props
}: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "w-full rounded-md border border-zinc-800 bg-zinc-950 px-2.5 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none",
        className
      )}
      {...props}
    />
  );
}

export function Select({
  className,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "h-8 w-full rounded-md border border-zinc-800 bg-zinc-950 px-2.5 text-xs text-zinc-100 focus:border-zinc-500 focus:outline-none",
        className
      )}
      {...props}
    />
  );
}

export function Label({
  className,
  ...props
}: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cn("mb-1 block text-[11px] font-medium uppercase tracking-wide text-zinc-500", className)}
      {...props}
    />
  );
}

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: React.ReactNode;
  tone?: "neutral" | "pass" | "fail" | "warn";
  className?: string;
}) {
  const styles = {
    neutral: "border-zinc-800 bg-zinc-900 text-zinc-300",
    pass: "border-emerald-900/70 bg-emerald-950/50 text-emerald-300",
    fail: "border-rose-900/70 bg-rose-950/50 text-rose-300",
    warn: "border-amber-900/70 bg-amber-950/50 text-amber-300",
  }[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-medium tabular-nums",
        styles,
        className
      )}
    >
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "completed"
      ? "pass"
      : status === "failed"
      ? "fail"
      : status === "cancelled"
      ? "warn"
      : "neutral";
  return <Badge tone={tone}>{status}</Badge>;
}

export function MockJudgeBanner({
  judgeType,
  warning,
}: {
  judgeType?: string | null;
  warning?: string | null;
}) {
  if (judgeType !== "mock") return null;
  return (
    <div
      role="alert"
      className="flex items-start gap-2.5 rounded-md border border-amber-900/70 bg-amber-950/30 px-3 py-2 text-xs text-amber-200"
    >
      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
      <div className="space-y-0.5">
        <div className="font-medium text-amber-300">Mock judge — not real quality</div>
        <div className="text-amber-200/80">
          {warning ||
            "Deterministic rule-based MockJudge scores can severely under-score long paraphrased answers (0.00–0.11 vs 0.80–1.00 with a real judge)."}
        </div>
      </div>
    </div>
  );
}

export function CopyId({ value, length = 8 }: { value: string | null | undefined; length?: number }) {
  const [copied, setCopied] = React.useState(false);
  if (!value) return <span className="text-zinc-600">—</span>;
  return (
    <button
      type="button"
      onClick={async (e) => {
        e.stopPropagation();
        const ok = await copyToClipboard(value);
        if (ok) {
          setCopied(true);
          toast.success(`Copied ${shortId(value, length)}`);
          setTimeout(() => setCopied(false), 1200);
        }
      }}
      className="inline-flex items-center gap-1 rounded px-1 py-0.5 font-mono text-[11px] text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
      title={`Copy ${value}`}
    >
      <span>{shortId(value, length)}</span>
      {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3 opacity-60" />}
    </button>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded bg-zinc-900", className)} />;
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-md border border-dashed border-zinc-800 bg-[#0f0f12] px-6 py-12 text-center">
      <div className="text-sm font-medium text-zinc-200">{title}</div>
      <div className="mt-1 max-w-md text-xs text-zinc-500">{description}</div>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Panel({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("rounded-md border border-zinc-800 bg-[#0f0f12]", className)}>
      {children}
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3 border-b border-zinc-800/80 pb-4">
      <div>
        <h1 className="text-lg font-semibold tracking-tight text-zinc-100">{title}</h1>
        {subtitle && <div className="mt-0.5 text-xs text-zinc-500">{subtitle}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
