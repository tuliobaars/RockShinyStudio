#!/usr/bin/env node
"use strict";

const { spawn } = require("node:child_process");
const { startServer, version } = require("../index.js");

function printHelp() {
  process.stdout.write(
    [
      `rockshiny-studio v${version}`,
      "",
      "Launch the RockShiny Studio browser DAW locally.",
      "",
      "Usage:",
      "  rockshiny-studio [options]",
      "",
      "Options:",
      "  -p, --port <number>   Port to listen on (default: 8765)",
      "  -H, --host <address>  Host interface to bind (default: 127.0.0.1)",
      "  -o, --open            Open the Studio URL in the default browser",
      "  -v, --version         Print version and exit",
      "  -h, --help            Show this help message and exit",
      "",
    ].join("\n")
  );
}

function parseArgs(argv) {
  const opts = { host: "127.0.0.1", port: 8765, open: false, help: false, version: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "-h" || arg === "--help") {
      opts.help = true;
    } else if (arg === "-v" || arg === "--version") {
      opts.version = true;
    } else if (arg === "-o" || arg === "--open") {
      opts.open = true;
    } else if (arg === "-p" || arg === "--port") {
      const val = argv[++i];
      if (!val || Number.isNaN(Number(val))) {
        throw new Error(`Invalid port value: ${val || "(missing)"}`);
      }
      opts.port = Number(val);
    } else if (arg.startsWith("--port=")) {
      const val = arg.slice("--port=".length);
      if (Number.isNaN(Number(val))) {
        throw new Error(`Invalid port value: ${val}`);
      }
      opts.port = Number(val);
    } else if (arg === "-H" || arg === "--host") {
      const val = argv[++i];
      if (!val) {
        throw new Error("Missing value for --host");
      }
      opts.host = val;
    } else if (arg.startsWith("--host=")) {
      opts.host = arg.slice("--host=".length);
    } else {
      throw new Error(`Unknown option: ${arg}`);
    }
  }
  return opts;
}

function openBrowser(url) {
  const platform = process.platform;
  let cmd;
  let args;
  if (platform === "darwin") {
    cmd = "open";
    args = [url];
  } else if (platform === "win32") {
    cmd = "cmd";
    args = ["/c", "start", "", url];
  } else {
    cmd = "xdg-open";
    args = [url];
  }
  const child = spawn(cmd, args, { stdio: "ignore", detached: true });
  child.unref();
}

async function main() {
  let opts;
  try {
    opts = parseArgs(process.argv.slice(2));
  } catch (err) {
    process.stderr.write(`Error: ${err.message}\nRun "rockshiny-studio --help" for usage.\n`);
    process.exit(1);
  }

  if (opts.help) {
    printHelp();
    process.exit(0);
  }

  if (opts.version) {
    process.stdout.write(`${version}\n`);
    process.exit(0);
  }

  const running = await startServer({ host: opts.host, port: opts.port });
  process.stdout.write(`RockShiny Studio v${version} running at ${running.url}\n`);
  process.stdout.write("Press Ctrl+C to stop.\n");

  if (opts.open) {
    openBrowser(running.url);
  }

  const shutdown = () => {
    running.close().finally(() => process.exit(0));
  };
  process.on("SIGINT", shutdown);
  process.on("SIGTERM", shutdown);
}

main().catch((err) => {
  process.stderr.write(`Failed to start RockShiny Studio: ${err.message}\n`);
  process.exit(1);
});
