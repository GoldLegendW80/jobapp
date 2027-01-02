import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

// Where the control lands is measured in Chromium, by web/e2e/screen-fit-insets.spec.ts.
test("a question still tells its caller where the focus goes", () => {
  const onFocus = vi.fn((event: React.FocusEvent) => event.target);
  render(
    <AlertDialog open>
      <AlertDialogContent onFocus={onFocus}>
        <AlertDialogTitle>Send it?</AlertDialogTitle>
        <AlertDialogDescription>To Example Robotics.</AlertDialogDescription>
        <input aria-label="Note" />
        <AlertDialogFooter>
          <AlertDialogCancel>Not yet</AlertDialogCancel>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>,
  );
  onFocus.mockClear();
  const note = screen.getByRole("textbox", { name: "Note" });
  note.focus();
  expect(onFocus).toHaveBeenCalledOnce();
  expect(onFocus.mock.results[0]?.value).toBe(note);
});
