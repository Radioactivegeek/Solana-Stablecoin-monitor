"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BookOpen, FileText } from "lucide-react";

const utilityLinks = [
  { href: "/methodology", label: "Methodology", Icon: BookOpen },
  { href: "/brief", label: "Weekly Brief", Icon: FileText },
] as const;

export function BottomUtilityNav() {
  const pathname = usePathname();

  return (
    <aside className="floating-utility-nav" aria-label="Reference guides">
      {utilityLinks.map(({ href, label, Icon }) => {
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            className={`floating-utility-pill backdrop-blur-md${active ? " floating-utility-pill-active" : ""}`}
            aria-current={active ? "page" : undefined}
          >
            <Icon size={13} aria-hidden="true" />
            <span>{label}</span>
          </Link>
        );
      })}
    </aside>
  );
}
