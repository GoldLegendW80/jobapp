import type { ReactNode } from "react";

import { Brand } from "@/components/blocks/brand";
import { FitPanel } from "@/components/blocks/fit-panel";
import { Page } from "@/components/blocks/page";
import { PanelFrame } from "@/components/blocks/panel-frame";
import { PillNav, PillNavLink } from "@/components/blocks/pill-nav";
import { APP_NAME, useTitle } from "@/hooks/use-title";

import { useNoindex } from "@/features/public/hooks/use-noindex";

const links = [
  { to: "/", label: "Home", end: true },
  { to: "/privacy", label: "Privacy", end: false },
  { to: "/terms", label: "Terms", end: false },
  { to: "/login", label: "Sign in", end: false },
] as const;

/**
 * Frame of the public pages (home, privacy, terms), in the panel of the new look: the app name
 * and one navigation that links all of them and the sign in page, then one readable column. It
 * reads no session and calls no api, so the pages answer with the api down, and it asks search
 * engines not to index them.
 */
export function PublicLayout({
  title,
  children,
}: {
  /** The tab title; empty for the home page. */
  title: string;
  children: ReactNode;
}) {
  useTitle(title);
  useNoindex();
  return (
    <PanelFrame>
      <header>
        <div className="flex min-h-16 flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-2.5 sm:px-5 sm:pt-4 lg:px-7">
          <Brand to="/" className="bg-transparent pl-0" />
          <PillNav label="Public pages">
            {links.map((link) => (
              <PillNavLink key={link.to} to={link.to} end={link.end}>
                {link.label}
              </PillNavLink>
            ))}
          </PillNav>
        </div>
      </header>
      <main className="flex-1 px-4 py-6 sm:px-5 sm:pb-10 lg:px-7 fit:flex fit:min-h-0 fit:flex-col">
        <Page fill>
          {/* The header and its links stay in view; a long page scrolls here, never the panel. */}
          <FitPanel
            label={title || APP_NAME}
            className="flex w-full max-w-2xl flex-col gap-6 sm:gap-8"
            plainClassName="flex w-full max-w-2xl flex-col gap-6 sm:gap-8"
          >
            {children}
          </FitPanel>
        </Page>
      </main>
    </PanelFrame>
  );
}

/** One titled block of a public page. */
export function Section({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <h2 id={id} className="text-lg font-medium tracking-tight">
        {title}
      </h2>
      {children}
    </section>
  );
}
