import { useState } from "react";

const STORAGE_PREFIX = "capri.sidebar.open.";

function read(key: string) {
  try {
    return localStorage.getItem(STORAGE_PREFIX + key) !== "false";
  } catch {
    return true;
  }
}

/** Whether a sidebar section is open, kept across reloads and the narrow menu's drawer. */
export function useSectionOpen(key: string) {
  const [open, setOpenState] = useState(() => read(key));

  function setOpen(value: boolean) {
    setOpenState(value);
    try {
      localStorage.setItem(STORAGE_PREFIX + key, String(value));
    } catch {
      // Private browsing can refuse storage; the section still opens and closes
    }
  }

  return [open, setOpen] as const;
}
