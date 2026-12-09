import { ArrowLeft, ArrowRight } from "lucide-react";

import { AdvancedSection } from "@/components/blocks/advanced-section";
import { TitledCard } from "@/components/blocks/titled-card";
import { Kbd } from "@/components/ui/kbd";
import { WORDING } from "@/lib/wording";

import type { DeckFilters } from "@/features/opportunities/api/opportunities-api";
import { DeckFilterRow } from "./filter-row";

/**
 * Beside the deck on a wide screen, under it on a phone, after Why it fits: the deck's keys (to a
 * precise pointer only) and its filters under Advanced.
 */
export function DeckRail({
  keys,
  filters,
  sources,
  onFiltersChange,
}: {
  keys: boolean;
  filters: DeckFilters;
  sources: readonly string[];
  onFiltersChange: (filters: DeckFilters) => void;
}) {
  return (
    <TitledCard
      title={WORDING.yourDeck}
      description="The keys, and filters to narrow the deck."
    >
      <div className="flex flex-col gap-4">
        {keys ? (
          <p
            data-testid="deck-keys"
            className="text-sm leading-7 text-muted-foreground"
          >
            Keys:{" "}
            <Kbd>
              <ArrowLeft aria-hidden="true" />
              <span className="sr-only">left arrow</span>
            </Kbd>{" "}
            to pass,{" "}
            <Kbd>
              <ArrowRight aria-hidden="true" />
              <span className="sr-only">right arrow</span>
            </Kbd>{" "}
            to like, <Kbd>U</Kbd> to undo the last one.
          </p>
        ) : null}
        <AdvancedSection pageKey="discover">
          <DeckFilterRow
            filters={filters}
            sources={sources}
            onChange={onFiltersChange}
          />
        </AdvancedSection>
      </div>
    </TitledCard>
  );
}
