import { Heart, Undo2, X } from "lucide-react";
import { useId } from "react";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { WORDING } from "@/lib/wording";
import { cn } from "@/lib/utils";

const ROUND =
  "rounded-full transition-[transform,box-shadow,background-color] duration-150 ease-out active:scale-90 motion-reduce:transition-none motion-reduce:active:scale-100";
const NAME = "cursor-pointer text-[15px] leading-5 font-semibold";

/**
 * Pass, Undo last and Like under the deck, within a thumb's reach, Pass and Like the largest, each
 * named under it (a tap on the name acts too). Pass and Like show only with a card to swipe; Undo
 * last stays while there is a swipe to undo. While a swipe is under way all three wait; a refused
 * Like keeps Like off.
 */
export function DeckControls({
  hasCard,
  canUndo,
  busy,
  likeRefused,
  onPass,
  onLike,
  onUndo,
}: {
  hasCard: boolean;
  canUndo: boolean;
  busy: boolean;
  likeRefused: boolean;
  onPass: () => void;
  onLike: () => void;
  onUndo: () => void;
}) {
  const passId = useId();
  const likeId = useId();
  const undoId = useId();
  return (
    <div
      data-testid="deck-controls"
      className="flex items-start justify-center gap-8 sm:gap-10"
    >
      {hasCard ? (
        <div className="flex flex-col items-center gap-1.5">
          <Button
            id={passId}
            variant="outline"
            className={cn(
              ROUND,
              "size-[4.5rem] border bg-card text-destructive shadow-sm hover:bg-secondary hover:text-destructive sm:size-20",
            )}
            aria-label={WORDING.pass}
            aria-keyshortcuts="ArrowLeft"
            disabled={busy}
            onClick={onPass}
          >
            <X aria-hidden="true" className="size-9" strokeWidth={2.5} />
          </Button>
          <Label htmlFor={passId} className={NAME}>
            {WORDING.pass}
          </Label>
        </div>
      ) : null}
      <div className="flex flex-col items-center gap-1.5 pt-3 sm:pt-4">
        <Button
          id={undoId}
          variant="outline"
          className={cn(
            ROUND,
            "size-12 border-0 bg-secondary text-secondary-foreground hover:bg-secondary/80",
          )}
          aria-label={WORDING.undoLast}
          aria-keyshortcuts="U"
          disabled={!canUndo || busy}
          onClick={onUndo}
        >
          <Undo2 aria-hidden="true" className="size-5" />
        </Button>
        <Label
          htmlFor={undoId}
          className={cn(NAME, "text-xs font-normal text-muted-foreground")}
        >
          {WORDING.undoLast}
        </Label>
      </div>
      {hasCard ? (
        <div className="flex flex-col items-center gap-1.5">
          <Button
            id={likeId}
            className={cn(
              ROUND,
              "size-[4.5rem] bg-brand text-brand-foreground shadow-md shadow-brand/30 hover:bg-brand/90 hover:shadow-lg hover:shadow-brand/40 sm:size-20",
            )}
            aria-label={WORDING.like}
            aria-keyshortcuts="ArrowRight"
            disabled={busy || likeRefused}
            onClick={onLike}
          >
            {busy ? (
              <Spinner aria-hidden="true" role={undefined} className="size-7" />
            ) : (
              <Heart aria-hidden="true" className="size-9 fill-current" />
            )}
          </Button>
          <Label htmlFor={likeId} className={NAME}>
            {WORDING.like}
          </Label>
        </div>
      ) : null}
    </div>
  );
}
