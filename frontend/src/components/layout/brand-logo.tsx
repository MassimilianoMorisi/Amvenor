import Image from "next/image";
import type { ReactElement } from "react";

type BrandLogoVariant = "mark" | "full";
type BrandLogoSize = "sm" | "md" | "lg";

interface BrandLogoProps {
  readonly variant?: BrandLogoVariant;
  readonly size?: BrandLogoSize;
  readonly priority?: boolean;
}

const MARK_DIMENSIONS: Readonly<
  Record<BrandLogoSize, { readonly px: number; readonly textClass: string }>
> = {
  sm: { px: 28, textClass: "text-base" },
  md: { px: 34, textClass: "text-lg" },
  lg: { px: 42, textClass: "text-xl" },
};

const FULL_WIDTHS: Readonly<Record<BrandLogoSize, number>> = {
  sm: 136,
  md: 176,
  lg: 220,
};

const FULL_ASPECT_RATIO = 640 / 480;

export function BrandLogo({
  variant = "mark",
  size = "sm",
  priority = false,
}: BrandLogoProps): ReactElement {
  if (variant === "full") {
    const width: number = FULL_WIDTHS[size];
    const height: number = Math.round(width / FULL_ASPECT_RATIO);

    return (
      <span className="inline-flex items-center">
        <Image
          src="/images/amvenor-logo.png"
          alt="AMVENOR — Personal Financial OS"
          width={width}
          height={height}
          priority={priority}
          className="block dark:hidden"
        />
        <Image
          src="/images/amvenor-logo-dark.png"
          alt="AMVENOR — Personal Financial OS"
          width={width}
          height={height}
          priority={priority}
          className="hidden dark:block"
        />
      </span>
    );
  }

  const { px, textClass } = MARK_DIMENSIONS[size];

  return (
    <span className="inline-flex items-center gap-2.5">
      <Image
        src="/images/amvenor-mark.png"
        alt=""
        aria-hidden="true"
        width={px}
        height={px}
        priority={priority}
        className="block shrink-0 dark:hidden"
      />
      <Image
        src="/images/amvenor-mark-dark.png"
        alt=""
        aria-hidden="true"
        width={px}
        height={px}
        priority={priority}
        className="hidden shrink-0 dark:block"
      />
      <span
        className={`${textClass} font-semibold tracking-tight text-neutral-900 dark:text-neutral-100`}
      >
        AMVENOR
      </span>
    </span>
  );
}
