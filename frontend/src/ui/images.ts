/** Images that somebody has chosen but not sent yet. */
import { useEffect, useState } from "react";

/** What the server can read. */
export const imageTypes: readonly string[] = ["image/jpeg", "image/png", "image/webp"];

/** The same for the "accept" of a field. */
export const IMAGES = imageTypes.join(",");

/** The files in the clipboard, unless somebody copied words. */
export function pastedFiles(data: DataTransfer): File[] {
  // Excel and Word add a picture of the text that was copied. The text is what is wanted then.
  const words = data.types.includes("text/plain") && data.types.includes("text/html");
  return words ? [] : [...data.files];
}

/** An address to show the file with. The browser keeps the file until the end. */
export function useAddress(file: File): string | undefined {
  const [address, setAddress] = useState<string>();
  useEffect(() => {
    const made = URL.createObjectURL(file);
    setAddress(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);
  return address;
}
