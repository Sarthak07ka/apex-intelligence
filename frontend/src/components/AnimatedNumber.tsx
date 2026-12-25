import React, { useEffect, useRef, useState } from "react";

export interface AnimatedNumberProps {
  value: number | null | undefined;
  decimals?: number;
  prefix?: string;
  suffix?: string;
  format?: "number" | "percent" | "compact";
  durationMs?: number;
  useGrouping?: boolean;
  className?: string;
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function formatNumber(
  num: number,
  format: "number" | "percent" | "compact",
  decimals?: number,
  useGrouping = true
): string {
  if (format === "compact") {
    return new Intl.NumberFormat("en-US", {
      notation: "compact",
      maximumFractionDigits: decimals ?? 1,
    }).format(num);
  }

  const digits = decimals ?? (format === "percent" ? 1 : 0);
  const rounded = digits === 0 ? Math.round(num) : num;
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    useGrouping,
  }).format(rounded);
}

export const AnimatedNumber: React.FC<AnimatedNumberProps> = ({
  value,
  decimals,
  prefix = "",
  suffix,
  format = "number",
  durationMs = 850,
  useGrouping = true,
  className,
}) => {
  const isValid = typeof value === "number" && Number.isFinite(value);
  const [display, setDisplay] = useState<number>(() => {
    if (!isValid) return 0;
    return prefersReducedMotion() ? value : 0;
  });
  const prevValueRef = useRef<number>(prefersReducedMotion() && isValid ? value : 0);
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }

    if (!isValid) {
      prevValueRef.current = 0;
      setDisplay(0);
      return;
    }

    const target = value;
    if (prefersReducedMotion() || durationMs <= 0) {
      prevValueRef.current = target;
      setDisplay(target);
      return;
    }

    const startValue = prevValueRef.current;
    if (startValue === target) {
      setDisplay(target);
      return;
    }

    let startTime: number | null = null;
    const step = (now: number) => {
      if (startTime === null) startTime = now;
      const elapsed = now - startTime;
      const progress = Math.min(1, elapsed / durationMs);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = startValue + (target - startValue) * eased;

      prevValueRef.current = current;
      setDisplay(current);

      if (progress < 1) {
        rafRef.current = window.requestAnimationFrame(step);
      } else {
        prevValueRef.current = target;
        setDisplay(target);
        rafRef.current = null;
      }
    };

    rafRef.current = window.requestAnimationFrame(step);

    return () => {
      if (rafRef.current !== null) {
        window.cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [isValid, value, durationMs]);

  if (!isValid) {
    return (
      <span className={`tabular-nums ${className ?? ""}`}>--</span>
    );
  }

  const effectiveSuffix =
    suffix !== undefined ? suffix : format === "percent" ? "%" : "";

  return (
    <span className={`tabular-nums ${className ?? ""}`}>
      {prefix}
      {formatNumber(display, format, decimals, useGrouping)}
      {effectiveSuffix}
    </span>
  );
};
