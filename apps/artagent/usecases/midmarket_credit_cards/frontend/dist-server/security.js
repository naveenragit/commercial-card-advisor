import { createHmac, randomBytes, timingSafeEqual, } from "node:crypto";
export const PROXY_ASSERTION_HEADER = "x-midmarket-cards-principal";
const TOKEN_HEADER = Object.freeze({ algorithm: "HS256", type: "MMP", version: 1 });
const TENANT_CLAIMS = new Set([
    "tid",
    "http://schemas.microsoft.com/identity/claims/tenantid",
]);
const SUBJECT_CLAIMS = new Set([
    "oid",
    "sub",
    "http://schemas.microsoft.com/identity/claims/objectidentifier",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier",
]);
function encode(value) {
    return Buffer.from(value).toString("base64url");
}
function encodeJson(value) {
    const ordered = Object.fromEntries(Object.entries(value).sort(([left], [right]) => left.localeCompare(right)));
    return encode(JSON.stringify(ordered));
}
export function parseEasyAuthPrincipal(encoded) {
    if (!encoded || encoded.length > 16_384) {
        throw new Error("Authentication is required");
    }
    let identity;
    try {
        identity = JSON.parse(Buffer.from(encoded, "base64").toString("utf8"));
    }
    catch {
        throw new Error("Authentication is required");
    }
    if (!identity || typeof identity !== "object" || Array.isArray(identity)) {
        throw new Error("Authentication is required");
    }
    const claims = identity.claims;
    if (!Array.isArray(claims)) {
        throw new Error("Authentication is required");
    }
    let tenantId;
    let subject;
    for (const claim of claims) {
        if (!claim || typeof claim !== "object" || Array.isArray(claim)) {
            continue;
        }
        const { typ, val } = claim;
        if (typeof typ !== "string" || typeof val !== "string" || !val.trim()) {
            continue;
        }
        if (TENANT_CLAIMS.has(typ)) {
            tenantId = val;
        }
        else if (SUBJECT_CLAIMS.has(typ)) {
            subject = val;
        }
    }
    if (!tenantId || !subject || tenantId.length > 256 || subject.length > 256) {
        throw new Error("Authentication is required");
    }
    return { tenantId, subject };
}
export function issueProxyAssertion(principal, signingKey, nowSeconds = Math.floor(Date.now() / 1000)) {
    if (Buffer.byteLength(signingKey, "utf8") < 32) {
        throw new Error("Proxy assertion signing key must be at least 32 bytes");
    }
    const header = encodeJson(TOKEN_HEADER);
    const payload = encodeJson({
        aud: "midmarket-cards-backend",
        exp: nowSeconds + 30,
        iat: nowSeconds,
        nonce: randomBytes(16).toString("hex"),
        oid: principal.subject,
        tid: principal.tenantId,
    });
    const signed = `${header}.${payload}`;
    const signature = createHmac("sha256", signingKey).update(signed, "ascii").digest();
    return `${signed}.${encode(signature)}`;
}
export function createCsrfToken() {
    return randomBytes(32).toString("base64url");
}
export function validateCsrfToken(cookieToken, headerToken) {
    if (!cookieToken || !headerToken || cookieToken.length !== headerToken.length) {
        return false;
    }
    return timingSafeEqual(Buffer.from(cookieToken), Buffer.from(headerToken));
}
export function parseCookie(cookieHeader, name) {
    if (!cookieHeader) {
        return undefined;
    }
    for (const pair of cookieHeader.split(";")) {
        const separator = pair.indexOf("=");
        if (separator < 0) {
            continue;
        }
        const key = pair.slice(0, separator).trim();
        if (key === name) {
            return pair.slice(separator + 1).trim();
        }
    }
    return undefined;
}
export function isExactOrigin(origin, expectedOrigin) {
    return origin?.replace(/\/$/, "") === expectedOrigin.replace(/\/$/, "");
}
