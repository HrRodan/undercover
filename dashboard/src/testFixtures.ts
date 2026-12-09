import {
  EMPTY_TRACKING,
  MOCK_DISPATCH_RUN,
  MOCK_EVAL_DETAIL,
  MOCK_EVAL_SUMMARY,
  MOCK_METRICS_SUMMARY,
  TRACKED_SAMPLE,
} from "./swarmFixtures";
import type {
  AgentStatusResponse,
  ClaimDetail,
  ClaimSummary,
  CustomerDetail,
  HandlerDetail,
  HandlerInboxItem,
  PaymentDetail,
  PolicyDetail,
} from "./types";

export {
  EMPTY_TRACKING,
  MOCK_DISPATCH_RUN,
  MOCK_EVAL_DETAIL,
  MOCK_EVAL_SUMMARY,
  MOCK_METRICS_SUMMARY,
  TRACKED_SAMPLE,
};

export const MOCK_HANDLERS: HandlerDetail[] = [
  {
    handler_id: "HND-01",
    name: "Dana Whitfield",
    role: "Senior Claims Handler",
    email: "dana.whitfield@undercover.example",
    can_approve_over_limit: true,
  },
  {
    handler_id: "HND-02",
    name: "Marcus Oyelaran",
    role: "Claims Handler",
    email: "marcus.oyelaran@undercover.example",
    can_approve_over_limit: false,
  },
  {
    handler_id: "HND-04",
    name: "Lukas Weber",
    role: "Senior Claims Handler",
    email: "lukas.weber@undercover.example",
    can_approve_over_limit: true,
  },
];

export const MOCK_INBOX_APPROVAL: HandlerInboxItem = {
  id: 1,
  claim_id: "CLM-1003",
  kind: "approval",
  status: "pending",
  prompt_title: "Approve payout for CLM-1003 ($3,750.00)",
  prompt_body: "Emergency fracture reduction covered less $50 deductible.",
  proposed_payout: 3750,
  policy_section: "Section 7: Emergency Medical",
  resolution_action: null,
  handler_id: null,
  handler_name: null,
  handler_note: null,
  created_at: "2026-12-03T20:00:00Z",
  resolved_at: null,
};

export const MOCK_INBOX_QUESTION: HandlerInboxItem = {
  id: 2,
  claim_id: "CLM-1201",
  kind: "question",
  status: "pending",
  prompt_title: "Agent question on CLM-1201",
  prompt_body: "Should we accept the hotel invoice photocopy?",
  proposed_payout: null,
  policy_section: null,
  resolution_action: null,
  handler_id: null,
  handler_name: null,
  handler_note: null,
  created_at: "2026-12-03T20:05:00Z",
  resolved_at: null,
};

export const MOCK_CLAIMS: ClaimSummary[] = [
  {
    claim_id: "CLM-1001",
    tier: "standard",
    thread_id: "CLM-1001",
    policy_id: "POL-2001",
    customer_id: "CUS-3001",
    claim_type: "trip_delay",
    submitted_on: "2026-08-29",
    incident_date: "2026-08-28",
    incident_location: "Lisbon",
    summary: "Overnight hotel after canceled flight",
    amount_claimed: 420,
    status: "waiting",
    decision: null,
    payout: null,
    policy_section: null,
    reason: null,
    payment_status: "unpaid",
    amount_paid: 0,
    signed_off_by: null,
    signed_off_at: null,
    handler_note: null,
    attempts: 0,
    sections_read: [],
    updated_at: null,
    is_eval_copy: false,
    eval_run_id: null,
    tracking: EMPTY_TRACKING,
  },
  {
    claim_id: "CLM-1003",
    tier: "standard",
    thread_id: "CLM-1003",
    policy_id: "POL-2003",
    customer_id: "CUS-3003",
    claim_type: "emergency_medical",
    submitted_on: "2026-09-02",
    incident_date: "2026-09-01",
    incident_location: "Lisbon",
    summary: "Fractured wrist in hospital",
    amount_claimed: 3800,
    status: "waiting_for_sign_off",
    decision: "approve",
    payout: 3750,
    policy_section: "Section 7: Emergency Medical",
    reason: "Emergency fracture reduction covered less $50 deductible.",
    payment_status: "pending_sign_off",
    amount_paid: 0,
    signed_off_by: null,
    signed_off_at: null,
    handler_note: null,
    attempts: 0,
    sections_read: [],
    updated_at: "2026-12-03T20:00:00Z",
    is_eval_copy: false,
    eval_run_id: null,
    tracking: TRACKED_SAMPLE,
  },
  {
    claim_id: "CLM-1201",
    tier: "hard",
    thread_id: "CLM-1201",
    policy_id: "POL-2201",
    customer_id: "CUS-3201",
    claim_type: "baggage",
    submitted_on: "2026-09-10",
    incident_date: "2026-09-09",
    incident_location: "Zurich",
    summary: "Damaged suitcase on rail transfer",
    amount_claimed: 550,
    status: "waiting_for_handler",
    decision: null,
    payout: null,
    policy_section: null,
    reason: null,
    payment_status: "unpaid",
    amount_paid: 0,
    signed_off_by: null,
    signed_off_at: null,
    handler_note: null,
    attempts: 0,
    sections_read: [],
    updated_at: "2026-12-03T20:05:00Z",
    is_eval_copy: false,
    eval_run_id: null,
    tracking: EMPTY_TRACKING,
  },
];

