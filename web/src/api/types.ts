import type { components } from "./schema";

type Schemas = components["schemas"];

export type DoneData = Schemas["DoneData"];
export type ErrorData = Schemas["ErrorData"];
export type TokenData = Schemas["TokenData"];
export type AccountSessionInfo = Schemas["AccountSessionInfo"];
export type SessionInfo = Schemas["SessionInfo"];
