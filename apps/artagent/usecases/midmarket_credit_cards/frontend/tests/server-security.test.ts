import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import test from "node:test";

import {
  createCsrfToken,
  isExactOrigin,
  issueProxyAssertion,
  parseCookie,
  parseEasyAuthPrincipal,
  validateCsrfToken,
} from "../server/security.ts";

const signingKey = "phase-zero-test-signing-key-32-bytes-minimum";

function easyAuthHeader(tenantId = "tenant-a", subject = "user-a"): string {
  return Buffer.from(JSON.stringify({
    claims: [
      { typ: "tid", val: tenantId },
      { typ: "oid", val: subject },
    ],
  })).toString("base64");
}

test("EasyAuth parsing requires bounded tenant and subject claims", () => {
  assert.deepEqual(parseEasyAuthPrincipal(easyAuthHeader()), {
    tenantId: "tenant-a",
    subject: "user-a",
  });
  assert.throws(() => parseEasyAuthPrincipal(undefined), /Authentication is required/);
  assert.throws(
    () => parseEasyAuthPrincipal(Buffer.from(JSON.stringify({ claims: [] })).toString("base64")),
    /Authentication is required/,
  );
});

test("proxy assertion is canonical, owner-bound, audience-bound, and short-lived", () => {
  const assertion = issueProxyAssertion(
    { tenantId: "tenant-a", subject: "user-a" },
    signingKey,
    1_700_000_000,
  );
  const [header, payload, signature] = assertion.split(".");
  assert.ok(header && payload && signature);
  assert.deepEqual(JSON.parse(Buffer.from(header, "base64url").toString("utf8")), {
    algorithm: "HS256",
    type: "MMP",
    version: 1,
  });
  const claims = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
  assert.equal(claims.aud, "midmarket-cards-backend");
  assert.equal(claims.tid, "tenant-a");
  assert.equal(claims.oid, "user-a");
  assert.equal(claims.exp - claims.iat, 30);
  assert.match(claims.nonce, /^[0-9a-f]{32}$/);
  const expected = createHmac("sha256", signingKey)
    .update(`${header}.${payload}`, "ascii")
    .digest("base64url");
  assert.equal(signature, expected);
});

test("CSRF and Origin checks fail closed", () => {
  const token = createCsrfToken();
  assert.equal(parseCookie(`other=x; mmcards-csrf=${token}`, "mmcards-csrf"), token);
  assert.equal(validateCsrfToken(token, token), true);
  assert.equal(validateCsrfToken(token, `${token}x`), false);
  assert.equal(validateCsrfToken(undefined, token), false);
  assert.equal(isExactOrigin("https://cards.example.test", "https://cards.example.test/"), true);
  assert.equal(isExactOrigin("https://attacker.example.test", "https://cards.example.test"), false);
  assert.equal(isExactOrigin(undefined, "https://cards.example.test"), false);
});