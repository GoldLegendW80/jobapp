import { ArrowRight, ListChecks } from "lucide-react";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import {
  Item,
  ItemActions,
  ItemContent,
  ItemDescription,
  ItemMedia,
  ItemTitle,
} from "@/components/ui/item";

import { useOnboarding } from "@/features/onboarding/api/use-onboarding";
import { WELCOME } from "@/features/onboarding/helpers/setup";

// The route guard that sends a person to the wizard is features/onboarding's RequireSetup.
export { WELCOME };

/**
 * The home page's "Finish setting up" while the wizard is not finished and steps are left. On a
 * window that fits the screen it is one row, so the page under it keeps its height.
 */
export function FinishSetupCard() {
  const state = useOnboarding();
  if (!state.data?.show_card) return null;
  return (
    <Item asChild className="gap-4 rounded-xl bg-card p-4 sm:px-6 fit:py-1.5">
      <section aria-labelledby="finish-setup">
        <ItemMedia variant="icon">
          <ListChecks aria-hidden="true" />
        </ItemMedia>
        <ItemContent className="min-w-0 fit:flex-row fit:items-baseline fit:gap-3">
          <ItemTitle className="text-base font-medium">
            <h2 id="finish-setup">Finish setting up</h2>
          </ItemTitle>
          <ItemDescription>
            A few answers about what you look for, and the app finds postings
            that fit.
          </ItemDescription>
        </ItemContent>
        <ItemActions>
          <Button asChild>
            <Link to={WELCOME}>
              Continue setup
              <ArrowRight aria-hidden="true" />
            </Link>
          </Button>
        </ItemActions>
      </section>
    </Item>
  );
}
