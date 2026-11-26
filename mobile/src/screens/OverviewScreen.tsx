import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  RefreshControl,
  Pressable,
  ActivityIndicator,
} from 'react-native';
import { colors } from '../theme/colors';
import { MetricCard, formatNaira } from '../components/MetricCard';
import { api, OverviewData } from '../api/client';

interface OverviewScreenProps {
  onNavigateTab: (tab: 'transactions' | 'budgets' | 'savings' | 'more') => void;
  onOpenQuickAdd: () => void;
}

export const OverviewScreen: React.FC<OverviewScreenProps> = ({
  onNavigateTab,
  onOpenQuickAdd,
}) => {
  const [data, setData] = useState<OverviewData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const loadData = async () => {
    try {
      const res = await api.getOverview();
      setData(res);
    } catch (err) {
      console.warn('Error loading overview:', err);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const onRefresh = () => {
    setRefreshing(true);
    loadData();
  };

  if (loading && !data) {
    return (
      <View style={styles.loadingContainer}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={styles.loadingText}>Syncing financial records...</Text>
      </View>
    );
  }

  const balance = data?.total_balance ?? 0;
  const income = data?.monthly_income ?? 0;
  const expenses = data?.monthly_expenses ?? 0;
  const netCashFlow = data?.net_cash_flow ?? (income - expenses);

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      {/* Primary Net Balance Hero Card */}
      <View style={styles.heroCard}>
        <Text style={styles.heroLabel}>Total Net Wealth</Text>
        <Text style={styles.heroAmount}>{formatNaira(balance)}</Text>
        <View style={styles.heroSubRow}>
          <View style={styles.netFlowBadge}>
            <Text style={styles.netFlowText}>
              Net Cash Flow: {netCashFlow >= 0 ? '+' : ''}{formatNaira(netCashFlow)}
            </Text>
          </View>
          {data?.financial_health_preview && (
            <View style={styles.healthPreviewBadge}>
              <Text style={styles.healthPreviewText}>
                Score: {data.financial_health_preview.total_score}/100 ({data.financial_health_preview.rating_band})
              </Text>
            </View>
          )}
        </View>
      </View>

      {/* Monthly Cash Flow Row */}
      <View style={styles.metricsRow}>
        <MetricCard
          title="Monthly Inflow"
          amount={income}
          tone="positive"
          icon="📈"
          subtitle="Salary & Sales"
        />
        <MetricCard
          title="Monthly Outflow"
          amount={expenses}
          tone="negative"
          icon="📉"
          subtitle="Bills & Discretionary"
        />
      </View>

      {/* Quick Action Buttons */}
      <View style={styles.quickActionsContainer}>
        <Pressable style={styles.actionBtn} onPress={onOpenQuickAdd}>
          <View style={[styles.actionIconWrap, { backgroundColor: colors.primaryLight }]}>
            <Text style={styles.actionIcon}>➕</Text>
          </View>
          <Text style={styles.actionLabel}>Add Record</Text>
        </Pressable>

        <Pressable style={styles.actionBtn} onPress={() => onNavigateTab('transactions')}>
          <View style={[styles.actionIconWrap, { backgroundColor: colors.secondaryLight }]}>
            <Text style={styles.actionIcon}>📋</Text>
          </View>
          <Text style={styles.actionLabel}>All Records</Text>
        </Pressable>

        <Pressable style={styles.actionBtn} onPress={() => onNavigateTab('budgets')}>
          <View style={[styles.actionIconWrap, { backgroundColor: colors.warningLight }]}>
            <Text style={styles.actionIcon}>🎯</Text>
          </View>
          <Text style={styles.actionLabel}>Budgets</Text>
        </Pressable>

        <Pressable style={styles.actionBtn} onPress={() => onNavigateTab('savings')}>
          <View style={[styles.actionIconWrap, { backgroundColor: '#F3E8FF' }]}>
            <Text style={styles.actionIcon}>🏺</Text>
          </View>
          <Text style={styles.actionLabel}>Ajo Circles</Text>
        </Pressable>
      </View>

      {/* Connected Accounts Section */}
      <View style={styles.section}>
        <View style={styles.sectionHeader}>
          <Text style={styles.sectionTitle}>Accounts & Wallets</Text>
          <Text style={styles.sectionCount}>{data?.accounts?.length || 0} active</Text>
        </View>

        {data?.accounts && data.accounts.length > 0 ? (
          data.accounts.map((acc) => (
            <View key={acc.id} style={styles.accountCard}>
              <View style={styles.accountLeft}>
                <View style={styles.accountIconWrap}>
                  <Text style={styles.accountIcon}>
                    {acc.type === 'bank' ? '🏦' : acc.type === 'savings' ? '🔒' : '💵'}
                  </Text>
                </View>
                <View>
                  <Text style={styles.accountName}>{acc.name}</Text>
                  <Text style={styles.accountType}>{acc.type.toUpperCase()} • {acc.currency}</Text>
                </View>
              </View>
              <Text style={styles.accountBalance}>
                {formatNaira(acc.current_balance ?? acc.opening_balance)}
              </Text>
            </View>
          ))
        ) : (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyText}>No accounts connected yet.</Text>
          </View>
        )}
      </View>

      {/* Recent Transactions Preview */}
      <View style={styles.section}>
        <View style={styles.sectionHeader}>
          <Text style={styles.sectionTitle}>Recent Outflows & Inflows</Text>
          <Pressable onPress={() => onNavigateTab('transactions')}>
            <Text style={styles.seeAllText}>View All</Text>
          </Pressable>
        </View>

        {data?.recent_transactions && data.recent_transactions.length > 0 ? (
          data.recent_transactions.map((tx) => (
            <View key={tx.id} style={styles.txCard}>
              <View style={styles.txLeft}>
                <View
                  style={[
                    styles.txIconWrap,
                    {
                      backgroundColor:
                        tx.kind === 'income' ? colors.secondaryLight : colors.dangerLight,
                    },
                  ]}
                >
                  <Text style={styles.txIcon}>{tx.kind === 'income' ? '↓' : '↑'}</Text>
                </View>
                <View style={styles.txDetails}>
                  <Text style={styles.txDesc} numberOfLines={1}>
                    {tx.description || tx.category}
                  </Text>
                  <Text style={styles.txMeta}>
                    {tx.category} • {tx.transaction_date} • {tx.scope.toUpperCase()}
                  </Text>
                </View>
              </View>
              <Text
                style={[
                  styles.txAmount,
                  { color: tx.kind === 'income' ? colors.secondaryDark : colors.text },
                ]}
              >
                {tx.kind === 'income' ? '+' : '-'}{formatNaira(tx.amount)}
              </Text>
            </View>
          ))
        ) : (
          <View style={styles.emptyCard}>
            <Text style={styles.emptyText}>No recent transactions recorded.</Text>
          </View>
        )}
      </View>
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
  loadingContainer: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.bg,
  },
  loadingText: {
    marginTop: 12,
    fontSize: 14,
    color: colors.textMuted,
    fontWeight: '600',
  },
  heroCard: {
    backgroundColor: colors.primaryDark,
    borderRadius: 20,
    padding: 20,
    marginBottom: 16,
    shadowColor: colors.primaryDark,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.15,
    shadowRadius: 8,
    elevation: 4,
  },
  heroLabel: {
    fontSize: 12,
    fontWeight: '700',
    color: '#C7D2FE',
    textTransform: 'uppercase',
    letterSpacing: 0.8,
  },
  heroAmount: {
    fontSize: 32,
    fontWeight: '900',
    color: '#FFFFFF',
    marginVertical: 8,
    letterSpacing: -0.5,
  },
  heroSubRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
    marginTop: 4,
  },
  netFlowBadge: {
    backgroundColor: 'rgba(255, 255, 255, 0.15)',
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 8,
  },
  netFlowText: {
    color: '#FFFFFF',
    fontSize: 11,
    fontWeight: '700',
  },
  healthPreviewBadge: {
    backgroundColor: colors.secondary,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 8,
  },
  healthPreviewText: {
    color: '#FFFFFF',
    fontSize: 11,
    fontWeight: '800',
  },
  metricsRow: {
    flexDirection: 'row',
    gap: 12,
    marginBottom: 16,
  },
  quickActionsContainer: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    backgroundColor: colors.card,
    borderRadius: 16,
    paddingVertical: 14,
    paddingHorizontal: 10,
    marginBottom: 20,
    borderWidth: 1,
    borderColor: colors.border,
  },
  actionBtn: {
    alignItems: 'center',
    flex: 1,
  },
  actionIconWrap: {
    width: 44,
    height: 44,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 6,
  },
  actionIcon: {
    fontSize: 18,
  },
  actionLabel: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.text,
  },
  section: {
    marginBottom: 20,
  },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 10,
    paddingHorizontal: 4,
  },
  sectionTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
  },
  sectionCount: {
    fontSize: 12,
    color: colors.textMuted,
    fontWeight: '600',
  },
  seeAllText: {
    fontSize: 13,
    color: colors.primary,
    fontWeight: '700',
  },
  accountCard: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    marginBottom: 8,
    borderWidth: 1,
    borderColor: colors.border,
  },
  accountLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
  },
  accountIconWrap: {
    width: 36,
    height: 36,
    borderRadius: 10,
    backgroundColor: colors.bg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  accountIcon: {
    fontSize: 18,
  },
  accountName: {
    fontSize: 14,
    fontWeight: '700',
    color: colors.text,
  },
  accountType: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 2,
  },
  accountBalance: {
    fontSize: 15,
    fontWeight: '800',
    color: colors.text,
  },
  txCard: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    marginBottom: 8,
    borderWidth: 1,
    borderColor: colors.border,
  },
  txLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    flex: 1,
    marginRight: 10,
  },
  txIconWrap: {
    width: 34,
    height: 34,
    borderRadius: 17,
    alignItems: 'center',
    justifyContent: 'center',
  },
  txIcon: {
    fontSize: 16,
    fontWeight: '900',
    color: colors.text,
  },
  txDetails: {
    flex: 1,
  },
  txDesc: {
    fontSize: 14,
    fontWeight: '700',
    color: colors.text,
  },
  txMeta: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 2,
  },
  txAmount: {
    fontSize: 15,
    fontWeight: '800',
  },
  emptyCard: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 20,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: colors.border,
  },
  emptyText: {
    fontSize: 13,
    color: colors.textMuted,
  },
});
