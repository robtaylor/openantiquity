import { ExternalLink } from "lucide-react";
import { safeHref } from "../../map/safeHref.js";
import "./OutLink.css";

/**
 * A link to another site, which opens in another tab and says so: with an
 * icon, and to a screen reader in words. Just its words when the address
 * isn't a web address.
 */
export function OutLink({ address, children }: { address: string; children: string }) {
  const href = safeHref(address);
  if (!href) return <>{children}</>;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
      <ExternalLink size={12} aria-hidden className="fc-about__external" />
      <span className="fc-visually-hidden"> (opens in a new tab)</span>
    </a>
  );
}
