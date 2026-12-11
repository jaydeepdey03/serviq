import type {
  ApprovalRequiredData,
  CitationData,
  DoneData,
  IntentData,
  ToolCallData,
  ToolResultData,
} from '../api'

const INTENT_LABELS: Record<string, string> = {
  order_status: 'Order status',
  refund: 'Refund',
  cancel: 'Cancellation',
  policy_question: 'Policy question',
  human_request: 'Human handoff',
  other: 'General',
}

const ACTION_LABELS: Record<string, string> = {
  initiate_refund: 'Refund request',
  initiate_cancellation: 'Cancellation request',
  get_order: 'Order lookup',
  check_delivery: 'Delivery check',
  check_refund_eligibility: 'Refund eligibility',
  create_ticket: 'Support ticket',
}

export function formatIntent(intent: string): string {
  return INTENT_LABELS[intent] ?? intent.replace(/_/g, ' ')
}

export function formatAction(action: string): string {
  return ACTION_LABELS[action] ?? action.replace(/_/g, ' ')
}

export type TurnTrace = {
  guardrail?: string[]
  intent?: IntentData
  toolCalls: ToolCallData[]
  toolResults: ToolResultData[]
  approvalRequired?: ApprovalRequiredData
  citations: CitationData[]
  done?: DoneData
}

export function emptyTrace(): TurnTrace {
  return {
    toolCalls: [],
    toolResults: [],
    citations: [],
  }
}
