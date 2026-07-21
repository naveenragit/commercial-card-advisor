// Frontend-only linking for the product-information search bubble.
//
// The product-search tool result is human-readable text (one "• {name} — …"
// line per catalog hit) and does not carry product identifiers. Every seeded
// catalog productId is a deterministic slug of the product name, so we derive
// the id from the displayed name to build a link to the product details page.

/** Derive the catalog productId from a product display name. */
export function productIdFromName(name: string): string {
  return name
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

/**
 * Extract the product names listed in a `midmarket_card_products_search`
 * tool result. Lines look like "• Vantage Virtual Pay — virtual cards; …";
 * the name is the text before the em-dash separator.
 */
export function parseSearchedProductNames(result: string | null): string[] {
  if (!result) return [];
  const names: string[] = [];
  const seen = new Set<string>();
  for (const rawLine of result.split("\n")) {
    const line = rawLine.trim();
    if (!line.startsWith("•")) continue;
    const body = line.replace(/^•\s*/, "");
    const name = body.split(" — ")[0].trim();
    if (name && !seen.has(name)) {
      seen.add(name);
      names.push(name);
    }
  }
  return names;
}
