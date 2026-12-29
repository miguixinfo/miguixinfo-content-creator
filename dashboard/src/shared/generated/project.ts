// Generated from schemas/project.schema.json by `npm run types`. Do not edit.

export type SchemaVersion = 1;
export type ProjectId = string;
export type Name = string;
export type Kind = 'generated' | 'footage' | 'mixed';
export type Location = 'any' | 'local_only';
export type Niche = string | null;
export type Language = string;
export type Status = 'active' | 'paused' | 'archived';
export type Accounts = string[];
export type AccountId = string;
export type Mode = 'per_video' | 'standing';
/**
 * @minItems 1
 */
export type Scope = [string, ...string[]];
export type GrantedBy = 'owner';
export type GrantedAt = string;
export type Source = string;
export type RevokedAt = string | null;
export type Authorizations = AuthorizationModel[];
export type ExcludedTopics = string[];
export type Format = string | null;
export type Voice = string | null;
export type Engine = string | null;
export type OutputProfile = string | null;
export type Provider = string;
export type Unit = string;
export type Daily = number;
export type Monthly = number;
export type AuthorizedBy = 'owner';
export type AuthorizedAt = string;
export type Source1 = string;
export type Budgets = BudgetModel[];
export type Backend = 'rclone';
export type Remote = string | null;
export type IncludeRaw = boolean;
export type CleanupAfterDays = number;

/**
 * `project.yaml`: state, permissions and budgets of a project.
 */
export interface ProjectModel {
  schema_version: SchemaVersion;
  project_id: ProjectId;
  name: Name;
  kind: Kind;
  location: Location;
  niche: Niche;
  language: Language;
  status: Status;
  accounts: Accounts;
  authorizations: Authorizations;
  excluded_topics: ExcludedTopics;
  defaults: DefaultsModel;
  budgets: Budgets;
  sync: SyncModel;
  [k: string]: unknown;
}
export interface AuthorizationModel {
  account_id: AccountId;
  mode: Mode;
  scope: Scope;
  granted_by: GrantedBy;
  granted_at: GrantedAt;
  source: Source;
  revoked_at: RevokedAt;
}
export interface DefaultsModel {
  format: Format;
  voice: Voice;
  engine: Engine;
  output_profile: OutputProfile;
  [k: string]: unknown;
}
export interface BudgetModel {
  provider: Provider;
  unit: Unit;
  daily: Daily;
  monthly: Monthly;
  authorized_by: AuthorizedBy;
  authorized_at: AuthorizedAt;
  source: Source1;
}
export interface SyncModel {
  backend: Backend;
  remote: Remote;
  include_raw: IncludeRaw;
  cleanup_after_days?: CleanupAfterDays;
  [k: string]: unknown;
}
