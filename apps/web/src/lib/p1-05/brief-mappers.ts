import type { BriefContent } from "./types";

export function emptyBriefContent(): BriefContent {
  return {
    event_title: "",
    event_type: "",
    competition_format: "",
    conduct_method: "",
    towing_method: "",
    event_level: "",
    municipal_level_confirmed: false,
    russian_profile_national_status: false,
    official_status: "",
    region: "",
    org_contact_email: "",
    org_contact_phone: "",
    program_items: [],
    program_note: "",
    starts_at: "",
    ends_at: "",
    registration_deadline: "",
    schedule_status: "SCHEDULED",
    venue_source: "spotmap",
    spot_id: "",
    installation_id: "",
    venue_manual_name: "",
    venue_manual_address: "",
    venue_safety_confirmed: false,
    eligibility_docs: [],
    minors_allowed: false,
    guardian_consent_note: "",
    safety_measures: [],
    responsible_person: "",
    judging_panel: "",
    judges_count: null,
    judging_roles: [],
    athlete_fee: "",
    athlete_fee_amount: null,
    spectator_entry: "",
    spectator_ticket_price: null,
    spectator_zones: "",
    how_to_get: "",
    resources_note: "",
  };
}

export function parseBriefContent(raw: unknown): BriefContent {
  if (!raw || typeof raw !== "object") return emptyBriefContent();
  return { ...emptyBriefContent(), ...(raw as BriefContent) };
}