import express from "express";
import { existsSync } from "node:fs";
import { connect as connectTcp } from "node:net";
import { resolve } from "node:path";
import { connect as connectTls } from "node:tls";
import { fileURLToPath } from "node:url";
import { z } from "zod";
import { PROXY_ASSERTION_HEADER, createCsrfToken, isExactOrigin, issueProxyAssertion, parseCookie, parseEasyAuthPrincipal, validateCsrfToken, } from "./security.js";
const configSchema = z.object({
    PORT: z.coerce.number().int().min(1).max(65535).default(3000),
    BACKEND_ORIGIN: z.string().url().refine((value) => new URL(value).pathname === "/"),
    FRONTEND_ORIGIN: z.string().url().refine((value) => new URL(value).pathname === "/"),
    MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY: z.string().min(32),
    MIDMARKET_CARDS_POC_IDENTITY_ENABLED: z.enum(["true", "false"]).default("false"),
});
const config = configSchema.parse(process.env);
const app = express();
app.set("trust proxy", 1);
app.use(express.json({ limit: "64kb", strict: true }));
const serverDirectory = fileURLToPath(new URL(".", import.meta.url));
const clientDirectory = resolve(serverDirectory, "../dist");
const backend = new URL(config.BACKEND_ORIGIN);
const csrfCookie = "mmcards-csrf";
const demoLogPrefix = "[Midmarket Cards Demo]";
function principalFromHeader(encoded) {
    if (config.MIDMARKET_CARDS_POC_IDENTITY_ENABLED === "true"
        && !encoded) {
        return { tenantId: "tenant_demo", subject: "phone_poc_presenter" };
    }
    return parseEasyAuthPrincipal(encoded);
}
function authenticatedPrincipal(request) {
    return principalFromHeader(request.header("x-ms-client-principal"));
}
function proxyHeaders(request) {
    const principal = authenticatedPrincipal(request);
    const headers = new Headers();
    for (const [name, value] of Object.entries(request.headers)) {
        const normalized = name.toLowerCase();
        if (value === undefined
            || normalized === "host"
            || normalized === "content-length"
            || normalized === "authorization"
            || normalized === "cookie"
            || normalized === "x-csrf-token"
            || normalized.startsWith("x-ms-client-")
            || normalized === PROXY_ASSERTION_HEADER) {
            continue;
        }
        headers.set(name, Array.isArray(value) ? value.join(",") : value);
    }
    headers.set("origin", config.FRONTEND_ORIGIN.replace(/\/$/, ""));
    headers.set(PROXY_ASSERTION_HEADER, issueProxyAssertion(principal, config.MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY));
    headers.set("x-correlation-id", request.header("x-correlation-id") ?? crypto.randomUUID());
    return headers;
}
function requireCsrf(request, response) {
    const valid = validateCsrfToken(parseCookie(request.header("cookie"), csrfCookie), request.header("x-csrf-token"));
    if (!valid) {
        response.status(403).json({ code: "csrf_failed", message: "Request validation failed" });
    }
    return valid;
}
app.disable("x-powered-by");
app.get("/healthz", (_request, response) => {
    response.status(200).json({ status: "ok" });
});
app.get("/readyz", (_request, response) => {
    response.status(200).json({ status: "ready" });
});
app.all(["/info", "/run", "/connect", "/stop"], (_request, response) => {
    response.status(404).json({ code: "route_not_found", message: "Route not found" });
});
app.get("/api/csrf", (request, response) => {
    try {
        authenticatedPrincipal(request);
        const token = createCsrfToken();
        response.setHeader("Set-Cookie", `${csrfCookie}=${token}; Path=/; Secure; HttpOnly; SameSite=Strict`);
        response.setHeader("Cache-Control", "no-store");
        response.status(200).json({ token });
        console.info(`${demoLogPrefix} CSRF context initialized`);
    }
    catch {
        console.warn(`${demoLogPrefix} CSRF context rejected`);
        response.status(401).json({ code: "authentication_required", message: "Authentication is required" });
    }
});
app.all("/api/backend/*path", async (request, response) => {
    if (request.method !== "GET" && request.method !== "HEAD") {
        if (!isExactOrigin(request.header("origin"), config.FRONTEND_ORIGIN)) {
            response.status(403).json({ code: "origin_failed", message: "Request validation failed" });
            return;
        }
        if (!requireCsrf(request, response))
            return;
    }
    try {
        const targetPath = request.originalUrl.slice("/api/backend".length);
        const upstreamController = new AbortController();
        const acceptsSse = request.header("accept")?.includes("text/event-stream") ?? false;
        const operation = acceptsSse ? "projection-stream" : `${request.method} ${targetPath.split("?")[0]}`;
        console.info(`${demoLogPrefix} proxy request started operation=${operation}`);
        const timeout = acceptsSse
            ? null
            : setTimeout(() => upstreamController.abort(), 30_000);
        timeout?.unref();
        response.on("close", () => upstreamController.abort());
        const upstream = await fetch(new URL(targetPath, backend), {
            method: request.method,
            headers: proxyHeaders(request),
            body: request.method === "GET" || request.method === "HEAD"
                ? undefined
                : JSON.stringify(request.body ?? {}),
            redirect: "manual",
            signal: upstreamController.signal,
        });
        if (timeout)
            clearTimeout(timeout);
        console.info(`${demoLogPrefix} proxy upstream ready operation=${operation} status=${upstream.status}`);
        response.status(upstream.status);
        upstream.headers.forEach((value, name) => {
            if (!new Set(["connection", "content-length", "content-encoding", "transfer-encoding"]).has(name)) {
                response.setHeader(name, value);
            }
        });
        response.setHeader("Cache-Control", upstream.headers.get("cache-control") ?? "no-store");
        if (acceptsSse)
            response.flushHeaders();
        if (!upstream.body) {
            response.end();
            return;
        }
        const reader = upstream.body.getReader();
        response.on("close", () => {
            void reader.cancel().catch(() => undefined);
        });
        while (true) {
            const { done, value } = await reader.read();
            if (done) {
                console.info(`${demoLogPrefix} proxy stream completed operation=${operation}`);
                response.end();
                break;
            }
            if (!response.write(value)) {
                await new Promise((resolveDrain) => response.once("drain", resolveDrain));
            }
        }
    }
    catch (error) {
        console.error(`${demoLogPrefix} proxy request failed error=${error instanceof Error ? error.name : "UnknownError"}`);
        if (!response.headersSent) {
            response.status(502).json({ code: "upstream_unavailable", message: "Service is unavailable" });
        }
        else {
            response.destroy();
        }
    }
});
if (existsSync(clientDirectory)) {
    app.use(express.static(clientDirectory, { index: false }));
    app.get("*path", (request, response, next) => {
        if (request.path === "/api" || request.path.startsWith("/api/")) {
            next();
            return;
        }
        response.sendFile(resolve(clientDirectory, "index.html"));
    });
}
const server = app.listen(config.PORT, () => {
    console.info(`${demoLogPrefix} frontend initialized port=${config.PORT} pocIdentity=${config.MIDMARKET_CARDS_POC_IDENTITY_ENABLED}`);
});
server.on("upgrade", (request, clientSocket, head) => {
    try {
        const requestUrl = new URL(request.url ?? "/", config.FRONTEND_ORIGIN);
        if (requestUrl.pathname !== "/ws/backend/api/v1/browser/conversation"
            || !isExactOrigin(request.headers.origin, config.FRONTEND_ORIGIN)) {
            clientSocket.write("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
            clientSocket.destroy();
            return;
        }
        const principal = principalFromHeader(typeof request.headers["x-ms-client-principal"] === "string"
            ? request.headers["x-ms-client-principal"]
            : undefined);
        const targetPath = `${requestUrl.pathname.slice("/ws/backend".length)}${requestUrl.search}`;
        const port = Number(backend.port || (backend.protocol === "https:" ? 443 : 80));
        const upstream = backend.protocol === "https:"
            ? connectTls({ host: backend.hostname, port, servername: backend.hostname })
            : connectTcp({ host: backend.hostname, port });
        const connectionEvent = backend.protocol === "https:" ? "secureConnect" : "connect";
        upstream.once(connectionEvent, () => {
            const forwardedHeaders = Object.entries(request.headers)
                .filter(([name, value]) => value !== undefined
                && name !== "host"
                && name !== "authorization"
                && name !== "cookie"
                && name !== "x-csrf-token"
                && !name.startsWith("x-ms-client-")
                && name !== PROXY_ASSERTION_HEADER)
                .map(([name, value]) => `${name}: ${Array.isArray(value) ? value.join(",") : value}`);
            forwardedHeaders.push(`host: ${backend.host}`);
            forwardedHeaders.push(`origin: ${config.FRONTEND_ORIGIN.replace(/\/$/, "")}`);
            forwardedHeaders.push(`${PROXY_ASSERTION_HEADER}: ${issueProxyAssertion(principal, config.MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY)}`);
            upstream.write(`GET ${targetPath} HTTP/1.1\r\n${forwardedHeaders.join("\r\n")}\r\n\r\n`);
            if (head.length > 0) {
                upstream.write(head);
            }
            clientSocket.pipe(upstream).pipe(clientSocket);
        });
        upstream.on("error", () => clientSocket.destroy());
        clientSocket.on("error", () => upstream.destroy());
    }
    catch {
        clientSocket.write("HTTP/1.1 401 Unauthorized\r\nConnection: close\r\n\r\n");
        clientSocket.destroy();
    }
});
