import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createServer, type IncomingMessage, type Server } from "node:http";
import { connect } from "node:net";
import type { Duplex } from "node:stream";
import test from "node:test";

const signingKey = "server-proxy-test-signing-key-at-least-32-bytes";

function easyAuthHeader(): string {
  return Buffer.from(JSON.stringify({
    claims: [
      { typ: "tid", val: "tenant-a" },
      { typ: "oid", val: "user-a" },
    ],
  })).toString("base64");
}

async function availablePort(): Promise<number> {
  const server = createServer();
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const port = address.port;
  server.close();
  await once(server, "close");
  return port;
}

async function requestBody(request: IncomingMessage): Promise<string> {
  const chunks: Buffer[] = [];
  for await (const chunk of request) chunks.push(Buffer.from(chunk));
  return Buffer.concat(chunks).toString("utf8");
}

async function rawUpgrade(port: number, path: string, origin: string): Promise<string> {
  return new Promise((resolve, reject) => {
    const socket = connect(port, "127.0.0.1");
    let response = "";
    socket.setTimeout(3_000, () => reject(new Error("Upgrade response timed out")));
    socket.once("error", reject);
    socket.on("data", (chunk) => {
      response += chunk.toString("utf8");
      if (response.includes("\r\n\r\n")) {
        socket.destroy();
        resolve(response);
      }
    });
    socket.once("connect", () => {
      socket.write([
        `GET ${path} HTTP/1.1`,
        `Host: 127.0.0.1:${port}`,
        "Connection: Upgrade",
        "Upgrade: websocket",
        "Sec-WebSocket-Key: dGVzdC13ZWJzb2NrZXQta2V5",
        "Sec-WebSocket-Version: 13",
        `Origin: ${origin}`,
        `x-ms-client-principal: ${easyAuthHeader()}`,
        "x-ms-client-principal-name: hostile@example.test",
        "x-midmarket-cards-principal: hostile",
        "Authorization: Bearer hostile",
        "Cookie: hostile=true",
        "",
        "",
      ].join("\r\n"));
    });
  });
}

async function closeServer(server: Server): Promise<void> {
  server.close();
  await once(server, "close");
}

