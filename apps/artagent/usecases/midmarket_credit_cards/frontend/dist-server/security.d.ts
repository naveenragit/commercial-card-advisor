export declare const PROXY_ASSERTION_HEADER = "x-midmarket-cards-principal";
export type Principal = Readonly<{
    tenantId: string;
    subject: string;
}>;
export declare function parseEasyAuthPrincipal(encoded: string | undefined): Principal;
export declare function issueProxyAssertion(principal: Principal, signingKey: string, nowSeconds?: number): string;
export declare function createCsrfToken(): string;
export declare function validateCsrfToken(cookieToken: string | undefined, headerToken: string | undefined): boolean;
export declare function parseCookie(cookieHeader: string | undefined, name: string): string | undefined;
export declare function isExactOrigin(origin: string | undefined, expectedOrigin: string): boolean;
