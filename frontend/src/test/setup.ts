import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import { queryClient } from "@/api";

// The router asks for it, but the imitated browser cannot scroll.
window.scrollTo = () => {};
// Nor can it show a file that was not uploaded yet.
URL.createObjectURL = () => "blob:file";
URL.revokeObjectURL = () => {};

afterEach(() => {
  cleanup();
  queryClient.clear();
});
