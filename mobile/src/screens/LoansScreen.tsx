import React, { useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TextInput,
  Pressable,
  ActivityIndicator,
} from 'react-native';
import { colors } from '../theme/colors';
import { formatNaira } from '../components/MetricCard';
import { api, AffordabilityResult, LoanCalculationResult } from '../api/client';

export const LoansScreen: React.FC = () => {
  const [activeSubTab, setActiveSubTab] = useState<'affordability' | 'loan_calc'>('affordability');

  // Purchase Simulator State
  const [itemPrice, setItemPrice] = useState('450000');
  const [monthlyIncome, setMonthlyIncome] = useState('650000');
  const [essentialExpenses, setEssentialExpenses] = useState('320000');
  const [affordResult, setAffordResult] = useState<AffordabilityResult | null>(null);
  const [simLoading, setSimLoading] = useState(false);

  // Loan Calculator State
  const [principal, setPrincipal] = useState('1000000');
  const [annualRate, setAnnualRate] = useState('24');
  const [tenorMonths, setTenorMonths] = useState('12');
  const [loanResult, setLoanResult] = useState<LoanCalculationResult | null>(null);
  const [calcLoading, setCalcLoading] = useState(false);

  const handleSimulatePurchase = async () => {
    setSimLoading(true);
    try {
      const res = await api.simulateAffordability(
        parseFloat(itemPrice) || 0,
        parseFloat(monthlyIncome) || 0,
        parseFloat(essentialExpenses) || 0
      );
      setAffordResult(res);
    } catch (err) {
      // Local fallback calculation if offline
      const price = parseFloat(itemPrice) || 0;
      const inc = parseFloat(monthlyIncome) || 0;
      const ess = parseFloat(essentialExpenses) || 0;
      const buffer = Math.max(inc - ess, 0);
      const verdict = price <= buffer * 0.3 ? 'Safe' : price <= buffer ? 'Caution' : 'High Risk';
      setAffordResult({
        can_afford: verdict !== 'High Risk',
        verdict,
        monthly_discretionary_income: buffer,
        price_as_percentage_of_buffer: buffer > 0 ? Math.round((price / buffer) * 100) : 100,
        months_to_save: buffer > 0 ? Math.ceil(price / (buffer * 0.4)) : 12,
        recommendation:
          verdict === 'Safe'
            ? 'This purchase is within your safe 30% discretionary margin without denting your emergency savings.'
            : verdict === 'Caution'
            ? 'This purchase consumes most of your discretionary buffer. Consider spreading over 2-3 months.'
            : 'Purchasing this immediately risks depleting your essential emergency reserves.',
      });
    } finally {
      setSimLoading(false);
    }
  };

  const handleCalculateLoan = async () => {
    setCalcLoading(true);
    try {
      const res = await api.calculateLoan(
        parseFloat(principal) || 0,
        parseFloat(annualRate) || 0,
        parseFloat(tenorMonths) || 12
      );
      setLoanResult(res);
    } catch (err) {
      // Local fallback calculation if offline
      const p = parseFloat(principal) || 0;
      const r = (parseFloat(annualRate) || 24) / 100;
      const n = parseFloat(tenorMonths) || 12;
      const monthlyFlatInterest = (p * r * (n / 12)) / n;
      const flatMonthly = p / n + monthlyFlatInterest;
      const totalFlatInterest = monthlyFlatInterest * n;

      const monthlyR = r / 12;
      const reducingMonthly =
        monthlyR > 0 ? (p * monthlyR * Math.pow(1 + monthlyR, n)) / (Math.pow(1 + monthlyR, n) - 1) : p / n;
      const totalReducingInterest = reducingMonthly * n - p;

      setLoanResult({
        principal: p,
        annual_rate: r * 100,
        tenor_months: n,
        monthly_repayment_reducing: Math.round(reducingMonthly),
        total_interest_reducing: Math.round(totalReducingInterest),
        total_payment_reducing: Math.round(p + totalReducingInterest),
        monthly_repayment_flat: Math.round(flatMonthly),
        total_interest_flat: Math.round(totalFlatInterest),
        total_payment_flat: Math.round(p + totalFlatInterest),
        difference_total_interest: Math.round(totalFlatInterest - totalReducingInterest),
        recommendation: `Reducing balance saves you approximately ${formatNaira(
          Math.max(totalFlatInterest - totalReducingInterest, 0)
        )} compared to flat rate lenders common among Nigerian loan apps.`,
      });
    } finally {
      setCalcLoading(false);
    }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      {/* Sub Tab Switcher */}
      <View style={styles.tabBar}>
        <Pressable
          style={[styles.tabBtn, activeSubTab === 'affordability' && styles.tabBtnActive]}
          onPress={() => setActiveSubTab('affordability')}
        >
          <Text
            style={[styles.tabBtnText, activeSubTab === 'affordability' && styles.tabBtnTextActive]}
          >
            🤔 Can I Afford It?
          </Text>
        </Pressable>
        <Pressable
          style={[styles.tabBtn, activeSubTab === 'loan_calc' && styles.tabBtnActive]}
          onPress={() => setActiveSubTab('loan_calc')}
        >
          <Text
            style={[styles.tabBtnText, activeSubTab === 'loan_calc' && styles.tabBtnTextActive]}
          >
            ⚖️ Loan Comparison
          </Text>
        </Pressable>
      </View>

      {/* Affordability Purchase Simulator */}
      {activeSubTab === 'affordability' ? (
        <View>
          <View style={styles.card}>
            <Text style={styles.cardTitle}>Purchase Decision Simulator</Text>
            <Text style={styles.cardDesc}>
              Before buying that gadget, generator, or flight, check how it impacts your monthly survival buffer.
            </Text>

            <View style={styles.inputGroup}>
              <Text style={styles.label}>Item / Service Price in ₦</Text>
              <TextInput
                style={styles.input}
                keyboardType="numeric"
                value={itemPrice}
                onChangeText={setItemPrice}
                placeholder="e.g. 450000"
                placeholderTextColor={colors.textLight}
              />
            </View>

            <View style={styles.inputGroup}>
              <Text style={styles.label}>Monthly Inflow / Income in ₦</Text>
              <TextInput
                style={styles.input}
                keyboardType="numeric"
                value={monthlyIncome}
                onChangeText={setMonthlyIncome}
                placeholder="e.g. 650000"
                placeholderTextColor={colors.textLight}
              />
            </View>

            <View style={styles.inputGroup}>
              <Text style={styles.label}>Monthly Essential Survival Expenses in ₦</Text>
              <TextInput
                style={styles.input}
                keyboardType="numeric"
                value={essentialExpenses}
                onChangeText={setEssentialExpenses}
                placeholder="e.g. 320000"
                placeholderTextColor={colors.textLight}
              />
            </View>

            <Pressable
              style={styles.calcBtn}
              onPress={handleSimulatePurchase}
              disabled={simLoading}
            >
              {simLoading ? (
                <ActivityIndicator color="#FFFFFF" />
              ) : (
                <Text style={styles.calcBtnText}>Analyze Affordability</Text>
              )}
            </Pressable>
          </View>

          {affordResult && (
            <View
              style={[
                styles.resultCard,
                {
                  borderColor:
                    affordResult.verdict === 'Safe'
                      ? colors.secondary
                      : affordResult.verdict === 'Caution'
                      ? colors.warning
                      : colors.danger,
                },
              ]}
            >
              <View style={styles.verdictRow}>
                <Text style={styles.verdictLabel}>Decision Verdict:</Text>
                <View
                  style={[
                    styles.verdictBadge,
                    {
                      backgroundColor:
                        affordResult.verdict === 'Safe'
                          ? colors.secondaryLight
                          : affordResult.verdict === 'Caution'
                          ? colors.warningLight
                          : colors.dangerLight,
                    },
                  ]}
                >
                  <Text
                    style={[
                      styles.verdictBadgeText,
                      {
                        color:
                          affordResult.verdict === 'Safe'
                            ? colors.secondaryDark
                            : affordResult.verdict === 'Caution'
                            ? colors.warning
                            : colors.danger,
                      },
                    ]}
                  >
                    {affordResult.verdict.toUpperCase()}
                  </Text>
                </View>
              </View>

              <Text style={styles.recText}>{affordResult.recommendation}</Text>

              <View style={styles.resultGrid}>
                <View style={styles.resultCol}>
                  <Text style={styles.miniLabel}>Discretionary Income</Text>
                  <Text style={styles.resVal}>
                    {formatNaira(affordResult.monthly_discretionary_income)}
                  </Text>
                </View>
                <View style={styles.resultCol}>
                  <Text style={styles.miniLabel}>Buffer Consumed</Text>
                  <Text style={styles.resVal}>
                    {affordResult.price_as_percentage_of_buffer}%
                  </Text>
                </View>
                <View style={styles.resultCol}>
                  <Text style={styles.miniLabel}>Recommended Saving</Text>
                  <Text style={styles.resVal}>
                    {affordResult.months_to_save} Months
                  </Text>
                </View>
              </View>
            </View>
          )}
        </View>
      ) : (
        /* Dual Loan Calculator: Reducing Balance vs Flat Rate */
        <View>
          <View style={styles.card}>
            <Text style={styles.cardTitle}>Reducing Balance vs Flat Rate</Text>
            <Text style={styles.cardDesc}>
              Avoid predatory loan apps. Compare real amortized reducing balance against flat interest claims.
            </Text>

            <View style={styles.inputGroup}>
              <Text style={styles.label}>Loan Principal Amount in ₦</Text>
              <TextInput
                style={styles.input}
                keyboardType="numeric"
                value={principal}
                onChangeText={setPrincipal}
                placeholder="e.g. 1000000"
                placeholderTextColor={colors.textLight}
              />
            </View>

            <View style={styles.inputGroup}>
              <Text style={styles.label}>Annual Interest Rate (%)</Text>
              <TextInput
                style={styles.input}
                keyboardType="numeric"
                value={annualRate}
                onChangeText={setAnnualRate}
                placeholder="e.g. 24"
                placeholderTextColor={colors.textLight}
              />
            </View>

            <View style={styles.inputGroup}>
              <Text style={styles.label}>Tenor in Months</Text>
              <TextInput
                style={styles.input}
                keyboardType="numeric"
                value={tenorMonths}
                onChangeText={setTenorMonths}
                placeholder="e.g. 12"
                placeholderTextColor={colors.textLight}
              />
            </View>

            <Pressable
              style={styles.calcBtn}
              onPress={handleCalculateLoan}
              disabled={calcLoading}
            >
              {calcLoading ? (
                <ActivityIndicator color="#FFFFFF" />
              ) : (
                <Text style={styles.calcBtnText}>Compare Loan Structures</Text>
              )}
            </Pressable>
          </View>

          {loanResult && (
            <View style={styles.loanResultCard}>
              <Text style={styles.loanResultTitle}>Amortization Comparison</Text>

              <View style={styles.loanCompareRow}>
                {/* Reducing Balance Column */}
                <View style={[styles.loanCol, { borderColor: colors.secondary }]}>
                  <Text style={[styles.loanColTitle, { color: colors.secondaryDark }]}>
                    Reducing Balance
                  </Text>
                  <Text style={styles.loanColSub}>(Fair Banking Method)</Text>
                  <Text style={styles.loanMetricLabel}>Monthly Repayment</Text>
                  <Text style={styles.loanMetricVal}>
                    {formatNaira(loanResult.monthly_repayment_reducing)}
                  </Text>
                  <Text style={styles.loanMetricLabel}>Total Interest</Text>
                  <Text style={styles.loanMetricVal}>
                    {formatNaira(loanResult.total_interest_reducing)}
                  </Text>
                </View>

                {/* Flat Rate Column */}
                <View style={[styles.loanCol, { borderColor: colors.danger }]}>
                  <Text style={[styles.loanColTitle, { color: colors.danger }]}>
                    Flat Rate Method
                  </Text>
                  <Text style={styles.loanColSub}>(Loan App Traps)</Text>
                  <Text style={styles.loanMetricLabel}>Monthly Repayment</Text>
                  <Text style={styles.loanMetricVal}>
                    {formatNaira(loanResult.monthly_repayment_flat)}
                  </Text>
                  <Text style={styles.loanMetricLabel}>Total Interest</Text>
                  <Text style={styles.loanMetricVal}>
                    {formatNaira(loanResult.total_interest_flat)}
                  </Text>
                </View>
              </View>

              <View style={styles.loanNoticeBox}>
                <Text style={styles.loanNoticeText}>
                  💡 {loanResult.recommendation}
                </Text>
              </View>
            </View>
          )}
        </View>
      )}
    </ScrollView>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: colors.bg,
  },
  content: {
    padding: 16,
    paddingBottom: 40,
  },
  tabBar: {
    flexDirection: 'row',
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 4,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: colors.border,
  },
  tabBtn: {
    flex: 1,
    paddingVertical: 10,
    alignItems: 'center',
    borderRadius: 8,
  },
  tabBtnActive: {
    backgroundColor: colors.primaryLight,
  },
  tabBtnText: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.textMuted,
  },
  tabBtnTextActive: {
    color: colors.primary,
    fontWeight: '800',
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: 16,
    padding: 18,
    borderWidth: 1,
    borderColor: colors.border,
    marginBottom: 16,
  },
  cardTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
  },
  cardDesc: {
    fontSize: 12,
    color: colors.textMuted,
    marginVertical: 6,
    lineHeight: 16,
  },
  inputGroup: {
    marginTop: 12,
  },
  label: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.textMuted,
    marginBottom: 4,
  },
  input: {
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 8,
    fontSize: 14,
    color: colors.text,
  },
  calcBtn: {
    backgroundColor: colors.primary,
    paddingVertical: 12,
    borderRadius: 10,
    alignItems: 'center',
    marginTop: 16,
  },
  calcBtnText: {
    color: '#FFFFFF',
    fontWeight: '800',
    fontSize: 13,
  },
  resultCard: {
    backgroundColor: colors.card,
    borderRadius: 16,
    padding: 16,
    borderWidth: 2,
    marginBottom: 16,
  },
  verdictRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 10,
  },
  verdictLabel: {
    fontSize: 13,
    fontWeight: '700',
    color: colors.text,
  },
  verdictBadge: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 6,
  },
  verdictBadgeText: {
    fontSize: 12,
    fontWeight: '900',
  },
  recText: {
    fontSize: 12,
    color: colors.text,
    lineHeight: 18,
    marginBottom: 14,
  },
  resultGrid: {
    flexDirection: 'row',
    gap: 8,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingTop: 10,
  },
  resultCol: {
    flex: 1,
  },
  miniLabel: {
    fontSize: 9,
    color: colors.textMuted,
    fontWeight: '700',
  },
  resVal: {
    fontSize: 13,
    fontWeight: '800',
    color: colors.text,
    marginTop: 2,
  },
  loanResultCard: {
    backgroundColor: colors.card,
    borderRadius: 16,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
  },
  loanResultTitle: {
    fontSize: 15,
    fontWeight: '800',
    color: colors.text,
    marginBottom: 12,
  },
  loanCompareRow: {
    flexDirection: 'row',
    gap: 10,
  },
  loanCol: {
    flex: 1,
    backgroundColor: colors.bg,
    borderRadius: 12,
    padding: 12,
    borderWidth: 1.5,
  },
  loanColTitle: {
    fontSize: 12,
    fontWeight: '800',
  },
  loanColSub: {
    fontSize: 9,
    color: colors.textMuted,
    marginBottom: 8,
  },
  loanMetricLabel: {
    fontSize: 10,
    color: colors.textMuted,
    marginTop: 6,
  },
  loanMetricVal: {
    fontSize: 13,
    fontWeight: '800',
    color: colors.text,
  },
  loanNoticeBox: {
    backgroundColor: colors.primaryLight,
    padding: 12,
    borderRadius: 10,
    marginTop: 14,
  },
  loanNoticeText: {
    fontSize: 11,
    color: colors.primaryDark,
    lineHeight: 16,
  },
});
