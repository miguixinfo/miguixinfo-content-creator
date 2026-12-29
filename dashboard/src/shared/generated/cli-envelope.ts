// Generated from schemas/cli-envelope.schema.json by `npm run types`. Do not edit.

export type SchemaVersion = 1;
export type Ok = boolean;
export type Command = string;
export type Data = {
  [k: string]: unknown;
} | null;
export type Code = string;
export type Message = string;
export type Warnings = WarningModel[];
export type Code1 = string;
export type Message1 = string;
export type Hint = string;
export type Retryable = boolean;
export type RequestId = string;
export type Executed = boolean;
export type DurationMs = number;
export type Version = string;

/**
 * The single JSON document every `mcc` command writes to stdout.
 */
export interface EnvelopeModel {
  schema_version: SchemaVersion;
  ok: Ok;
  command: Command;
  data: Data;
  warnings: Warnings;
  error: ErrorModel | null;
  meta: MetaModel;
  [k: string]: unknown;
}
export interface WarningModel {
  code: Code;
  message: Message;
  [k: string]: unknown;
}
export interface ErrorModel {
  code: Code1;
  message: Message1;
  hint: Hint;
  retryable: Retryable;
  details: Details;
  [k: string]: unknown;
}
export interface Details {
  [k: string]: unknown;
}
export interface MetaModel {
  request_id: RequestId;
  executed: Executed;
  duration_ms: DurationMs;
  version: Version;
  [k: string]: unknown;
}
