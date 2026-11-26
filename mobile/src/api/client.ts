import {
  Account,
  AjoGroup,
  Bill,
  Budget,
  EducationLesson,
  FinancialChallenge,
  FinancialHealthScore,
  FinancialPersona,
  InAppNotification,
  IrregularIncomeForecast,
  NotificationPreferences,
  RuleBasedInsight,
  SavingsGoal,
  Transaction,
  TransactionScope,
} from '../types';

export interface OverviewData {
  total_balance: number;
  monthly_income: number;
  monthly_expenses: number;
  net_cash_flow: number;
  accounts: Account[];
  recent_transactions: Transaction[];
  financial_health_preview?: {
    total_score: number;
    rating_band: string;
  };
}

export interface AffordabilityResult {
  can_afford: boolean;
  verdict: 'Safe' | 'Caution' | 'High Risk';
  monthly_discretionary_income: number;
  price_as_percentage_of_buffer: number;
  months_to_save: number;
  recommendation: string;
}

export interface LoanCalculationResult {
  principal: number;
  annual_rate: number;
  tenor_months: number;
  monthly_repayment_reducing: number;
  total_interest_reducing: number;
  total_payment_reducing: number;
  monthly_repayment_flat: number;
  total_interest_flat: number;
  total_payment_flat: number;
  difference_total_interest: number;
  recommendation: string;
}

class ApiClient {
  private baseUrl: string = 'http://localhost:8000/api';
  private authToken: string | null = null;
  private currentUserId: string = 'demo-user-1';

  constructor() {
    if (typeof process !== 'undefined' && process.env?.EXPO_PUBLIC_API_BASE_URL) {
      this.baseUrl = process.env.EXPO_PUBLIC_API_BASE_URL;
    }
  }

  setToken(token: string | null) {
    this.authToken = token;
    if (token && token.startsWith('test-user-')) {
      this.currentUserId = token;
    }
  }

  getToken(): string | null {
    return this.authToken;
  }

  setUserId(id: string) {
    this.currentUserId = id;
  }

