import { createContext } from "react";

export interface FailedLogout {
  /** The token the logout was tried with, or null when it could not be read. */
  csrf: string | null;
  error: unknown;
}

/** What a screen calls when a logout fails: the login gate then takes the whole tree away. */
export const LogoutFailedContext = createContext<(failed: FailedLogout) => void>(() => undefined);
