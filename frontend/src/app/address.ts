/**
 * What stands behind the question mark of an address. Filters, sorting and pages live there, so
 * that a list can be sent as a link and the back button works. The text is kept readable:
 * ?q=1102&tag=drives&tag=new instead of encoded JSON.
 */
export type Search = Record<string, unknown>;

export function parseSearch(text: string): Search {
  const found: Record<string, string | string[]> = {};
  for (const [name, value] of new URLSearchParams(text)) {
    const before = found[name];
    if (before === undefined) found[name] = value;
    else found[name] = Array.isArray(before) ? [...before, value] : [before, value];
  }
  return found;
}

export function stringifySearch(search: Search): string {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(search)) {
    for (const one of Array.isArray(value) ? value : [value]) {
      if (one === undefined || one === null || one === "") continue;
      params.append(name, String(one));
    }
  }
  const text = params.toString();
  return text && `?${text}`;
}

// What an address can contain is checked before a page sees it. Nonsense is left out.

export function text(value: unknown): string | undefined {
  const one = Array.isArray(value) ? value[0] : value;
  return typeof one === "string" && one ? one : undefined;
}

export function texts(value: unknown): string[] | undefined {
  const all = (Array.isArray(value) ? value : [value]).filter(
    (one): one is string => typeof one === "string" && one !== "",
  );
  return all.length > 0 ? all : undefined;
}

export function whole(value: unknown, least = 1): number | undefined {
  const number = typeof value === "number" ? value : Number(text(value));
  return Number.isInteger(number) && number >= least ? number : undefined;
}

/** The first page needs no number in the address. */
export function page(value: unknown): number | undefined {
  return whole(value, 2);
}

export function yes(value: unknown): true | undefined {
  return value === true || text(value) === "true" ? true : undefined;
}

/** For questions where "no" is not the same as "never mind". */
export function yesOrNo(value: unknown): boolean | undefined {
  if (value === false || text(value) === "false") return false;
  return yes(value);
}

export function oneOf<Value extends string>(
  value: unknown,
  allowed: Record<Value, unknown>,
): Value | undefined {
  const one = text(value);
  return one !== undefined && Object.hasOwn(allowed, one) ? (one as Value) : undefined;
}

export function someOf<Value extends string>(
  value: unknown,
  allowed: Record<Value, unknown>,
): Value[] | undefined {
  const all = texts(value)?.filter((one): one is Value => Object.hasOwn(allowed, one));
  return all?.length ? all : undefined;
}
