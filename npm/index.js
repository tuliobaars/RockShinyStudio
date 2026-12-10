"use strict";

const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const pkg = require("./package.json");

const rootDir = __dirname;
const indexHtml = path.join(rootDir, "index.html");
const instDir = path.join(rootDir, "inst", "studio");
const studioDir = path.join(rootDir, "studio");
const version = pkg.version;

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".mp3": "audio/mpeg",
  ".wav": "audio/wav",
  ".ogg": "audio/ogg",
  ".mid": "audio/midi",
  ".lrc": "text/plain; charset=utf-8",
  ".txt": "text/plain; charset=utf-8",
  ".woff2": "font/woff2",
};

const ALLOWED_TOP_LEVEL = new Set(["index.html", "inst", "studio"]);

function resolveStaticPath(rawUrlPath, baseDir = rootDir) {
  let pathname;
  try {
    pathname = decodeURIComponent(rawUrlPath);
  } catch {
    return null;
  }

  if (pathname.includes("\0")) {
    return null;
  }

  const normalized = pathname === "/" ? "/index.html" : pathname;
  const rel = normalized.replace(/^\/+/, "");
  const topSegment = rel.split("/")[0];
  if (!ALLOWED_TOP_LEVEL.has(topSegment)) {
    return null;
  }

  const resolvedBase = path.resolve(baseDir);
  const candidate = path.resolve(resolvedBase, rel);
  const relative = path.relative(resolvedBase, candidate);
  if (relative.startsWith("..") || path.isAbsolute(relative)) {
    return null;
  }

  return candidate;
}

function createHandler(options = {}) {
  const baseDir = options.rootDir ? path.resolve(options.rootDir) : rootDir;

  return function handleRequest(req, res) {
    const method = req.method || "GET";
    if (method !== "GET" && method !== "HEAD") {
      res.writeHead(405, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("Method Not Allowed");
      return;
    }

    let urlPath = "/";
    try {
      const parsed = new URL(req.url || "/", "http://127.0.0.1");
      urlPath = parsed.pathname;
    } catch {
      res.writeHead(400, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("Bad Request");
      return;
    }

    if (urlPath === "/api/status") {
      const body = JSON.stringify({
        ok: true,
        ffmpeg: false,
        mode: "static-npm",
        version,
      });
      res.writeHead(200, {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "Content-Length": Buffer.byteLength(body),
      });
      if (method === "HEAD") {
        res.end();
      } else {
        res.end(body);
      }
      return;
    }

    const filePath = resolveStaticPath(urlPath, baseDir);
    if (!filePath) {
      res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("Not Found");
      return;
    }

    fs.stat(filePath, (err, stat) => {
      if (err || !stat.isFile()) {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        res.end("Not Found");
        return;
      }

      const ext = path.extname(filePath).toLowerCase();
      const contentType = MIME_TYPES[ext] || "application/octet-stream";
      res.writeHead(200, {
        "Content-Type": contentType,
        "Content-Length": stat.size,
        "Cache-Control": "no-cache",
      });

      if (method === "HEAD") {
        res.end();
        return;
      }

      const stream = fs.createReadStream(filePath);
      stream.on("error", () => {
        if (!res.headersSent) {
          res.writeHead(500, { "Content-Type": "text/plain; charset=utf-8" });
        }
        res.end("Internal Server Error");
      });
      stream.pipe(res);
    });
  };
}

function startServer(options = {}) {
  const host = options.host || "127.0.0.1";
  const port = options.port !== undefined ? Number(options.port) : 8765;
  const handler = createHandler(options);
  const server = http.createServer(handler);

  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, host, () => {
      server.removeListener("error", reject);
      const addr = server.address();
      const actualPort = typeof addr === "object" && addr ? addr.port : port;
      const actualHost = typeof addr === "object" && addr ? addr.address : host;
      const displayHost = actualHost.includes(":") ? `[${actualHost}]` : actualHost;
      const url = `http://${displayHost}:${actualPort}/`;
      resolve({
        server,
        host: actualHost,
        port: actualPort,
        url,
        close: () =>
          new Promise((resClose, rejClose) => {
            server.close((err) => (err ? rejClose(err) : resClose()));
          }),
      });
    });
  });
}

module.exports = {
  rootDir,
  indexHtml,
  instDir,
  studioDir,
  version,
  createHandler,
  startServer,
};
