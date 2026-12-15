"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import type { ReactElement, ReactNode } from "react";

import { useAuth } from "@/components/auth/auth-provider";

import { ThemeToggle } from "./theme-toggle";

interface NavItem {
  readonly label: string;
  readonly href: string;
  readonly available: boolean;
}

function getNavItems(isAuthenticated: boolean): readonly NavItem[] {
  return [
    { label: "Overview", href: "/", available: true },
    { label: "Accounts", href: "/accounts", available: isAuthenticated },
    {
      label: "Transactions",
      href: "/transactions",
      available: isAuthenticated,
    },
    { label: "Recurring", href: "/recurring", available: isAuthenticated },
    { label: "Budgets", href: "/budgets", available: isAuthenticated },
    { label: "Goals", href: "/goals", available: isAuthenticated },
    { label: "Categories", href: "/categories", available: isAuthenticated },
    { label: "Import", href: "/import", available: isAuthenticated },
    { label: "Export", href: "/export", available: isAuthenticated },
    { label: "Profile", href: "/profile", available: isAuthenticated },
  ];
}

interface NavigationListProps {
  readonly pathname: string;
  readonly isAuthenticated: boolean;
  readonly onNavigate?: () => void;
}

function NavigationList({
  pathname,
  isAuthenticated,
  onNavigate,
}: NavigationListProps): ReactElement {
  const navItems: readonly NavItem[] = getNavItems(isAuthenticated);

  return (
    <ul className="space-y-1">
      {navItems.map((item: NavItem): ReactElement => {
        const isActive: boolean = pathname === item.href;

        if (!item.available) {
          return (
            <li key={item.href}>
              <span
                aria-disabled="true"
                className="flex items-center justify-between rounded-md px-3 py-2 text-sm text-neutral-400 dark:text-neutral-600"
              >
                <span>{item.label}</span>
                <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-neutral-500 dark:bg-neutral-800/80 dark:text-neutral-500">
                  Sign in
                </span>
              </span>
            </li>
          );
        }

        return (
          <li key={item.href}>
            <Link
              href={item.href}
              onClick={onNavigate}
              aria-current={isActive ? "page" : undefined}
              className={
                isActive
                  ? "flex items-center rounded-md bg-neutral-900 px-3 py-2 text-sm font-medium text-white dark:bg-neutral-100 dark:text-neutral-900"
                  : "flex items-center rounded-md px-3 py-2 text-sm font-medium text-neutral-700 hover:bg-neutral-100 dark:text-neutral-300 dark:hover:bg-neutral-800"
              }
            >
              {item.label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

interface AppShellProps {
  readonly children: ReactNode;
}

export function AppShell({ children }: AppShellProps): ReactElement {
  const pathname: string = usePathname();
  const router = useRouter();
  const { status, user, logout } = useAuth();
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState<boolean>(false);
  const [isSigningOut, setIsSigningOut] = useState<boolean>(false);

  const isAuthenticated: boolean = status === "authenticated" && user !== null;

  const handleLogout = useCallback(async (): Promise<void> => {
    setIsSigningOut(true);
    try {
      await logout();
      setIsMobileMenuOpen(false);
      router.push("/login");
    } catch {
      // Auth state remains intact if logout fails due to a transient error.
    } finally {
      setIsSigningOut(false);
    }
  }, [logout, router]);

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      {/* Desktop Sidebar */}
      <aside
        aria-label="Primary navigation"
        className="hidden w-64 shrink-0 flex-col border-r border-neutral-200 bg-white md:flex dark:border-neutral-800 dark:bg-neutral-900"
      >
        <div className="flex h-16 items-center border-b border-neutral-200 px-6 dark:border-neutral-800">
          <Link
            href="/"
            className="text-base font-semibold tracking-tight text-neutral-900 dark:text-neutral-100"
          >
            AMVENOR
          </Link>
        </div>

        <nav className="flex-1 px-4 py-5">
          <NavigationList
            pathname={pathname}
            isAuthenticated={isAuthenticated}
          />
        </nav>

        <div className="border-t border-neutral-200 px-6 py-4 text-xs text-neutral-500 dark:border-neutral-800 dark:text-neutral-400">
          Personal Financial OS
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Header */}
        <header className="sticky top-0 z-10 border-b border-neutral-200 bg-white/90 backdrop-blur dark:border-neutral-800 dark:bg-neutral-900/90">
          <div className="mx-auto flex h-16 max-w-5xl items-center justify-between gap-3 px-4 sm:px-6 lg:px-8">
            <div className="flex items-center gap-3 md:hidden">
              <button
                type="button"
                onClick={(): void => {
                  setIsMobileMenuOpen((prev: boolean): boolean => !prev);
                }}
                aria-expanded={isMobileMenuOpen}
                aria-controls="mobile-primary-nav"
                aria-label={
                  isMobileMenuOpen
                    ? "Close navigation menu"
                    : "Open navigation menu"
                }
                className="inline-flex items-center justify-center rounded-md border border-neutral-300 p-2 text-neutral-700 hover:bg-neutral-100 dark:border-neutral-700 dark:text-neutral-200 dark:hover:bg-neutral-800"
              >
                {isMobileMenuOpen ? (
                  <svg
                    aria-hidden="true"
                    viewBox="0 0 20 20"
                    fill="currentColor"
                    className="h-4 w-4"
                  >
                    <path d="M6.28 5.22a.75.75 0 0 0-1.06 1.06L8.94 10l-3.72 3.72a.75.75 0 1 0 1.06 1.06L10 11.06l3.72 3.72a.75.75 0 1 0 1.06-1.06L11.06 10l3.72-3.72a.75.75 0 0 0-1.06-1.06L10 8.94 6.28 5.22Z" />
                  </svg>
                ) : (
                  <svg
                    aria-hidden="true"
                    viewBox="0 0 20 20"
                    fill="currentColor"
                    className="h-4 w-4"
                  >
                    <path
                      fillRule="evenodd"
                      d="M2 4.75A.75.75 0 0 1 2.75 4h14.5a.75.75 0 0 1 0 1.5H2.75A.75.75 0 0 1 2 4.75ZM2 10a.75.75 0 0 1 .75-.75h14.5a.75.75 0 0 1 0 1.5H2.75A.75.75 0 0 1 2 10Zm0 5.25a.75.75 0 0 1 .75-.75h14.5a.75.75 0 0 1 0 1.5H2.75a.75.75 0 0 1-.75-.75Z"
                      clipRule="evenodd"
                    />
                  </svg>
                )}
              </button>
              <Link
                href="/"
                className="text-base font-semibold tracking-tight text-neutral-900 dark:text-neutral-100"
              >
                AMVENOR
              </Link>
            </div>

            <p className="hidden text-xs text-neutral-500 md:block dark:text-neutral-400">
              Your entire financial life, beautifully organized.
            </p>

            <div className="flex items-center gap-2">
              {isAuthenticated && user !== null && (
                <>
                  <Link
                    href={
                      user.onboarding_completed ? "/profile" : "/onboarding"
                    }
                    className="hidden items-center gap-2 rounded-md px-2.5 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-100 sm:inline-flex dark:text-neutral-200 dark:hover:bg-neutral-800"
                  >
                    <span className="max-w-36 truncate">
                      {user.display_name ?? user.email}
                    </span>
                    {user.base_currency !== null && (
                      <span className="rounded bg-neutral-200/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-neutral-800 dark:bg-neutral-800 dark:text-neutral-200">
                        {user.base_currency}
                      </span>
                    )}
                  </Link>
                  <button
                    type="button"
                    onClick={(): void => {
                      void handleLogout();
                    }}
                    disabled={isSigningOut}
                    className="rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-xs font-medium text-neutral-800 transition-colors hover:bg-neutral-100 disabled:cursor-not-allowed disabled:opacity-50 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
                  >
                    {isSigningOut ? "Signing out..." : "Sign out"}
                  </button>
                </>
              )}

              {status === "unauthenticated" && (
                <>
                  <Link
                    href="/login"
                    className="rounded-md px-2.5 py-1.5 text-xs font-medium text-neutral-700 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-neutral-800"
                  >
                    Sign in
                  </Link>
                  <Link
                    href="/register"
                    className="rounded-md bg-neutral-900 px-2.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-neutral-800 dark:bg-neutral-100 dark:text-neutral-900 dark:hover:bg-neutral-200"
                  >
                    Create account
                  </Link>
                </>
              )}

              <ThemeToggle />
            </div>
          </div>

          {/* Mobile Navigation Drawer */}
          {isMobileMenuOpen && (
            <nav
              id="mobile-primary-nav"
              aria-label="Mobile navigation"
              className="border-t border-neutral-200 bg-white px-4 py-3 md:hidden dark:border-neutral-800 dark:bg-neutral-900"
            >
              <NavigationList
                pathname={pathname}
                isAuthenticated={isAuthenticated}
                onNavigate={(): void => {
                  setIsMobileMenuOpen(false);
                }}
              />
            </nav>
          )}
        </header>

        {/* Page Content */}
        <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