test("authenticated proxy strips browser identity and preserves SSE and voice boundaries", async () => {
  const backendPort = await availablePort();
  const frontendPort = await availablePort();
  const frontendOrigin = `http://127.0.0.1:${frontendPort}`;
  let upgradeRequest: IncomingMessage | null = null;
  let upgradedSocket: Duplex | null = null;
  let backendRequests = 0;
  const backend = createServer(async (request, response) => {
    backendRequests += 1;
    if (request.url === "/stream-open") {
      response.writeHead(200, { "content-type": "text/event-stream" });
      response.write("event: projection_event\ndata: open\n\n");
      request.on("close", () => response.end());
      return;
    }
    if (request.url === "/stream") {
      response.writeHead(200, { "content-type": "text/event-stream" });
      response.write("event: projection_event\ndata: first\n\n");
      setImmediate(() => response.end("event: projection_event\ndata: second\n\n"));
      return;
    }
    const body = await requestBody(request);
    response.writeHead(200, { "content-type": "application/json" });
    response.end(JSON.stringify({ body, headers: request.headers }));
  });
  backend.on("upgrade", (request, socket) => {
    upgradeRequest = request;
    upgradedSocket = socket;
    socket.on("error", () => undefined);
    socket.write("HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n");
  });
  backend.listen(backendPort, "127.0.0.1");
  await once(backend, "listening");

  const frontend = spawn(process.execPath, ["dist-server/index.js"], {
    cwd: process.cwd(),
    env: {
      ...process.env,
      PORT: String(frontendPort),
      BACKEND_ORIGIN: `http://127.0.0.1:${backendPort}`,
      FRONTEND_ORIGIN: frontendOrigin,
      MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY: signingKey,
      MIDMARKET_CARDS_POC_IDENTITY_ENABLED: "false",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });

  let step = "start frontend";
  try {
    await new Promise<void>((resolve, reject) => {
      frontend.stdout.on("data", (chunk) => {
        if (chunk.toString("utf8").includes("[Midmarket Cards Demo] frontend initialized")) {
          resolve();
        }
      });
      frontend.once("exit", (code) => reject(new Error(`Frontend exited with ${code}`)));
    });

    step = "issue CSRF";
    const csrfResponse = await fetch(`${frontendOrigin}/api/csrf`, {
      headers: { "x-ms-client-principal": easyAuthHeader() },
    });
    assert.equal(csrfResponse.status, 200);
    const csrf = (await csrfResponse.json() as { token: string }).token;
    const cookie = csrfResponse.headers.get("set-cookie");
    assert.ok(cookie);

    step = "reject hostile Origin";
    const beforeRejected = backendRequests;
    const rejectedOrigin = await fetch(`${frontendOrigin}/api/backend/inspect`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        cookie,
        origin: "https://attacker.example.test",
        "x-csrf-token": csrf,
        "x-ms-client-principal": easyAuthHeader(),
      },
      body: "{}",
    });
    assert.equal(rejectedOrigin.status, 403);
    assert.equal(backendRequests, beforeRejected);

    step = "inspect stripped HTTP headers";
    const inspectResponse = await fetch(`${frontendOrigin}/api/backend/inspect`, {
      method: "POST",
      headers: {
        authorization: "Bearer hostile",
        "content-type": "application/json",
        cookie,
        origin: frontendOrigin,
        "x-csrf-token": csrf,
        "x-midmarket-cards-principal": "hostile",
        "x-ms-client-principal": easyAuthHeader(),
        "x-ms-client-principal-name": "hostile@example.test",
      },
      body: JSON.stringify({ safe: true }),
    });
    assert.equal(inspectResponse.status, 200);
    const inspected = await inspectResponse.json() as {
      body: string;
      headers: Record<string, string | undefined>;
    };
    assert.equal(inspected.body, JSON.stringify({ safe: true }));
    assert.equal(inspected.headers.authorization, undefined);
    assert.equal(inspected.headers.cookie, undefined);
    assert.equal(inspected.headers["x-ms-client-principal"], undefined);
    assert.notEqual(inspected.headers["x-midmarket-cards-principal"], "hostile");
    assert.equal(inspected.headers.origin, frontendOrigin);

    step = "stream retained SSE";
    const streamResponse = await fetch(`${frontendOrigin}/api/backend/stream`, {
      method: "POST",
      headers: {
        accept: "text/event-stream",
        "content-type": "application/json",
        cookie,
        origin: frontendOrigin,
        "x-csrf-token": csrf,
        "x-ms-client-principal": easyAuthHeader(),
      },
      body: "{}",
    });
    assert.equal(streamResponse.status, 200);
    assert.match(await streamResponse.text(), /data: first[\s\S]*data: second/);

    step = "cancel retained SSE without crashing proxy";
    const openStreamResponse = await fetch(`${frontendOrigin}/api/backend/stream-open`, {
      method: "POST",
      headers: {
        accept: "text/event-stream",
        "content-type": "application/json",
        cookie,
        origin: frontendOrigin,
        "x-csrf-token": csrf,
        "x-ms-client-principal": easyAuthHeader(),
      },
      body: "{}",
    });
    assert.equal(openStreamResponse.status, 200);
    const openStreamReader = openStreamResponse.body?.getReader();
    assert.ok(openStreamReader);
    assert.equal((await openStreamReader.read()).done, false);
    await openStreamReader.cancel();
    await new Promise<void>((resolve) => setImmediate(resolve));
    assert.equal((await fetch(`${frontendOrigin}/healthz`)).status, 200);

    step = "verify absent execution routes";
    for (const route of ["info", "run", "connect", "stop"]) {
      assert.equal((await fetch(`${frontendOrigin}/${route}`)).status, 404);
    }

    step = "reject unknown WebSocket path";
    const rejectedUpgrade = await rawUpgrade(
      frontendPort,
      "/ws/backend/api/v1/browser/other",
      frontendOrigin,
    );
    assert.match(rejectedUpgrade, /^HTTP\/1\.1 403 Forbidden/);
    step = "accept voice WebSocket path";
    const acceptedUpgrade = await rawUpgrade(
      frontendPort,
      "/ws/backend/api/v1/browser/conversation?session_id=session-a&capability=voice-a",
      frontendOrigin,
    );
    assert.match(acceptedUpgrade, /^HTTP\/1\.1 101 Switching Protocols/);
    const forwardedUpgrade = upgradeRequest as IncomingMessage | null;
    assert.ok(forwardedUpgrade);
    assert.equal(forwardedUpgrade.url, "/api/v1/browser/conversation?session_id=session-a&capability=voice-a");
    assert.equal(forwardedUpgrade.headers.authorization, undefined);
    assert.equal(forwardedUpgrade.headers.cookie, undefined);
    assert.equal(forwardedUpgrade.headers["x-ms-client-principal"], undefined);
    assert.notEqual(forwardedUpgrade.headers["x-midmarket-cards-principal"], "hostile");
  } catch (error) {
    throw new Error(`${step}: ${error instanceof Error ? error.message : String(error)}`, {
      cause: error,
    });
  } finally {
    frontend.kill();
    await once(frontend, "exit").catch(() => undefined);
    const socketToClose = upgradedSocket as Duplex | null;
    socketToClose?.destroy();
    await closeServer(backend);
  }
});