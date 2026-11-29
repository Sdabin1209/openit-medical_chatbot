import { api } from "./api/client";
import { replaceLocation } from "./navigate";

/** Ends the login on the server, then opens `/` as a new document so no conversation stays in memory. */
export async function logout(csrf: string): Promise<void> {
  await api<void>("/auth/logout", { method: "POST", csrf });
  replaceLocation("/");
}
