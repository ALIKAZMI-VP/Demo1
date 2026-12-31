export type Session = {
  user_name: string; email: string; salon_name: string; slug: string; roles: string[]; permissions: string[];
  country_code: string; currency_code: string; currency_decimals: number; timezone_id: string; staff_id: string | null; whatsapp: boolean;
};
export type DayHours = { weekday: number; opens: string; closes: string };
export type Branch = {
  id: string; name: string; phone: string | null; whatsapp: string | null; address: string | null; city: string | null;
  postal_code: string | null; country_code: string; timezone_id: string; latitude: number | null; longitude: number | null; active: boolean; hours: DayHours[];
};
export type Service = {
  id: string; name: string; category: string | null; description: string | null; duration_minutes: number;
  buffer_minutes: number; price: string; tax_rate_id: string | null; active: boolean;
  branch_terms: { branch_id: string; offered: boolean; price: string | null }[];
};
export type Staff = {
  id: string; full_name: string; job_title: string | null; phone: string | null; email: string | null;
  branch_id: string; service_commission: string; product_commission: string; active: boolean; whatsapp_alerts: boolean; service_ids: string[]; hours: DayHours[];
};
export type Customer = {
  id: string; full_name: string; phone: string | null; email: string | null; notes: string | null;
  marketing_consent: boolean; email_updates: boolean; whatsapp_updates: boolean; active: boolean; points: number; rating: number | null; has_account: boolean;
};
export type Appointment = {
  id: string; branch_id: string; branch_name: string; staff_id: string; staff_name: string; customer_id: string;
  customer_name: string; customer_phone: string | null; starts_at: string; local_start: string; local_end: string;
  status: string; next_statuses: string[]; total_price: string; currency_code: string; notes: string | null; invoice_id: string | null; source: string; customer_rating: number | null; customer_rating_note: string | null; customer_average: number | null; review_rating: number | null; review_comment: string | null;
  services: { service_id: string; name: string; price: string; duration_minutes: number }[];
};
export type Dashboard = {
  date: string; today: Appointment[]; booked_value: string; received: string; low_stock: string[];
  services: number; staff: number; customers: number;
};
export type TaxRate = { id: string; name: string; percent: string; inclusive: boolean; active: boolean };
export type Product = {
  id: string; name: string; category: string | null; sku: string | null; price: string; tax_rate_id: string | null;
  low_stock_at: number; active: boolean; stock: { branch_id: string; quantity: number }[];
};
export type Quote = { subtotal: string; member_discount: string; points_value: string; discount: string; tax: string; total: string; tip: string; due: string };
export type InvoiceSummary = {
  id: string; number: number; local_time: string; branch_id: string; customer_name: string | null; status: string;
  due: string; balance: string; currency_code: string;
};
export type Invoice = InvoiceSummary & Quote & {
  salon_name: string; branch_name: string; branch_address: string | null; branch_phone: string | null;
  customer_id: string | null; appointment_id: string | null; paid: string; refunded: string; note: string | null; void_reason: string | null; points_used: number; points_earned: number;
  lines: { name: string; quantity: number; unit_price: string; discount: string; tax: string; total: string; tax_name: string | null; tax_percent: string; tax_inclusive: boolean }[];
  payments: { id: string; kind: string; method: string; amount: string; note: string | null; local_time: string }[];
};
export type Closing = {
  methods: { method: string; received: string; refunded: string }[]; cash_movement: string;
  saved: { opening_cash: string; cash_movement: string; counted_cash: string; note: string | null } | null;
};
export type TeamMember = { id: string; full_name: string; email: string; role: string; staff_id: string | null; is_active: boolean };
type ReportRow = { name: string; count: number; amount: string };
export type SalesReport = {
  invoices: number; net_sales: string; tax: string; discounts: string; tips: string; refunds: string; unpaid: string;
  appointments: number; completed: number; cancelled: number; no_shows: number;
  by_day: ReportRow[]; by_item: ReportRow[]; by_method: ReportRow[]; by_staff: (ReportRow & { tips: string; commission: string })[];
};
export type SalonSettings = {
  online_booking: boolean; booking_notice_hours: number; booking_window_days: number; change_notice_hours: number;
  customer_emails: boolean; reminder_hours: number; alert_email: string | null; loyalty_spend: string; point_value: string; listed: boolean; guest_booking: boolean; staff_see_phones: boolean; booking_url: string; email_ready: boolean;
};
export type Message = { id: string; local_time: string; kind: string; recipient: string; subject: string; status: string; error: string | null; customer_name: string };
export type PublicSalon = {
  name: string; currency_code: string; window_days: number; change_notice_hours: number; guest_booking: boolean; whatsapp_messages: boolean;
  branches: { id: string; name: string; phone: string | null; whatsapp: string | null; address: string | null; city: string | null; timezone_id: string; hours: DayHours[] }[];
  services: { id: string; name: string; category: string | null; description: string | null; duration_minutes: number; prices: Record<string, string> }[];
  staff: { id: string; full_name: string; branch_id: string; service_ids: string[] }[];
};
export type PublicAppointment = {
  salon_name: string; salon_slug: string; branch_name: string; branch_address: string | null; branch_phone: string | null; branch_whatsapp: string | null; timezone_id: string;
  local_start: string; local_end: string; staff_id: string; staff_name: string; services: string[]; total_price: string; currency_code: string;
  status: string; can_change: boolean; window_days: number; manage_token: string; can_review: boolean; review_rating: number | null; review_comment: string | null; review_reply: string | null;
};
export type Plan = {
  id: string; name: string; description: string | null; price: string; tax_rate_id: string | null; valid_months: number;
  service_discount: string; product_discount: string; active: boolean; services: { service_id: string; quantity: number }[];
};
export type CustomerPlan = {
  id: string; customer_id: string; customer_name: string; customer_phone: string | null; name: string; starts_on: string; ends_on: string;
  status: "active" | "upcoming" | "ended" | "cancelled"; service_discount: string; product_discount: string;
  services: { service_id: string; name: string; total: number; left: number }[];
};
export type Benefits = { points: number; point_value: string; plans: CustomerPlan[]; history: { local_time: string; change: number; balance: number; reason: string }[] };
export type SpecialDay = { id: string; branch_id: string; day: string; opens: string | null; closes: string | null; note: string | null };
export type DayPlan = { branch: { opens: string; closes: string } | null; note: string | null; staff: Record<string, { opens: string; closes: string } | null>; on_leave: string[] };
export type Leave = { id: string; staff_id: string; staff_name: string; starts_on: string; ends_on: string; kind: string; note: string | null; status: string };
export type Attendance = { id: string; staff_id: string; staff_name: string; local_in: string; local_out: string | null; minutes: number | null; note: string | null };
export type Profile = { name: string; about: string | null; website: string | null; photos: { id: string; kind: string }[] };
export type Review = { id: string; branch_name: string; customer_name: string; author: string; rating: number; comment: string | null; reply: string | null; day: string };
export type Account = { email: string; full_name: string; phone: string; favorites: string[]; favorite_salons: { slug: string; name: string }[] };
export type Region = { code: string; name: string; phone: string; currency: string; timezone: string };
export type Regions = { countries: Region[]; currencies: { code: string; name: string }[]; can_register: boolean; email_ready: boolean };
export type Place = { label: string; latitude: number; longitude: number };
export type FoundService = { id: string; name: string; price: string; duration_minutes: number };
export type Found = {
  slug: string; salon_name: string; branch_id: string; branch_name: string; address: string | null; city: string | null; country_code: string;
  latitude: number | null; longitude: number | null; distance_km: number | null; logo_id: string | null; rating: number | null; reviews: number;
  open_now: boolean; currency_code: string; services: FoundService[]; slots: string[];
};
export type SalonPage = {
  slug: string; name: string; about: string | null; website: string | null; currency_code: string; logo_id: string | null; gallery: string[];
  rating: number | null; review_count: number; services: FoundService[];
  branches: { id: string; name: string; phone: string | null; whatsapp: string | null; address: string | null; city: string | null; latitude: number | null; longitude: number | null; timezone_id: string; hours: DayHours[]; special_days: string[]; open_now: boolean; rating: number | null; reviews: number }[];
  reviews: { author: string; rating: number; comment: string | null; reply: string | null; branch_name: string; day: string }[];
};
export type SalonRow = { id: string; name: string; slug: string; status: string; country_code: string; created_on: string; owner_name: string | null; owner_email: string | null; branches: number; appointments: number; online: boolean };
export type Chat = { id: string; name: string; phone: string | null; customer_id: string | null; unread: number; last_text: string | null; last_message_at: string | null; can_write: boolean; opted_out: boolean };
export type ChatMessage = { id: string; mine: boolean; kind: string; body: string; status: string; error: string | null; media_type: string | null; sender: string | null; created_at: string };
export type WhatsAppConnection = {
  connected: boolean; webhook_url: string; verify_token: string; webhook_ready: boolean; needs_app_secret: boolean; phone_number_id: string; waba_id: string; display_phone: string;
  language: string; enabled: boolean; customer_messages: boolean; staff_alerts: boolean; has_app_secret: boolean; last_webhook_at: string | null; last_error: string | null;
};
export type TemplateState = { kind: string; status: string; reason: string | null; text: string };
export type MyAppointment = {
  id: string; local_start: string; local_end: string; customer_name: string; customer_phone: string | null; visits: number; services: string[];
  status: string; next_statuses: string[]; notes: string | null; customer_notes: string | null; chat_id: string | null;
};
export type MyDayData = { name: string; branch_name: string; today: string; hours: { opens: string; closes: string } | null; clocked_in_since: string | null; appointments: MyAppointment[] };
export type MyLeave = { id: string; starts_on: string; ends_on: string; kind: string; note: string | null; status: string };
export type Alerts = { unread: number; leave_requests: number };
export type PlatformSummary = { active: number; suspended: number; new_this_month: number; appointments: number; new_enquiries: number };
export type Enquiry = { id: string; name: string; phone: string | null; email: string | null; salon: string | null; message: string; status: string; created_at: string };
