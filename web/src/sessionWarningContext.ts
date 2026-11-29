import { createContext } from "react";

/**
 * What the expiry warning shows now. `extendable` has a button that a modal question would hide, so a
 * question already open makes way for it; `final` has none, so nothing needs to make way.
 */
export type WarningKind = "none" | "extendable" | "final";

export const SessionWarningContext = createContext<WarningKind>("none");
