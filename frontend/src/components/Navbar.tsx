"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Calculator, Camera, GitCompare, Grid3X3, ShieldCheck } from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Catalogue", icon: Grid3X3 },
  { href: "/calculator", label: "Calculator", icon: Calculator },
  { href: "/visualizer", label: "Visualizer", icon: Camera },
  { href: "/compare", label: "Compare", icon: GitCompare },
  { href: "/admin", label: "Admin", icon: ShieldCheck },
];

export function Navbar() {
  const pathname = usePathname();

  return (
    <>
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-stone-200">
        <div className="max-w-6xl mx-auto px-4 h-14 flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2 font-bold text-stone-900 tracking-tight">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-amber-600 text-white text-sm">
              TS
            </span>
            <span className="text-base sm:text-lg">Tile Showroom</span>
          </Link>

          <nav className="hidden md:flex items-center gap-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium transition ${
                    active ? "bg-amber-50 text-amber-800" : "text-stone-600 hover:bg-stone-100"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </Link>
              );
            })}
          </nav>
        </div>
      </header>

      <nav className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-white border-t border-stone-200 flex justify-around py-1.5 px-1">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex flex-col items-center gap-0.5 px-1.5 py-1 rounded-lg text-[11px] font-medium ${
                active ? "text-amber-700" : "text-stone-500"
              }`}
            >
              <Icon className="h-5 w-5" />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>
    </>
  );
}
