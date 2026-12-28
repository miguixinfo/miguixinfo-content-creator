// Generated from schemas/video.schema.json by `npm run types`. Do not edit.

export type SchemaVersion = 1;
export type Id = string;
export type Revision = number;
export type ProjectId = string;
export type Slug = string;
export type Title = string;
export type Kind = 'generated' | 'footage';
export type Status =
  'idea' | 'script' | 'production' | 'render' | 'review' | 'approved' | 'rejected' | 'archived';
export type LengthClass = 'short' | 'largo';
export type Aspect = '9:16' | '16:9';
export type Rationale = string[];
export type LearningId = string;
export type Variable = string;
export type Format = string | null;
export type Hook = string | null;
export type Claim = string;
/**
 * @minItems 1
 */
export type Sources = [SourceModel, ...SourceModel[]];
export type Url = string;
export type Date = string;
export type CheckedBy = string | null;
export type Facts = FactModel[];
export type RenderId = string;
export type Kind1 = 'preview' | 'final';
export type Version = number;
export type Path = string;
export type Sha256 = string;
export type DurationS = number;
export type Renders = RenderModel[];
export type RenderId1 = string;
export type Sha2561 = string;
export type ApprovedBy = 'owner' | 'standing';
export type ApprovedAt = string;
export type Source = string;
export type AccountId = string;
export type GrantedAt = string;
export type Number = number;
export type Reserve = boolean;
export type AiGenerated = boolean;
export type Legacy = {
  [k: string]: unknown;
} | null;
export type Decision = 'approved' | 'rejected';
export type At = string;
export type Actor = 'agent' | 'owner' | 'schedule' | 'migration' | null;
export type RenderId2 = string | null;
export type Sha2562 = string | null;
export type ApprovedBy1 = 'owner' | 'standing' | null;
export type Source1 = string | null;
export type Reason = string | null;
export type Decisions = DecisionModel[];

/**
 * `video.json`: one video, its state and what it claims.
 */
export interface VideoModel {
  schema_version: SchemaVersion;
  id: Id;
  revision: Revision;
  project_id: ProjectId;
  slug: Slug;
  title: Title;
  kind: Kind;
  status: Status;
  length_class: LengthClass;
  aspect: Aspect;
  rationale: Rationale;
  experiment: ExperimentModel | null;
  facts: Facts;
  renders: Renders;
  approval: ApprovalModel | null;
  reserve: Reserve;
  ai_generated: AiGenerated;
  legacy?: Legacy;
  decisions?: Decisions;
  [k: string]: unknown;
}
export interface ExperimentModel {
  learning_id: LearningId;
  variable: Variable;
  format: Format;
  hook: Hook;
  [k: string]: unknown;
}
/**
 * A piece of external data: it needs a source and its date (INV-9).
 */
export interface FactModel {
  claim: Claim;
  sources: Sources;
  checked_by: CheckedBy;
  [k: string]: unknown;
}
export interface SourceModel {
  url: Url;
  date: Date;
  [k: string]: unknown;
}
export interface RenderModel {
  render_id: RenderId;
  kind: Kind1;
  version: Version;
  path: Path;
  sha256: Sha256;
  duration_s: DurationS;
  [k: string]: unknown;
}
export interface ApprovalModel {
  render_id: RenderId1;
  sha256: Sha2561;
  approved_by: ApprovedBy;
  approved_at: ApprovedAt;
  source: Source;
  authorization?: GrantModel | null;
}
/**
 * The authorization behind a `standing` approval.
 */
export interface GrantModel {
  account_id: AccountId;
  granted_at: GrantedAt;
  number: Number;
}
/**
 * One approval or rejection, kept for good.
 */
export interface DecisionModel {
  decision: Decision;
  at: At;
  actor: Actor;
  render_id: RenderId2;
  sha256: Sha2562;
  approved_by: ApprovedBy1;
  source: Source1;
  reason: Reason;
  authorization?: GrantModel | null;
  [k: string]: unknown;
}
