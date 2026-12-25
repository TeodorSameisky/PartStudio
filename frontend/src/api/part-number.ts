/**
 * A part number as one piece of an address: 10k/1% becomes 10k~2F1~25. Letters, digits and
 * - . _ stay, all other bytes become ~ and two hexadecimal digits. The usual % does not work
 * here, because web servers on the way read or refuse %2F and %25.
 *
 * The backend writes the same (interfaces/links.py). It must never change, because people store
 * the addresses of parts in EDA libraries.
 */
export function inAddress(kpn: string): string {
  return encodeURIComponent(kpn)
    .replace(/[!'()*~]/g, (one) => `%${one.charCodeAt(0).toString(16).toUpperCase()}`)
    .replaceAll("%", "~");
}

/** The part number in such an address, also if someone wrote it there as it is. */
export function fromAddress(text: string): string {
  return text.replace(/(?:~[0-9A-Fa-f]{2})+/g, (found) => {
    try {
      return decodeURIComponent(found.replaceAll("~", "%"));
    } catch {
      return found;
    }
  });
}