export const MOCK_PAYMENTS: PaymentDetail[] = [
  {
    claim_id: "CLM-1005",
    amount: 243,
    approved_by: null,
    approved_by_name: null,
    handler_note: null,
    paid_at: "2026-12-03T19:00:00Z",
  },
];

export const MOCK_AGENT_STATUS: AgentStatusResponse = {
  status: "ok",
  active_workers: 0,
  queued_claims: 0,
  max_concurrency: 25,
  active_claims: [],
};

export const MOCK_POLICY: PolicyDetail = {
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  plan: "premium",
  add_ons: [],
  purchased_on: "2026-07-01",
  sold_through: "direct",
  trip: {
    destination: "Portugal",
    departs_on: "2026-08-21",
    returns_on: "2026-08-28",
    trip_cost: 2400,
  },
  travelers: ["Maya Patel"],
  status: "active",
  plan_details: {
    plan: "premium",
    name: "UnderCover Premium",
    trip_cancellation_max: 5000,
    trip_delay_waiting_hours: 6,
    trip_delay_max: 800,
    baggage_delay_waiting_hours: 12,
    baggage_delay_max: 400,
    baggage_max: 2000,
    per_item_limit: 300,
    passport_max: 250,
    emergency_medical_max: 100000,
    deductible: 50,
    deductible_applies_to: ["baggage", "emergency_medical"],
  },
  add_on_details: [],
};

export const MOCK_CUSTOMER: CustomerDetail = {
  customer_id: "CUS-3001",
  name: "Maya Patel",
  email: "maya@example.com",
  phone: "555-0100",
  date_of_birth: "1990-01-01",
  address: { street: "1 Main St", city: "Boston", state: "MA", zip: "02101" },
  customer_since: "2022-01-01",
  previous_claims: [],
};

export function makeDetail(summary: ClaimSummary): ClaimDetail {
  let pendingInbox: HandlerInboxItem | null = null;
  if (summary.claim_id === "CLM-1003") {
    pendingInbox = MOCK_INBOX_APPROVAL;
  } else if (summary.claim_id === "CLM-1201") {
    pendingInbox = MOCK_INBOX_QUESTION;
  }
  return {
    ...summary,
    story: `Customer story for ${summary.claim_id}.`,
    items: [
      {
        description: "Airport hotel, one night",
        category: "accommodation",
        amount: summary.amount_claimed,
      },
    ],
    documents: [
      {
        name: "Receipt.txt",
        type: "receipt",
        content: "Paid in full.",
      },
    ],
    steps: [
      {
        step_number: 1,
        message: `Loaded context for ${summary.claim_id}`,
        created_at: "2026-12-03T20:00:00Z",
      },
    ],
    notes: [],
    pending_inbox_item: pendingInbox,
    payment: null,
    model_calls:
      summary.tracking.model_calls_count > 0
        ? [
            {
              id: 1,
              claim_id: summary.claim_id,
              run_id: summary.tracking.last_run_id,
              attempt_number: 1,
              node_name: "agent",
              phase: "run",
              model_name: "openai/gpt-6-luna",
              reasoning_effort: "low",
              input_tokens: 900,
              output_tokens: 200,
              reasoning_tokens: 60,
              cached_tokens: 400,
              total_tokens: 1100,
              cost_usd: 0.003,
              duration_seconds: 2.8,
              created_at: "2026-12-07T20:00:02Z",
            },
          ]
        : [],
  };
}
