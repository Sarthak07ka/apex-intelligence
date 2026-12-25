import React, {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { Info } from "lucide-react";

export type TooltipSide = "top" | "bottom" | "left" | "right";

export interface InfoTooltipProps {
  content: React.ReactNode;
  title?: string;
  side?: TooltipSide;
  children?: React.ReactNode;
  className?: string;
}

const GAP = 8;
const VIEWPORT_PAD = 10;
const HOVER_DELAY_MS = 120;

interface Coords {
  top: number;
  left: number;
  actualSide: TooltipSide;
}

function oppositeSide(side: TooltipSide): TooltipSide {
  switch (side) {
    case "top":
      return "bottom";
    case "bottom":
      return "top";
    case "left":
      return "right";
    case "right":
      return "left";
  }
}

function computePosition(
  triggerRect: DOMRect,
  tipWidth: number,
  tipHeight: number,
  preferred: TooltipSide
): Coords {
  const vw = window.innerWidth;
  const vh = window.innerHeight;

  const fitsOn = (s: TooltipSide): boolean => {
    if (s === "top") return triggerRect.top - GAP - tipHeight >= VIEWPORT_PAD;
    if (s === "bottom") return triggerRect.bottom + GAP + tipHeight <= vh - VIEWPORT_PAD;
    if (s === "left") return triggerRect.left - GAP - tipWidth >= VIEWPORT_PAD;
    return triggerRect.right + GAP + tipWidth <= vw - VIEWPORT_PAD;
  };

  let actualSide: TooltipSide = preferred;
  if (!fitsOn(preferred)) {
    const opp = oppositeSide(preferred);
    if (fitsOn(opp)) {
      actualSide = opp;
    } else {
      const fallbacks: TooltipSide[] = ["bottom", "top", "right", "left"];
      const match = fallbacks.find((s) => fitsOn(s));
      if (match) actualSide = match;
    }
  }

  let top = 0;
  let left = 0;

  if (actualSide === "top") {
    top = triggerRect.top - tipHeight - GAP;
    left = triggerRect.left + triggerRect.width / 2 - tipWidth / 2;
  } else if (actualSide === "bottom") {
    top = triggerRect.bottom + GAP;
    left = triggerRect.left + triggerRect.width / 2 - tipWidth / 2;
  } else if (actualSide === "left") {
    top = triggerRect.top + triggerRect.height / 2 - tipHeight / 2;
    left = triggerRect.left - tipWidth - GAP;
  } else {
    top = triggerRect.top + triggerRect.height / 2 - tipHeight / 2;
    left = triggerRect.right + GAP;
  }

  left = Math.max(VIEWPORT_PAD, Math.min(vw - tipWidth - VIEWPORT_PAD, left));
  top = Math.max(VIEWPORT_PAD, Math.min(vh - tipHeight - VIEWPORT_PAD, top));

  return { top, left, actualSide };
}

export const InfoTooltip: React.FC<InfoTooltipProps> = ({
  content,
  title,
  side = "top",
  children,
  className,
}) => {
  const [open, setOpen] = useState(false);
  const [coords, setCoords] = useState<Coords | null>(null);
  const triggerRef = useRef<HTMLSpanElement | null>(null);
  const tipRef = useRef<HTMLDivElement | null>(null);
  const timerRef = useRef<number | null>(null);
  const tooltipId = useId();

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const close = useCallback(() => {
    clearTimer();
    setOpen(false);
    setCoords(null);
  }, [clearTimer]);

  const openWithDelay = useCallback(
    (delayMs: number) => {
      clearTimer();
      if (delayMs <= 0) {
        setOpen(true);
        return;
      }
      timerRef.current = window.setTimeout(() => {
        timerRef.current = null;
        setOpen(true);
      }, delayMs);
    },
    [clearTimer]
  );

  const updatePosition = useCallback(() => {
    const triggerEl = triggerRef.current;
    const tipEl = tipRef.current;
    if (!triggerEl || !tipEl) return;
    const triggerRect = triggerEl.getBoundingClientRect();
    const tipRect = tipEl.getBoundingClientRect();
    setCoords(computePosition(triggerRect, tipRect.width, tipRect.height, side));
  }, [side]);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, content, title, updatePosition]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    const onDismiss = () => close();

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("scroll", onDismiss, true);
    window.addEventListener("resize", onDismiss);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("scroll", onDismiss, true);
      window.removeEventListener("resize", onDismiss);
    };
  }, [open, close]);

  useEffect(() => clearTimer, [clearTimer]);

  const handleMouseEnter = () => openWithDelay(HOVER_DELAY_MS);
  const handleMouseLeave = () => close();
  const handleFocus = () => openWithDelay(0);
  const handleBlur = (e: React.FocusEvent<HTMLElement>) => {
    if (e.currentTarget.contains(e.relatedTarget as Node | null)) return;
    close();
  };

  const hasChildren = children !== undefined && children !== null;
  const wrapperClass = className ?? "inline-flex items-center";

  const portal =
    open && typeof document !== "undefined"
      ? createPortal(
          <div
            ref={tipRef}
            id={tooltipId}
            role="tooltip"
            data-side={coords?.actualSide ?? side}
            style={{
              position: "fixed",
              top: coords ? coords.top : -9999,
              left: coords ? coords.left : -9999,
              visibility: coords ? "visible" : "hidden",
              zIndex: 9999,
            }}
            className="apex-tooltip-pop pointer-events-none max-w-[280px] rounded-md border border-[#32323C] bg-[#111114]/96 px-3 py-2 text-[11.5px] leading-[1.45] text-[#E4E4E7] shadow-[0_16px_42px_rgba(0,0,0,0.72)] backdrop-blur-md"
          >
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-y-2 left-0 w-[2px] rounded-r bg-gradient-to-b from-[#E10600] via-[#E10600]/65 to-transparent"
            />
            <div className="pl-1.5">
              {title && (
                <div className="mb-0.5 font-mono-num text-[10px] font-semibold uppercase tracking-[0.09em] text-[#FAFAFA]">
                  {title}
                </div>
              )}
              <div className="text-[#A1A1AA]">{content}</div>
            </div>
          </div>,
          document.body
        )
      : null;

  if (!hasChildren) {
    return (
      <>
        <span
          ref={triggerRef}
          className={wrapperClass}
          onMouseEnter={handleMouseEnter}
          onMouseLeave={handleMouseLeave}
        >
          <button
            type="button"
            aria-label={title || "Explain"}
            aria-describedby={open ? tooltipId : undefined}
            onFocus={handleFocus}
            onBlur={handleBlur}
            className="inline-flex h-4 w-4 items-center justify-center rounded-full text-[#71717A] transition-colors duration-150 hover:text-[#FAFAFA] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#E10600]"
          >
            <Info className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </span>
        {portal}
      </>
    );
  }

  return (
    <>
      <span
        ref={triggerRef}
        className={wrapperClass}
        aria-describedby={open ? tooltipId : undefined}
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
        onFocus={handleFocus}
        onBlur={handleBlur}
      >
        {children}
      </span>
      {portal}
    </>
  );
};

export interface MetricLabelProps {
  label: string;
  tip: string;
  title?: string;
  className?: string;
}

export const MetricLabel: React.FC<MetricLabelProps> = ({
  label,
  tip,
  title,
  className,
}) => (
  <span className={`inline-flex items-center gap-1.5 ${className ?? ""}`}>
    <span className="apex-label">{label}</span>
    <InfoTooltip title={title ?? label} content={tip} />
  </span>
);
