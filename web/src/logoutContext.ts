import { createContext } from "react";

/**
 * What a screen calls to log out: the login gate takes the whole tree away at once, then ends the
 * login. `csrf` is null when the screen holds no token.
 */
export const LogoutContext = createContext<(csrf: string | null) => void>(() => undefined);
