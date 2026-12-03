// API client + types for the InvoiceFlow backend.

import {
  authHeaders,
  clearToken,
  demoUsers,
  login,
  logout,
  me,
  notifyAuthChanged,
} from "@/lib/auth";

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

export const AUTOMATION_DEFINITION_FALLBACK =
  "Automated = settled without a human signature.";

export type InvoiceStatus =
  | "pending"
  | "extracting"
  | "validating"
  | "needs_review"
  | "awaiting_approval"
  | "approved"
  | "payment_scheduled"
  | "paid"
  | "rejected"
  | "error";

export interface LineItem {
  id: string;
  description: string;
  quantity: number;
  unit_price: number;
  total: number;
  matched_po_line_id: string | null;
}

export interface AuditEntry {
  id: string;
  agent_name: string;
  action: string;
  reasoning: string;
  rule_fired: string | null;
  confidence: number;
  input_data: Record<string, unknown> | null;
  output_data: Record<string, unknown> | null;
  duration_ms: number;
  created_at: string;
}

export interface InvoiceSummary {
  id: string;
  invoice_number: string;
  vendor_name: string;
  vendor_email: string | null;
  amount: number;
  currency: string;
  tax_amount: number | null;
  invoice_date: string | null;
  due_date: string | null;
  po_number: string | null;
  status: InvoiceStatus;
  confidence_score: number | null;
  created_at: string;
}

export interface InvoiceDetail extends InvoiceSummary {
  raw_text: string | null;
  file_path: string | null;
  line_items: LineItem[];
  audit_entries: AuditEntry[];
}

export interface ApprovalApprover {
  id: string;
  name: string;
  role: string;
}

export interface ApprovalSignature {
  user_id: string;
  name: string;
  role: string;
  decision: "approve" | "reject" | string;
  comment: string | null;
  at: string;
}

export interface ApprovalInvoiceSummary {
  invoice_number: string;
  vendor_name: string;
  amount: number;
  status: InvoiceStatus | string;
}

export interface ApprovalRequest {
  id: string;
  invoice_id: string;
  approver_id: string | null;
  status: string;
  amount_threshold: number | null;
  reason: string | null;
  created_at: string;
  resolved_at: string | null;
  required_role?: "manager" | "admin" | "dual" | string | null;
  required_signatures?: number | null;
  signed_count?: number | null;
  approver?: ApprovalApprover | null;
  signatures?: ApprovalSignature[] | null;
  can_current_user_decide?: boolean | null;
  blocked_reason?: string | null;
  invoice?: ApprovalInvoiceSummary | null;
}

export interface DashboardStats {
  total_invoices: number;
  by_status: Record<string, number>;
  total_amount: number;
  pending_approvals: number;
  needs_review: number;
  auto_approved: number;
  human_signed?: number;
  automation_rate?: number;
  automation_definition?: string;
}

export interface RecentDecision {
  id: string;
  invoice_id: string;
  invoice_number: string;
  vendor_name: string;
  agent: string;
  action: string;
  reasoning: string;
  rule_fired: string | null;
  confidence: number;
  duration_ms: number;
  created_at: string;
}

export interface AuditSummary {
  total_decisions: number;
  decisions_per_invoice: number;
  by_agent: Record<string, number>;
  rules_fired: Array<{ rule: string; count: number }>;
  avg_confidence: number | null;
  low_confidence_threshold: number;
  low_confidence_count: number;
  total_invoices: number;
  automated_invoices: number;
  human_review_invoices: number;
  automation_rate: number;
  automation_definition?: string;
  by_status: Record<string, number>;
  recent: RecentDecision[];
}

export interface VendorLastDecision {
  rule: string | null;
  decided_at: string | null;
}

export interface VendorRow {
  vendor_name: string;
  invoice_count: number;
  settled_count: number;
  total_amount: number;
  settled_amount: number;
  held_count: number;
  rejected_count: number;
  avg_amount: number;
  avg_confidence: number | null;
  first_seen: string | null;
  last_seen: string | null;
  has_history: boolean;
  status: "established" | "new" | string;
  last_decision: VendorLastDecision | null;
}

export interface VendorInvoiceItem {
  id: string;
  invoice_number: string;
  amount: number;
  status: InvoiceStatus | string;
  confidence: number | null;
  created_at: string | null;
  primary_rule: string | null;
}

