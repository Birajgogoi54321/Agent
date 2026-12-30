"use client";

import { Client, Realtime } from "appwrite";

export const appwriteEndpoint =
  process.env.NEXT_PUBLIC_APPWRITE_ENDPOINT ?? "https://sgp.cloud.appwrite.io/v1";
export const appwriteProjectId =
  process.env.NEXT_PUBLIC_APPWRITE_PROJECT_ID ?? "6b34d2990016419828bb";
export const appwriteDatabaseId =
  process.env.NEXT_PUBLIC_APPWRITE_DATABASE_ID ?? "agent_os_cloud";

const client = new Client()
  .setEndpoint(appwriteEndpoint)
  .setProject(appwriteProjectId);

export function setAppwriteJwt(jwt: string | null) {
  client.setJWT(jwt ?? "");
}

export const appwriteRealtime = new Realtime(client);

