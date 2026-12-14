import type { IncomingMessage, Server, ServerResponse } from "node:http";

export const rootDir: string;
export const indexHtml: string;
export const instDir: string;
export const studioDir: string;
export const version: string;

export interface ServerOptions {
  host?: string;
  port?: number;
  rootDir?: string;
}

export interface RunningStudioServer {
  server: Server;
  host: string;
  port: number;
  url: string;
  close(): Promise<void>;
}

export function createHandler(
  options?: Pick<ServerOptions, "rootDir">
): (req: IncomingMessage, res: ServerResponse) => void;

export function startServer(options?: ServerOptions): Promise<RunningStudioServer>;
