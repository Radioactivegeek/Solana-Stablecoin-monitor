"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, BookOpen, ChartNoAxesCombined, Compass, FileText } from "lucide-react";

const navigationItems = [
  { href: "/", label: "Overview", Icon: Compass },
  { href: "/collateral-stress", label: "Collateral Stress", Icon: Activity },
  { href: "/replays", label: "Event Replays", Icon: ChartNoAxesCombined },
] as const;

const utilityItems = [
  { href: "/methodology", label: "Methodology", Icon: BookOpen },
  { href: "/brief", label: "Weekly Brief", Icon: FileText },
] as const;

function isActiveRoute(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function SiteNavigation() {
  const pathname = usePathname();

  return (
    <>
      <nav className="topnav" aria-label="Main navigation">
        {navigationItems.map(({ href, label, Icon }) => {
          const active = isActiveRoute(pathname, href);
          return (
            <Link
              href={href}
              className={`nav-link${active ? " nav-link-active" : ""}`}
              aria-current={active ? "page" : undefined}
              key={href}
            >
              <Icon size={15} aria-hidden="true" />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="topbar-utility">
        <nav className="utility-nav" aria-label="Reference guides">
          {utilityItems.map(({ href, label, Icon }) => {
            const active = isActiveRoute(pathname, href);
            return (
              <Link
                href={href}
                className={`utility-link${active ? " utility-link-active" : ""}`}
                aria-current={active ? "page" : undefined}
                key={href}
              >
                <Icon size={13} aria-hidden="true" />
                {label}
              </Link>
            );
          })}
        </nav>
        <span className="utility-divider" aria-hidden="true" />
      </div>
      <nav className="mobile-nav" aria-label="Mobile navigation">
        {navigationItems.map(({ href, label }) => {
          const active = isActiveRoute(pathname, href);
          return (
            <Link
              href={href}
              className={`mobile-nav-link${active ? " mobile-nav-link-active" : ""}`}
              aria-current={active ? "page" : undefined}
              key={href}
            >
              {label}
            </Link>
          );
        })}
      </nav>
    </>
  );
}
