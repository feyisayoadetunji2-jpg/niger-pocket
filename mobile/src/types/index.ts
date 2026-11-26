export type FinancialPersona =
  | 'general'
  | 'salary_earner'
  | 'freelancer'
  | 'trader'
  | 'business_owner'
  | 'student';

export type TransactionKind =
  | 'income'
  | 'expense'
  | 'transfer'
  | 'savings_contribution'
  | 'refund'
  | 'adjustment';

export type TransactionScope = 'personal' | 'business';

export interface Transaction {
  id: string;
  user_id?: string;
  account_id?: string;
  destination_account_id?: string;
  amount: number;
  kind: TransactionKind;
  scope: TransactionScope;
  source: 'manual' | 'statement_import' | 'cash' | 'system_adjustment';
  category: string;
  description: string;
  payment_method?: string;
  notes?: string;
  receipt_file_id?: string;
  receipt_url?: string;
  transaction_date: string;
  created_at?: string;
}

export interface Account {
  id: string;
  name: string;
  type: 'bank' | 'cash' | 'savings' | 'business_cash' | 'other';
  currency: string;
  opening_balance: number;
  current_balance?: number;
}

export interface Budget {
  id: string;
  category: string;
  monthly_limit: number;
  spent: number;
  month?: string;
  percentage?: number;
  status?: 'normal' | 'approaching' | 'exceeded';
}

export interface Bill {
  id: string;
  name: string;
  amount: number;
  due_date: string;
  frequency: 'weekly' | 'monthly' | 'yearly';
  category?: string;
  is_essential: boolean;
  status?: 'active' | 'paid' | 'overdue';
}

export interface SavingsGoal {
  id: string;
  name: string;
  target_amount: number;
  current_saved: number;
  target_date?: string;
  percentage?: number;
}

export interface AjoGroup {
  id: string;
  name: string;
  contribution_amount: number;
  cycle_frequency: 'daily' | 'weekly' | 'monthly';
  total_slots: number;
  my_slot: number;
  next_payout_date?: string;
  my_payout_date?: string;
  status: 'active' | 'completed';
}

export interface FinancialChallenge {
  id: string;
  name: string;
  description: string;
  target_days: number;
  current_streak: number;
  last_checkin_date?: string;
  is_checked_in_today?: boolean;
}

export interface FinancialHealthScore {
  total_score: number;
  rating_band: 'Excellent' | 'Good' | 'Fair' | 'Needs Attention' | 'Insufficient Data';
  status: 'calculated' | 'insufficient_data';
  pillars: {
    spending_discipline: { score: number; max: number; label: string };
    budget_performance: { score: number; max: number; label: string };
    savings_consistency: { score: number; max: number; label: string };
    emergency_fund_progress: { score: number; max: number; label: string };
    debt_management: { score: number; max: number; label: string };
  };
  disclaimer: string;
}

export interface IrregularIncomeForecast {
  has_minimum_data: boolean;
  distinct_months_count: number;
  projected_monthly_inflow: number;
  volatility_rating: 'Low' | 'Moderate' | 'High' | 'Undetermined';
  suggested_dry_month_buffer: number;
  buffer_multiplier: number;
  confidence_note: string;
}

export interface RuleBasedInsight {
  tag: 'Fact' | 'Estimate' | 'Suggestion';
  icon: string;
  title: string;
  text: string;
}

export interface EducationLesson {
  id: string;
  title: string;
  category: string;
  read_time: string;
  summary: string;
  takeaway: string;
  content?: string;
}

export interface NotificationPreferences {
  email_notifications: boolean;
  weekly_digest: boolean;
  budget_alerts: boolean;
  savings_milestones: boolean;
  monthly_summary: boolean;
  bill_reminders: boolean;
  ajo_reminders: boolean;
  challenge_checkins: boolean;
}

export interface InAppNotification {
  id: string;
  title: string;
  message: string;
  is_read: boolean;
  notification_type: string;
  created_at: string;
}

// Phase E1: External Economic Context Types
export type IndicatorFreshnessStatus = 'fresh' | 'stale' | 'unavailable';

export interface EconomicRateCard {
  value: number | string | null;
  unit: string;
  as_of: string;
  fetched_at: string;
  source: string;
  status: IndicatorFreshnessStatus;
  indicator_code?: string;
  name?: string;
  category?: string;
  cadence?: string;
  last_known_value?: number | string | null;
  last_known_as_of?: string | null;
  display_message: string;
  note?: string;
  is_current?: boolean;
}

export interface ForexRatesResponse {
  official: Record<string, EconomicRateCard>;
  parallel: Record<string, EconomicRateCard>;
  spread_usd?: number | null;
  status: IndicatorFreshnessStatus;
  disclaimer: string;
  retrieved_at: string;
}

export interface MacroIndicatorsResponse {
  country: string;
  inflation: EconomicRateCard;
  mpr: EconomicRateCard;
  gdp: EconomicRateCard;
  status: IndicatorFreshnessStatus;
  retrieved_at: string;
}

export interface CommoditiesResponse {
  commodities: {
    brent_crude: EconomicRateCard;
    gold: EconomicRateCard;
  };
  status: IndicatorFreshnessStatus;
  retrieved_at: string;
}

export interface EconomicContextSummary {
  forex: ForexRatesResponse;
  macro: {
    inflation: EconomicRateCard;
    mpr: EconomicRateCard;
    gdp: EconomicRateCard;
    status: IndicatorFreshnessStatus;
  };
  crypto: Array<{
    symbol: string;
    name: string;
    price_usd: number | null;
    price_ngn: number | null;
    status: IndicatorFreshnessStatus;
    rate_card: EconomicRateCard;
  }>;
  commodities: {
    brent_crude: EconomicRateCard;
    gold: EconomicRateCard;
  };
  generated_at: string;
  registry_health: 'healthy' | 'degraded' | 'unavailable';
}

// Phase N1: Live Market News & Wire Types
export interface NewsArticleItem {
  id: string;
  title: string;
  short_excerpt: string;
  source: string;
  url: string;
  link_attributes: string;
  published_at: string;
  category_slug: string;
  category_name: string;
  tags: string[];
  dedupe_hash: string;
  view_count: number;
  featured: boolean;
  is_nigeria_relevant: boolean;
  trending_score: number;
  licence_note: string;
}

export interface NewsWireResponse {
  articles: NewsArticleItem[];
  page: number;
  limit: number;
  total: number;
  total_pages: number;
  tab: 'live' | 'featured' | 'latest' | 'trending' | 'all';
  category: string | null;
  search: string | null;
  is_stale: boolean;
  stale_banner: string | null;
  last_successful_refresh_at: string;
  live_window_hours: number;
  trending_formula: string;
  domains: Array<{ slug: string; name: string; count: number }>;
}


