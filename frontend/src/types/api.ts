/** Strict TypeScript contracts mirroring Solia FastAPI Pydantic v2 schemas.
 *  All monetary amounts and quantities are strictly decimal strings (never float).
 */

export type DocumentType = "01" | "03" | "07";
export type CustomerIdType = "1" | "6" | "-";
export type ReceiptStatus =
  | "DRAFT"
  | "SIGNING"
  | "SENDING"
  | "ACCEPTED"
  | "REJECTED"
  | "PENDING_VERIFICATION";

export interface Company {
  id: string;
  ruc: string;
  legal_name: string;
  trade_name: string;
  ubigeo: string;
  address: string;
  department: string;
  province: string;
  district: string;
  address_type_code: string;
  sunat_env: string;
  sol_user: string;
  is_active: boolean;
}

export interface DocumentSeries {
  id: string;
  company_id: string;
  document_type: DocumentType;
  series: string;
  current_correlative: number;
  is_active: boolean;
}

export interface Product {
  id: string;
  company_id: string;
  canonical_name: string;
  category: string | null;
  suggested_price: string;
  min_price: string | null;
  is_active: boolean;
}

export interface CreateProductPayload {
  canonical_name: string;
  category?: string | null;
  suggested_price: string;
  min_price?: string | null;
}

export interface UpdateProductPayload {
  canonical_name?: string;
  category?: string | null;
  suggested_price?: string;
  min_price?: string | null;
  clear_min_price?: boolean;
  is_active?: boolean;
}

export interface PriceWarning {
  product_id: string;
  canonical_name: string;
  min_price: string;
  offered_price: string;
  message: string;
}

export interface CustomerPayload {
  id_type: CustomerIdType;
  id_number: string;
  legal_name: string;
}

export interface EmitLineItemPayload {
  description: string;
  quantity: string;
  unit_price: string;
  igv_included: boolean;
  unit_code?: string;
  product_id?: string | null;
}

export interface EmitReceiptPayload {
  document_type: "01" | "03";
  series: string;
  customer: CustomerPayload;
  items: EmitLineItemPayload[];
}

export interface ReceiptItem {
  description: string;
  unit_code: string;
  quantity: string;
  unit_value_excl_igv: string;
  unit_price_incl_igv: string;
  line_extension_amount: string;
  igv_amount: string;
  line_total_amount: string;
  product_id: string | null;
}

export interface Receipt {
  id: string;
  company_id: string;
  reference_receipt_id: string | null;
  document_type: DocumentType;
  series: string;
  correlative: number;
  document_number: string;
  sunat_filename: string;
  issue_date: string;
  issue_time: string;
  customer: CustomerPayload;
  currency: string;
  igv_rate: string;
  op_gravada: string;
  total_igv: string;
  payable_total: string;
  status: ReceiptStatus;
  digest_value: string | null;
  sunat_code: string | null;
  sunat_description: string | null;
  sunat_notes: string[];
  reference_document_number: string | null;
  credit_note_reason_code: string | null;
  credit_note_reason_description: string | null;
  pdf_available: boolean;
  is_voided: boolean;
  created_at: string;
  items: ReceiptItem[];
}

export interface EmitReceiptResponse {
  receipt: Receipt;
  warnings: PriceWarning[];
}

export interface DraftedCustomer {
  id_type: CustomerIdType;
  id_number: string;
  legal_name: string;
  lookup_source: string;
}

export interface DraftedLineItem {
  description: string;
  quantity: string;
  unit_price: string;
  igv_included: boolean;
  matched_product_id: string | null;
  suggested_new_product: boolean;
  suggested_category: string | null;
}

export interface DraftTotals {
  currency: string;
  igv_rate: string;
  op_gravada: string;
  total_igv: string;
  payable_total: string;
  items: ReceiptItem[];
}

export interface DraftReceiptResponse {
  document_type: "01" | "03";
  suggested_series: string;
  customer: DraftedCustomer;
  items: DraftedLineItem[];
  totals: DraftTotals | null;
  price_warnings: PriceWarning[];
  missing_fields: string[];
  needs_clarification: boolean;
  clarification_question: string | null;
  whatsapp_phone: string | null;
  ready_to_emit: boolean;
}

export interface IdentityLookupResponse {
  found: boolean;
  id_type: CustomerIdType;
  id_number: string;
  legal_name: string | null;
  address: string | null;
  source: string | null;
}

export interface ShareLinkResponse {
  pdf_url: string;
  expires_at: string;
  wa_me_url: string | null;
}
