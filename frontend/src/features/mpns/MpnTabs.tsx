import { Link } from "@tanstack/react-router";

/** MPNs and the companies that make them belong together. */
export function MpnTabs() {
  return (
    <>
      <Link to="/mpns" activeOptions={{ includeSearch: false }}>
        MPNs
      </Link>
      <Link to="/manufacturers" activeOptions={{ includeSearch: false }}>
        Manufacturers
      </Link>
    </>
  );
}