export interface VendorRuleCount {
  rule: string;
  count: number;
}

export interface VendorVerification {
  required: boolean;
  reason: string;
}

export interface VendorTotals {
  invoice_count: number;
  total_amount: number;
  settled_amount: number;
  held_amount: number;
}

export interface VendorDetail extends VendorRow {
  invoices: VendorInvoiceItem[];
  rule_counts: VendorRuleCount[];
  verification: VendorVerification;
  totals: VendorTotals;
}

export interface BatchUploadResult {
  filename: string;
  invoice_id: string | null;
  status: string;
  error: string | null;
}

export interface AgentEvent {
  type: string;
  agent?: string;
  action?: string;
  status?: string;
  reasoning?: string;
  confidence?: number;
  rule_fired?: string;
  recommended_action?: string;
  duration_ms?: number;
  invoice_status?: string;
  document_type?: string;
  vendor_name?: string;
  amount?: number;
  valid?: boolean;
  issues?: Array<{ check: string; severity: string; reason: string }>;
}

export interface ExceptionItem {
  invoice_id: string;
  invoice_number: string;
  vendor_name: string;
  amount: number;
  currency: string;
  po_number: string | null;
  created_at: string;
  failed_rules: string[];
  requires_admin_to_waive: boolean;
  spend_role_after_waive: string;
  triage_summary: string | null;
  triage_recommended_action: string | null;
  can_current_user_waive: boolean;
  can_current_user_reject: boolean;
  blocked_reason: string | null;
}

export interface ExceptionResolveResult {
  invoice_id: string;
  decision: string;
  invoice_status: string;
  approval_request_id: string | null;
  required_role: string | null;
  signed_count: number | null;
  required_signatures: number | null;
  message: string;
}

export interface PurchaseOrderLine {
  id: string;
  description: string;
  quantity: number;
  unit_price: number;
  total: number;
}

export interface PurchaseOrderItem {
  id: string;
  po_number: string;
  vendor_name: string;
  total_amount: number;
  status: string;
  created_at: string | null;
  linked_invoice_count: number;
  settled_billed_amount: number;
  line_items: PurchaseOrderLine[];
}

export interface PurchaseOrderInvoiceRef {
  id: string;
  invoice_number: string;
  vendor_name: string;
  amount: number;
  currency: string;
  status: string;
  created_at: string | null;
}

export interface PurchaseOrderDetail extends PurchaseOrderItem {
  invoices: PurchaseOrderInvoiceRef[];
}

export interface ControlApprovalRule {
  id: string;
  name: string;
  rule_token: string;
  min_amount: number;
  max_amount: number | null;
  approver_role: string;
  required_signatures: number;
  priority: number;
}

export interface ValidationControlSpec {
  order: number;
  check: string;
  title: string;
  pass_rule: string | null;
  fail_rule: string;
  severity: string;
  tolerance: string;
}

