import { describe, expect, it } from "vitest";

import { parseSearchedProductNames, productIdFromName } from "./product-links";

describe("productIdFromName", () => {
  // Every seeded catalog name must slugify to its real productId.
  it.each([
    ["Summit Corporate Rewards", "summit_corporate_rewards"],
    ["Vantage Virtual Pay", "vantage_virtual_pay"],
    ["Atlas Multi-Entity Control", "atlas_multi_entity_control"],
    ["Table & Vine Dining Rewards", "table_vine_dining_rewards"],
    ["Compass Lodging & Transit", "compass_lodging_transit"],
    ["Essential No-Fee Business", "essential_no_fee_business"],
    ["Civic Events & Hospitality", "civic_events_hospitality"],
    ["GreenRoute Fleet Rewards", "greenroute_fleet_rewards"],
  ])("maps %s to %s", (name, expected) => {
    expect(productIdFromName(name)).toBe(expected);
  });
});

describe("parseSearchedProductNames", () => {
  it("extracts product names from a search bubble result", () => {
    const result = [
      "Found 3 product(s) in the catalog:",
      "• Vantage Virtual Pay — virtual cards; single-use virtual cards",
      "• Foundry Purchasing Control — purchasing; three-way purchase-order matching",
      "• Borderless Commerce — cashback; multi-currency statements",
    ].join("\n");
    expect(parseSearchedProductNames(result)).toEqual([
      "Vantage Virtual Pay",
      "Foundry Purchasing Control",
      "Borderless Commerce",
    ]);
  });

  it("handles a name-only line with no category separator", () => {
    expect(parseSearchedProductNames("• Cedar Cashback")).toEqual(["Cedar Cashback"]);
  });

  it("returns an empty list for null or empty results", () => {
    expect(parseSearchedProductNames(null)).toEqual([]);
    expect(parseSearchedProductNames("No matching products were found in the catalog.")).toEqual([]);
  });

  it("de-duplicates repeated names", () => {
    const result = "• Cedar Cashback — cashback\n• Cedar Cashback — cashback";
    expect(parseSearchedProductNames(result)).toEqual(["Cedar Cashback"]);
  });
});
