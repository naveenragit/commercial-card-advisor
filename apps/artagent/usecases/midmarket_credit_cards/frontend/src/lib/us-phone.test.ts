import { describe, expect, it } from "vitest";

import { formatUsPhone, isValidUsPhone, toE164Us, usPhoneDigits } from "./us-phone";

describe("usPhoneDigits", () => {
  it("keeps at most 10 significant digits", () => {
    expect(usPhoneDigits("(303) 555-0123")).toBe("3035550123");
    expect(usPhoneDigits("303555012345")).toBe("3035550123");
  });

  it("drops a leading country-code 1", () => {
    expect(usPhoneDigits("+1 303 555 0123")).toBe("3035550123");
    expect(usPhoneDigits("13035550123")).toBe("3035550123");
  });
});

describe("formatUsPhone", () => {
  it("formats progressively as digits are entered", () => {
    expect(formatUsPhone("30")).toBe("30");
    expect(formatUsPhone("303")).toBe("303");
    expect(formatUsPhone("303555")).toBe("(303) 555");
    expect(formatUsPhone("3035550123")).toBe("(303) 555-0123");
  });

  it("normalizes an already formatted or +1-prefixed value", () => {
    expect(formatUsPhone("+13035550123")).toBe("(303) 555-0123");
  });
});

describe("isValidUsPhone", () => {
  it("accepts a valid NANP number", () => {
    expect(isValidUsPhone("(303) 555-0123")).toBe(true);
    expect(isValidUsPhone("3035550123")).toBe(true);
  });

  it("rejects short, long, or invalid leading digits", () => {
    expect(isValidUsPhone("303555012")).toBe(false); // 9 digits
    expect(isValidUsPhone("1035550123")).toBe(false); // area code starts with 1
    expect(isValidUsPhone("3031550123")).toBe(false); // exchange starts with 1
    expect(isValidUsPhone("")).toBe(false);
  });
});

describe("toE164Us", () => {
  it("prepends +1 to the 10 significant digits", () => {
    expect(toE164Us("(303) 555-0123")).toBe("+13035550123");
    expect(toE164Us("+1 303 555 0123")).toBe("+13035550123");
  });
});
