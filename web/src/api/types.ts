import type { components } from "./schema";

type Schemas = components["schemas"];

export type DoneData = Schemas["DoneData"];
export type ErrorData = Schemas["ErrorData"];
export type TokenData = Schemas["TokenData"];
export type TurnRequest = Schemas["TurnRequest"];
export type RevisitRequest = Schemas["RevisitRequest"];
export type AccountSessionInfo = Schemas["AccountSessionInfo"];
export type SessionInfo = Schemas["SessionInfo"];
export type WaitingData = Schemas["WaitingData"];
export type QuestionnairePage = Schemas["QuestionnairePage"];
export type Progress = Schemas["Progress"];
export type SessionSummary = Schemas["SessionSummary"];
export type Message = Schemas["Message"];
export type Suggestions = Schemas["Suggestions"];
export type ApiKeyView = Schemas["ApiKeyView"];
export type IssuedKey = Schemas["IssuedKey"];