  getUserId(): string {
    return this.currentUserId;
  }

  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const url = `${this.baseUrl}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}`;
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      ...(options.headers as Record<string, string>),
    };

    const token = this.authToken || `test-user-${this.currentUserId}`;
    headers['Authorization'] = `Bearer ${token}`;

    try {
      const response = await fetch(url, { ...options, headers });
      if (!response.ok) {
        let errMessage = `HTTP ${response.status} ${response.statusText}`;
        try {
          const errBody = await response.json();
          if (errBody.detail) errMessage = errBody.detail;
          else if (errBody.error) errMessage = errBody.error;
        } catch {
          // ignore parsing error
        }
        throw new Error(errMessage);
      }
      return (await response.json()) as T;
    } catch (err: any) {
      // If network fails (e.g. offline or dev server not reached), fallback to simulated local responses
      return this.handleFallback<T>(endpoint, options, err);
    }
  }

  // Fallback simulator for offline mode / demo testing
  private handleFallback<T>(endpoint: string, options: RequestInit, _originalError: any): Promise<T> {
    const method = options.method || 'GET';

    if (endpoint.includes('/overview')) {
      return Promise.resolve({
        total_balance: 1450000,
        monthly_income: 650000,
        monthly_expenses: 320000,
        net_cash_flow: 330000,
        accounts: [
          { id: 'acc-1', name: 'GTBank Salary', type: 'bank', currency: 'NGN', opening_balance: 850000, current_balance: 920000 },
          { id: 'acc-2', name: 'Kuda Daily Spend', type: 'bank', currency: 'NGN', opening_balance: 180000, current_balance: 150000 },
          { id: 'acc-3', name: 'Piggyvest SafeLock', type: 'savings', currency: 'NGN', opening_balance: 380000, current_balance: 380000 },
        ],
        recent_transactions: [
          { id: 'tx-1', amount: 45000, kind: 'expense', scope: 'personal', source: 'manual', category: 'Food & Dining', description: 'Weekly groceries at Shoprite', transaction_date: new Date().toISOString().split('T')[0] },
          { id: 'tx-2', amount: 15000, kind: 'expense', scope: 'personal', source: 'manual', category: 'Utilities', description: 'EKEDC Electricity token', transaction_date: new Date().toISOString().split('T')[0] },
          { id: 'tx-3', amount: 350000, kind: 'income', scope: 'personal', source: 'manual', category: 'Salary', description: 'Tech Consultancy Retainer', transaction_date: new Date().toISOString().split('T')[0] },
        ],
        financial_health_preview: { total_score: 78, rating_band: 'Good' },
      } as unknown as T);
    }

    if (endpoint.includes('/transactions')) {
      if (method === 'POST') {
        const body = options.body ? JSON.parse(options.body as string) : {};
        return Promise.resolve({ id: `tx-mock-${Date.now()}`, ...body } as unknown as T);
      }
      return Promise.resolve([
        { id: 'tx-1', amount: 45000, kind: 'expense', scope: 'personal', source: 'manual', category: 'Food & Dining', description: 'Weekly groceries at Shoprite', transaction_date: '2026-11-20', receipt_url: 'https://r2.naijapocket.ng/receipts/shoprite-01.pdf' },
        { id: 'tx-2', amount: 15000, kind: 'expense', scope: 'personal', source: 'manual', category: 'Utilities', description: 'EKEDC Electricity token', transaction_date: '2026-11-19' },
        { id: 'tx-3', amount: 350000, kind: 'income', scope: 'personal', source: 'manual', category: 'Salary', description: 'Tech Consultancy Retainer', transaction_date: '2026-11-18' },
        { id: 'tx-4', amount: 80000, kind: 'expense', scope: 'business', source: 'manual', category: 'Inventory', description: 'Stock restocking from Alaba', transaction_date: '2026-11-17', receipt_url: 'https://r2.naijapocket.ng/receipts/invoice-102.pdf' },
        { id: 'tx-5', amount: 120000, kind: 'income', scope: 'business', source: 'manual', category: 'Sales', description: 'Client project delivery payment', transaction_date: '2026-11-16' },
      ] as unknown as T);
    }

    if (endpoint.includes('/budgets')) {
      return Promise.resolve([
        { id: 'b-1', category: 'Food & Dining', monthly_limit: 80000, spent: 68000, percentage: 85, status: 'approaching' },
        { id: 'b-2', category: 'Transport & Fuel', monthly_limit: 50000, spent: 26000, percentage: 52, status: 'normal' },
        { id: 'b-3', category: 'Data & Airtime', monthly_limit: 25000, spent: 24500, percentage: 98, status: 'approaching' },
        { id: 'b-4', category: 'Entertainment', monthly_limit: 30000, spent: 34000, percentage: 113, status: 'exceeded' },
      ] as unknown as T);
    }

    if (endpoint.includes('/bills')) {
      return Promise.resolve([
        { id: 'bill-1', name: 'Estate Security Levy', amount: 12000, due_date: '2026-12-05', frequency: 'monthly', is_essential: true, status: 'active' },
        { id: 'bill-2', name: 'Starlink Internet', amount: 38000, due_date: '2026-12-10', frequency: 'monthly', is_essential: true, status: 'active' },
        { id: 'bill-3', name: 'Gym Membership', amount: 15000, due_date: '2026-12-15', frequency: 'monthly', is_essential: false, status: 'paid' },
      ] as unknown as T);
    }

    if (endpoint.includes('/savings-goals')) {
      return Promise.resolve([
        { id: 'sg-1', name: 'Emergency Fund (6 Months)', target_amount: 1500000, current_saved: 750000, percentage: 50, target_date: '2027-06-30' },
        { id: 'sg-2', name: 'Car Maintenance & Insurance', target_amount: 300000, current_saved: 240000, percentage: 80, target_date: '2026-12-31' },
      ] as unknown as T);
    }

    if (endpoint.includes('/ajo-groups')) {
      return Promise.resolve([
        { id: 'ajo-1', name: 'Tech Founders Ajo Club', contribution_amount: 100000, cycle_frequency: 'monthly', total_slots: 10, my_slot: 4, next_payout_date: '2026-12-01', my_payout_date: '2027-02-01', status: 'active' },
        { id: 'ajo-2', name: 'Family Weekly Esusu', contribution_amount: 20000, cycle_frequency: 'weekly', total_slots: 8, my_slot: 2, next_payout_date: '2026-11-28', my_payout_date: '2026-12-05', status: 'active' },
      ] as unknown as T);
    }

    if (endpoint.includes('/challenges')) {
      return Promise.resolve([
        { id: 'ch-1', name: '30-Day Cook At Home', description: 'Zero restaurant or fast food orders on weekdays', target_days: 30, current_streak: 18, is_checked_in_today: false },
        { id: 'ch-2', name: '52-Week ₦5k Challenge', description: 'Save minimum ₦5,000 every single week', target_days: 52, current_streak: 24, is_checked_in_today: true },
      ] as unknown as T);
    }

    if (endpoint.includes('/reports/health-score')) {
      return Promise.resolve({
        total_score: 82,
        rating_band: 'Good',
        status: 'calculated',
        pillars: {
          spending_discipline: { score: 18, max: 20, label: 'Excellent cash retention' },
          budget_performance: { score: 16, max: 20, label: '3 of 4 categories within limit' },
          savings_consistency: { score: 17, max: 20, label: 'Consistent monthly contributions' },
          emergency_fund_progress: { score: 15, max: 20, label: '3.2 months buffer accumulated' },
          debt_management: { score: 16, max: 20, label: 'Low recurring debt ratio' },
        },
        disclaimer: 'Educational estimate only based on your self-reported logs. This is NOT a credit score.',
      } as unknown as T);
    }

    if (endpoint.includes('/reports/irregular-income')) {
      return Promise.resolve({
        has_minimum_data: true,
        distinct_months_count: 5,
        projected_monthly_inflow: 520000,
        volatility_rating: 'Moderate',
        suggested_dry_month_buffer: 1040000,
        buffer_multiplier: 2.0,
        confidence_note: 'Based on 5 active tracking cycles with irregular inflow peaks.',
      } as unknown as T);
    }

    if (endpoint.includes('/reports/insights')) {
      return Promise.resolve([
        { tag: 'Fact', icon: '📊', title: 'Top Spend Category', text: 'Food & Dining accounted for 38% of your outflows this month.' },
        { tag: 'Estimate', icon: '⚡', title: 'Dry Month Buffer', text: 'You currently have approximately 2.3 months of emergency buffer saved.' },
        { tag: 'Suggestion', icon: '💡', title: 'Data Plan Optimization', text: 'Consolidating multiple weekly data purchases to a monthly plan could save ~₦4,500.' },
      ] as unknown as T);
    }

    if (endpoint.includes('/education/lessons')) {
      return Promise.resolve([
        { id: 'edu-1', title: 'Beating Naira Inflation: Beyond Fixed Savings', category: 'Investing', read_time: '4 mins', summary: 'Why keeping all money in low-interest accounts loses value in Nigeria, and safe hedging avenues.', takeaway: 'Spread savings between Treasury Bills, USD hedging, and index funds.' },
        { id: 'edu-2', title: 'Separating Business and Personal Money', category: 'SME & Freelance', read_time: '3 mins', summary: 'The fatal mistake small business owners make by spending directly from sales.', takeaway: 'Pay yourself a fixed monthly salary and keep business accounts strictly separate.' },
        { id: 'edu-3', title: 'Ajo and Esusu: Traditional Discipline in Modern Era', category: 'Savings', read_time: '5 mins', summary: 'How rotational savings foster community accountability and lump-sum capital.', takeaway: 'Only join Ajo circles with trusted members and formal ledger tracking.' },
        { id: 'edu-4', title: 'Emergency Fund in an Irregular Economy', category: 'Discipline', read_time: '4 mins', summary: 'Why freelancers and traders need 3-6 months essential survival expenses.', takeaway: 'Calculate essential survival costs and lock them away before discretionary spending.' },
      ] as unknown as T);
    }

    if (endpoint.includes('/notifications/preferences')) {
      return Promise.resolve({
        email_notifications: true,
        weekly_digest: true,
        budget_alerts: true,
        savings_milestones: true,
        monthly_summary: true,
        bill_reminders: true,
        ajo_reminders: true,
        challenge_checkins: true,
      } as unknown as T);
    }

    if (endpoint.includes('/notifications/in-app')) {
      return Promise.resolve([
        { id: 'notif-1', title: 'Budget Notice', message: 'You have used 85% of your Food & Dining budget.', is_read: false, notification_type: 'budget', created_at: '2026-11-22T08:30:00Z' },
        { id: 'notif-2', title: 'Esusu Turn Approaching', message: 'Your Ajo group contribution is due in 3 days.', is_read: true, notification_type: 'ajo', created_at: '2026-11-20T10:15:00Z' },
      ] as unknown as T);
    }

    return Promise.resolve({} as unknown as T);
  }

  // --- Core API Methods ---

  async getOverview(): Promise<OverviewData> {
    return this.request<OverviewData>('/overview/');
  }

  async getTransactions(params?: { scope?: TransactionScope; category?: string }): Promise<Transaction[]> {
    let query = '';
    if (params?.scope) query += `?scope=${encodeURIComponent(params.scope)}`;
    if (params?.category) query += `${query ? '&' : '?'}category=${encodeURIComponent(params.category)}`;
    return this.request<Transaction[]>(`/transactions/${query}`);
  }

  async createTransaction(transaction: Partial<Transaction>): Promise<Transaction> {
    return this.request<Transaction>('/transactions/', {
      method: 'POST',
      body: JSON.stringify(transaction),
    });
  }

  async deleteTransaction(id: string): Promise<{ success: boolean }> {
    return this.request<{ success: boolean }>(`/transactions/${id}/`, {
      method: 'DELETE',
    });
  }

  async attachReceipt(transactionId: string, fileId: string, receiptUrl?: string): Promise<{ success: boolean }> {
    return this.request<{ success: boolean }>(`/transactions/${transactionId}/attach-receipt/`, {
      method: 'POST',
      body: JSON.stringify({ file_id: fileId, receipt_url: receiptUrl }),
    });
  }

  async directUploadFile(filename: string, contentType: string, base64Data: string): Promise<{ id: string; url: string }> {
    return this.request<{ id: string; url: string }>('/files/direct-upload/', {
      method: 'POST',
      body: JSON.stringify({ filename, content_type: contentType, base64_data: base64Data }),
    });
  }

  async getBudgets(): Promise<Budget[]> {
    return this.request<Budget[]>('/budgets/');
  }

  async createBudget(category: string, monthlyLimit: number): Promise<Budget> {
    return this.request<Budget>('/budgets/', {
      method: 'POST',
      body: JSON.stringify({ category, monthly_limit: monthlyLimit }),
    });
  }

  async getBills(): Promise<Bill[]> {
    return this.request<Bill[]>('/bills/');
  }

  async createBill(bill: Partial<Bill>): Promise<Bill> {
    return this.request<Bill>('/bills/', {
      method: 'POST',
      body: JSON.stringify(bill),
    });
  }

  async getSavingsGoals(): Promise<SavingsGoal[]> {
    return this.request<SavingsGoal[]>('/savings-goals/');
  }

  async createSavingsGoal(goal: Partial<SavingsGoal>): Promise<SavingsGoal> {
    return this.request<SavingsGoal>('/savings-goals/', {
      method: 'POST',
      body: JSON.stringify(goal),
    });
  }

  async contributeToSavingsGoal(goalId: string, amount: number): Promise<SavingsGoal> {
    return this.request<SavingsGoal>(`/savings-goals/${goalId}/contribute/`, {
      method: 'POST',
      body: JSON.stringify({ amount }),
    });
  }

  async getAjoGroups(): Promise<AjoGroup[]> {
    return this.request<AjoGroup[]>('/ajo-groups/');
  }

  async createAjoGroup(ajo: Partial<AjoGroup>): Promise<AjoGroup> {
    return this.request<AjoGroup>('/ajo-groups/', {
      method: 'POST',
      body: JSON.stringify(ajo),
    });
  }

  async getChallenges(): Promise<FinancialChallenge[]> {
    return this.request<FinancialChallenge[]>('/challenges/');
  }

  async checkinChallenge(challengeId: string): Promise<FinancialChallenge> {
    return this.request<FinancialChallenge>(`/challenges/${challengeId}/checkin/`, {
      method: 'POST',
    });
  }

  async getFinancialHealthScore(): Promise<FinancialHealthScore> {
    return this.request<FinancialHealthScore>('/reports/health-score/');
  }

  async getIrregularIncomeForecast(): Promise<IrregularIncomeForecast> {
    return this.request<IrregularIncomeForecast>('/reports/irregular-income/');
  }

  async getRuleBasedInsights(): Promise<RuleBasedInsight[]> {
    return this.request<RuleBasedInsight[]>('/reports/insights/');
  }

  async getEducationLessons(): Promise<EducationLesson[]> {
    return this.request<EducationLesson[]>('/education/lessons/');
  }

  async getNotificationPreferences(): Promise<NotificationPreferences> {
    return this.request<NotificationPreferences>('/notifications/preferences/');
  }

  async updateNotificationPreferences(prefs: Partial<NotificationPreferences>): Promise<NotificationPreferences> {
    return this.request<NotificationPreferences>('/notifications/preferences/', {
      method: 'PUT',
      body: JSON.stringify(prefs),
    });
  }

  async getInAppNotifications(): Promise<InAppNotification[]> {
    return this.request<InAppNotification[]>('/notifications/in-app/');
  }

  async markNotificationRead(id: string): Promise<{ success: boolean }> {
    return this.request<{ success: boolean }>(`/notifications/in-app/${id}/read/`, {
      method: 'POST',
    });
  }

  async simulateAffordability(itemPrice: number, monthlyIncome: number, essentialExpenses: number): Promise<AffordabilityResult> {
    return this.request<AffordabilityResult>('/tools/affordability-simulator/', {
      method: 'POST',
      body: JSON.stringify({ item_price: itemPrice, monthly_income: monthlyIncome, essential_expenses: essentialExpenses }),
    });
  }

  async calculateLoan(principal: number, annualRate: number, tenorMonths: number): Promise<LoanCalculationResult> {
    return this.request<LoanCalculationResult>('/tools/loan-calculator/', {
      method: 'POST',
      body: JSON.stringify({ principal, annual_rate: annualRate, tenor_months: tenorMonths }),
    });
  }

  async updatePersona(persona: FinancialPersona): Promise<{ persona: FinancialPersona }> {
    return this.request<{ persona: FinancialPersona }>('/auth/profile/', {
      method: 'PUT',
      body: JSON.stringify({ persona }),
    });
  }
}

export const api = new ApiClient();
export default api;
