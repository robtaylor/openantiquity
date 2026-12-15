import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useDialogSave } from "./dialogSave.js";

describe("a dialog's save", () => {
  it("comes back, with the button working again and the dialog open, when sending throws", async () => {
    const onClose = vi.fn();
    const refused = vi.fn();
    const { result } = renderHook(() => useDialogSave(onClose, refused));
    await act(() => result.current.save(() => Promise.reject(new Error("The cache couldn't be cancelled."))));
    expect(result.current.saving).toBe(false);
    expect(onClose).not.toHaveBeenCalled();
    expect(refused).toHaveBeenCalledWith("The cache couldn't be cancelled.");
    // It can be pressed again, and this time it saves.
    await act(() => result.current.save(() => Promise.resolve({ id: 1 })));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