export interface ControlRulesResponse {
  approval_rules: ControlApprovalRule[];
  validation_controls: ValidationControlSpec[];
  tolerances: {
    po_price_tolerance_pct: number;
    self_consistency_rel_pct: number;
    self_consistency_floor_usd: number;
    tax_tolerance_usd: number;
    vendor_spike_multiplier: number;
    vision_escalation_confidence: number;
  };
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, statusText: string, body: string) {
    let detail = body;
    try {
      const parsed = JSON.parse(body) as { detail?: unknown };
      if (typeof parsed.detail === "string" && parsed.detail.trim()) {
        detail = parsed.detail;
      }
    } catch {
      // Keep raw response body when not JSON.
    }
    super(`API ${status} ${statusText}: ${body}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function fetchResponse(path: string, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers);
  const auth = authHeaders();
  if (auth.Authorization && !headers.has("Authorization")) {
    headers.set("Authorization", auth.Authorization);
  }
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    credentials: "include",
    headers,
  });
  if (res.status === 401) {
    const hadToken = Boolean(auth.Authorization);
    clearToken();
    notifyAuthChanged(null);
    if (hadToken && typeof window !== "undefined") {
      const { pathname, search } = window.location;
      if (!pathname.startsWith("/login")) {
        const next = `${pathname}${search}` || "/";
        // Plain fetch utility outside React cannot call useRouter().
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination
        window.location.assign(`/login?next=${encodeURIComponent(next)}`);
      }
    }
    const body = await res.text();
    throw new ApiError(res.status, res.statusText, body);
  }
  if (!res.ok) {
    const body = await res.text();
    throw new ApiError(res.status, res.statusText, body);
  }
  return res;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetchResponse(path, init);
  return res.json() as Promise<T>;
}

export const api = {
  me,
  login,
  logout,
  demoUsers,
  dashboard: () => request<DashboardStats>("/api/dashboard/"),
  listInvoices: (params?: { status?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.q) qs.set("q", params.q);
    const suffix = qs.toString() ? `?${qs}` : "";
    return request<InvoiceSummary[]>(`/api/invoices/${suffix}`);
  },
  auditSummary: () => request<AuditSummary>("/api/audit/summary"),
  vendors: () => request<VendorRow[]>("/api/vendors/"),
  getVendor: (name: string) =>
    request<VendorDetail>(`/api/vendors/${encodeURIComponent(name)}`),
  getInvoice: (id: string) => request<InvoiceDetail>(`/api/invoices/${id}`),
  getAudit: (id: string) => request<AuditEntry[]>(`/api/invoices/${id}/audit`),
  listApprovals: () => request<ApprovalRequest[]>("/api/approvals/"),
  listExceptions: () => request<ExceptionItem[]>("/api/approvals/exceptions"),
  resolveException: (
    invoiceId: string,
    decision: "waive" | "reject",
    reason?: string,
  ) =>
    request<ExceptionResolveResult>(
      `/api/invoices/${invoiceId}/resolve-exception`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, reason }),
      },
    ),
  purchaseOrders: () => request<PurchaseOrderItem[]>("/api/purchase-orders/"),
  getPurchaseOrder: (poNumber: string) =>
    request<PurchaseOrderDetail>(
      `/api/purchase-orders/${encodeURIComponent(poNumber)}`,
    ),
  controlRules: () => request<ControlRulesResponse>("/api/controls/rules"),
  decide: (id: string, decision: "approve" | "reject", comment?: string) =>
    request<{
      approval_status: string;
      invoice_status: string;
      signed?: number;
      required?: number;
      message?: string;
    }>(
      `/api/approvals/${id}/decide`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, comment }),
      },
    ),
  upload: async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<{ invoice_id: string; status: string }>(
      "/api/invoices/upload",
      { method: "POST", body: fd },
    );
  },
  uploadBatch: async (files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return request<{ accepted: number; failed: number; results: BatchUploadResult[] }>(
      "/api/invoices/upload-batch",
      { method: "POST", body: fd },
    );
  },
  seed: () => request<{ seeded: boolean }>("/api/seed/", { method: "POST" }),
  fetchDocument: async (id: string): Promise<{ url: string; type: string }> => {
    const res = await fetchResponse(`/api/invoices/${id}/document`);
    const blob = await res.blob();
    const type =
      res.headers.get("Content-Type")?.split(";")[0]?.trim() ||
      blob.type ||
      "application/octet-stream";
    return { url: URL.createObjectURL(blob), type };
  },
  fetchDocumentPreview: async (
    id: string,
    page = 0,
  ): Promise<{ url: string; totalPages: number }> => {
    const res = await fetchResponse(
      `/api/invoices/${id}/document/preview?page=${page}`,
    );
    const blob = await res.blob();
    const rawCount = Number(res.headers.get("X-Page-Count") ?? "1");
    const totalPages =
      Number.isFinite(rawCount) && rawCount >= 1 ? rawCount : 1;
    return { url: URL.createObjectURL(blob), totalPages };
  },
  streamUrl: (id: string) => `${API_URL}/api/invoices/${id}/stream`,
  exportUrl: (id: string, format: "json" | "pdf") =>
    `${API_URL}/api/invoices/${id}/audit/export?format=${format}`,
  exportRegisterUrl: (
    format: "json" | "pdf",
    params?: { status?: string | null; vendor?: string | null },
  ) => {
    const qs = new URLSearchParams({ format });
    if (params?.status && params.status !== "all") {
      qs.set("status", params.status);
    }
    if (params?.vendor) {
      qs.set("vendor", params.vendor);
    }
    return `${API_URL}/api/exports/register?${qs.toString()}`;
  },
};
