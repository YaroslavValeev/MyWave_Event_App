export type OptionSource = "catalog" | "assumption";

export interface CatalogOption {
  code: string | null;
  label_ru: string;
  source: OptionSource;
}

export interface ProgramItem {
  program_item_id?: string;
  discipline: string;
  categories: CatalogOption[];
  gender_divisions: CatalogOption[];
  rules_id: string | null;
  knowledge_template: string | null;
}

export interface BriefContent {
  event_title: string;
  event_type: string;
  competition_format: string;
  conduct_method: string;
  towing_method: string;
  event_level: string;
  municipal_level_confirmed: boolean;
  russian_profile_national_status: boolean;
  official_status: string;
  region: string;
  org_contact_email: string;
  org_contact_phone: string;
  program_items: ProgramItem[];
  program_note: string;
  starts_at: string;
  ends_at: string;
  registration_deadline: string;
  schedule_status: string;
  venue_source: "spotmap" | "manual";
  spot_id: string;
  installation_id: string;
  venue_manual_name: string;
  venue_manual_address: string;
  venue_safety_confirmed: boolean;
  eligibility_docs: CatalogOption[];
  minors_allowed: boolean;
  guardian_consent_note: string;
  safety_measures: CatalogOption[];
  responsible_person: string;
  judging_panel: string;
  judges_count: number | null;
  judging_roles: CatalogOption[];
  athlete_fee: string;
  athlete_fee_amount: number | null;
  spectator_entry: string;
  spectator_ticket_price: number | null;
  spectator_zones: string;
  how_to_get: string;
  resources_note: string;
}

export interface FieldError {
  step: number;
  field: string;
  msg: string;
  blocks?: boolean;
}

export interface SuggestionItem {
  code: string;
  label_ru: string;
}

export interface DisciplineCatalogItem {
  code: string;
  label_ru: string;
  towing_methods?: string[];
  conduct_methods?: string[];
  in_p1_04_v2?: boolean;
}

export interface RulesCatalogItem {
  rules_id: string;
  label_ru: string;
  applies_to_disciplines?: string[];
  source_label_ru?: string;
  verification_status?: string;
  currency_status?: string;
  confirms_sport_rules?: boolean;
}

export interface KnowledgeOption {
  key: string;
  template_id?: string;
  label_ru: string;
  verification_status: string;
  currency_status: string;
  confirms_sport_rules?: boolean;
  note_ru?: string;
}

export interface SpotInstallation {
  installation_id: string;
  label_ru: string;
  towing_method?: string;
}

export interface SpotCatalogItem {
  spot_id: string;
  label_ru: string;
  city_ru?: string;
  conduct_methods: string[];
  installations: SpotInstallation[];
}

export interface P105Catalogs {
  disciplines: DisciplineCatalogItem[];
  disciplines_extensible?: boolean;
  event_types: Record<string, string>;
  competition_formats: Record<string, string>;
  conduct_methods: Record<string, string>;
  towing_methods: Record<string, string>;
  event_levels: Record<string, string>;
  regions: Record<string, string>;
  official_status: Record<string, string>;
  judging_panels: Record<string, string>;
  athlete_fees: Record<string, string>;
  spectator_entry: Record<string, string>;
  schedule_status: Record<string, string>;
  category_suggestions: SuggestionItem[];
  gender_division_suggestions: SuggestionItem[];
  eligibility_suggestions: SuggestionItem[];
  safety_suggestions: SuggestionItem[];
  judging_role_suggestions: SuggestionItem[];
  rules_catalog: RulesCatalogItem[];
  knowledge_options: KnowledgeOption[];
  spotmap_spots: SpotCatalogItem[];
  multi_discipline_exchange_readiness?: string;
}

export interface MembershipInfo {
  organization_issuer: string;
  organization_local_id: string;
  organization_tenant_id: string;
  label_ru: string;
  membership_confirmed: boolean;
  current?: boolean;
}

export interface P105Context {
  role_ru?: string;
  organization?: { issuer: string; local_id: string; tenant_id: string; label_ru: string };
  memberships?: MembershipInfo[];
  fixture_hint?: string;
}

export interface ReadinessPayload {
  fingerprint: string;
  fields: { ok: boolean; label_ru: string; missing?: FieldError[] };
  requirements: { ok: boolean; label_ru: string; issues?: string[] };
  venue: { ok: boolean; label_ru: string; detail?: string };
  approval: { ok: boolean; label_ru: string; preview_acked?: boolean; code?: string };
  multi_discipline_exchange: { readiness: string; label_ru: string; note_ru?: string };
  ready_for_approval?: boolean;
  can_request_approval?: boolean;
  all_errors?: FieldError[];
}

export interface BriefPayload {
  brief_id: string;
  event_id?: string;
  revision_id: string;
  version: number;
  etag?: string;
  content: BriefContent;
  readiness: ReadinessPayload;
  previews: {
    official: Record<string, unknown>;
    athlete: Record<string, unknown>;
    spectator: Record<string, unknown>;
  };
}

export interface SessionResponse {
  access_token: string;
  token_type?: string;
  account_key?: string;
  label_ru?: string;
}

export interface ApiErrorBody {
  code?: string;
  message?: string;
  detail?: string | { msg?: string }[];
}