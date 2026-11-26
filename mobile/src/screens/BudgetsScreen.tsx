import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Pressable,
  TextInput,
  ActivityIndicator,
  Alert,
} from 'react-native';
import { colors } from '../theme/colors';
import { formatNaira } from '../components/MetricCard';
import { api } from '../api/client';
import { Budget, Bill } from '../types';

export const BudgetsScreen: React.FC = () => {
  const [budgets, setBudgets] = useState<Budget[]>([]);
  const [bills, setBills] = useState<Bill[]>([]);
  const [loading, setLoading] = useState(true);

  // New Budget Form State
  const [showAddBudget, setShowAddBudget] = useState(false);
  const [newCategory, setNewCategory] = useState('');
  const [newLimit, setNewLimit] = useState('');

  // New Bill Form State
  const [showAddBill, setShowAddBill] = useState(false);
  const [newBillName, setNewBillName] = useState('');
  const [newBillAmount, setNewBillAmount] = useState('');
  const [newBillDueDate, setNewBillDueDate] = useState('');

  const loadData = async () => {
    try {
      const [bRes, billRes] = await Promise.all([api.getBudgets(), api.getBills()]);
      setBudgets(bRes);
      setBills(billRes);
    } catch (err) {
      console.warn('Error loading budgets & bills:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleCreateBudget = async () => {
    const limitNum = parseFloat(newLimit);
    if (!newCategory.trim() || isNaN(limitNum) || limitNum <= 0) {
      Alert.alert('Invalid Input', 'Please enter a valid category name and monthly limit.');
      return;
    }
    try {
      const created = await api.createBudget(newCategory.trim(), limitNum);
      setBudgets((prev) => [...prev, created]);
      setNewCategory('');
      setNewLimit('');
      setShowAddBudget(false);
    } catch (err: any) {
      Alert.alert('Error', err.message || 'Could not save budget.');
    }
  };

  const handleCreateBill = async () => {
    const amountNum = parseFloat(newBillAmount);
    if (!newBillName.trim() || isNaN(amountNum) || amountNum <= 0 || !newBillDueDate) {
      Alert.alert('Invalid Input', 'Please fill in all bill fields (name, amount, due date).');
      return;
    }
    try {
      const created = await api.createBill({
        name: newBillName.trim(),
        amount: amountNum,
        due_date: newBillDueDate,
        frequency: 'monthly',
        is_essential: true,
        status: 'active',
      });
      setBills((prev) => [...prev, created]);
      setNewBillName('');
      setNewBillAmount('');
      setNewBillDueDate('');
      setShowAddBill(false);
    } catch (err: any) {
      Alert.alert('Error', err.message || 'Could not save bill.');
    }
  };

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={styles.loadingText}>Loading budget ceilings...</Text>
      </View>
    );
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      {/* Budget Ceilings Header */}
      <View style={styles.sectionHeader}>
        <View>
          <Text style={styles.title}>Monthly Category Ceilings</Text>
          <Text style={styles.subtitle}>Enforces discipline with 80% & 100% threshold alerts</Text>
        </View>
        <Pressable
          style={styles.headerBtn}
          onPress={() => setShowAddBudget(!showAddBudget)}
        >
          <Text style={styles.headerBtnText}>{showAddBudget ? 'Cancel' : '+ New'}</Text>
        </Pressable>
      </View>

      {/* Add Budget Inline Form */}
      {showAddBudget && (
        <View style={styles.formCard}>
          <Text style={styles.formCardTitle}>Set Category Monthly Limit</Text>
          <TextInput
            style={styles.input}
            placeholder="Category (e.g. Groceries, Transport)"
            value={newCategory}
            onChangeText={setNewCategory}
            placeholderTextColor={colors.textLight}
          />
          <TextInput
            style={styles.input}
            placeholder="Monthly Limit in ₦ (e.g. 75000)"
            keyboardType="numeric"
            value={newLimit}
            onChangeText={setNewLimit}
            placeholderTextColor={colors.textLight}
          />
          <Pressable style={styles.submitBtn} onPress={handleCreateBudget}>
            <Text style={styles.submitBtnText}>Save Budget Ceiling</Text>
          </Pressable>
        </View>
      )}

      {/* Budgets List */}
      {budgets.map((b) => {
        const spent = b.spent || 0;
        const limit = b.monthly_limit || 1;
        const percentage = Math.min(Math.round((spent / limit) * 100), 100);
        const isExceeded = spent >= limit;
        const isApproaching = percentage >= 80 && !isExceeded;

        const barColor = isExceeded
          ? colors.danger
          : isApproaching
          ? colors.warning
          : colors.secondary;

        return (
          <View key={b.id} style={styles.budgetCard}>
            <View style={styles.cardTopRow}>
              <Text style={styles.catName}>{b.category}</Text>
              <View
                style={[
                  styles.statusTag,
                  {
                    backgroundColor: isExceeded
                      ? colors.dangerLight
                      : isApproaching
                      ? colors.warningLight
                      : colors.secondaryLight,
                  },
                ]}
              >
                <Text
                  style={[
                    styles.statusTagText,
                    {
                      color: isExceeded
                        ? colors.danger
                        : isApproaching
                        ? colors.warning
                        : colors.secondaryDark,
                    },
                  ]}
                >
                  {isExceeded ? 'Exceeded' : isApproaching ? 'Warning 80%' : 'On Track'}
                </Text>
              </View>
            </View>

            <View style={styles.numbersRow}>
              <Text style={styles.spentText}>
                Spent: <Text style={styles.bold}>{formatNaira(spent)}</Text>
              </Text>
              <Text style={styles.limitText}>Limit: {formatNaira(limit)}</Text>
            </View>

            {/* Progress Bar */}
            <View style={styles.progressBarTrack}>
              <View
                style={[
                  styles.progressBarFill,
                  { width: `${percentage}%`, backgroundColor: barColor },
                ]}
              />
            </View>

            <Text style={styles.progressLabel}>
              {percentage}% used • {formatNaira(Math.max(limit - spent, 0))} remaining
            </Text>
          </View>
        );
      })}

      {/* Recurring Bills Section */}
      <View style={[styles.sectionHeader, { marginTop: 28 }]}>
        <View>
          <Text style={styles.title}>Recurring Essential Bills</Text>
          <Text style={styles.subtitle}>Scheduled obligations (Estate dues, Data, Rent)</Text>
        </View>
        <Pressable style={styles.headerBtn} onPress={() => setShowAddBill(!showAddBill)}>
          <Text style={styles.headerBtnText}>{showAddBill ? 'Cancel' : '+ New Bill'}</Text>
        </Pressable>
      </View>

      {/* Add Bill Inline Form */}
      {showAddBill && (
        <View style={styles.formCard}>
          <Text style={styles.formCardTitle}>Track Recurring Obligation</Text>
          <TextInput
            style={styles.input}
            placeholder="Bill Name (e.g. EKEDC Electricity, Rent)"
            value={newBillName}
            onChangeText={setNewBillName}
            placeholderTextColor={colors.textLight}
          />
          <TextInput
            style={styles.input}
            placeholder="Amount in ₦ (e.g. 25000)"
            keyboardType="numeric"
            value={newBillAmount}
            onChangeText={setNewBillAmount}
            placeholderTextColor={colors.textLight}
          />
          <TextInput
            style={styles.input}
            placeholder="Next Due Date (YYYY-MM-DD)"
            value={newBillDueDate}
            onChangeText={setNewBillDueDate}
            placeholderTextColor={colors.textLight}
          />
          <Pressable style={styles.submitBtn} onPress={handleCreateBill}>
            <Text style={styles.submitBtnText}>Add Recurring Bill</Text>
          </Pressable>
        </View>
      )}

      {/* Bills List */}
      {bills.map((bill) => (
        <View key={bill.id} style={styles.billCard}>
          <View style={styles.billLeft}>
            <View style={styles.billIconWrap}>
              <Text style={styles.billIcon}>📅</Text>
            </View>
            <View>
              <Text style={styles.billName}>{bill.name}</Text>
              <Text style={styles.billMeta}>
                Due: {bill.due_date} • {bill.frequency} {bill.is_essential ? '• Essential' : ''}
              </Text>
            </View>
          </View>
          <View style={styles.billRight}>
            <Text style={styles.billAmount}>{formatNaira(bill.amount)}</Text>
            <View
              style={[
                styles.billStatusPill,
                {
                  backgroundColor:
                    bill.status === 'paid' ? colors.secondaryLight : colors.warningLight,
                },
              ]}
            >
              <Text
                style={[
                  styles.billStatusText,
                  {
                    color:
                      bill.status === 'paid' ? colors.secondaryDark : colors.warning,
                  },
                ]}
              >
                {(bill.status || 'active').toUpperCase()}
              </Text>
            </View>
          </View>
        </View>
      ))}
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
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  loadingText: {
    marginTop: 10,
    color: colors.textMuted,
  },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginBottom: 12,
  },
  title: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
  },
  subtitle: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 2,
  },
  headerBtn: {
    backgroundColor: colors.primaryLight,
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 8,
  },
  headerBtnText: {
    color: colors.primary,
    fontSize: 12,
    fontWeight: '700',
  },
  formCard: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 16,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: colors.border,
  },
  formCardTitle: {
    fontSize: 14,
    fontWeight: '800',
    color: colors.text,
    marginBottom: 10,
  },
  input: {
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 8,
    fontSize: 13,
    color: colors.text,
    marginBottom: 10,
  },
  submitBtn: {
    backgroundColor: colors.primary,
    paddingVertical: 10,
    borderRadius: 8,
    alignItems: 'center',
  },
  submitBtnText: {
    color: '#FFFFFF',
    fontWeight: '800',
    fontSize: 13,
  },
  budgetCard: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 16,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: colors.border,
  },
  cardTopRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  catName: {
    fontSize: 15,
    fontWeight: '800',
    color: colors.text,
  },
  statusTag: {
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 6,
  },
  statusTagText: {
    fontSize: 10,
    fontWeight: '800',
  },
  numbersRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  spentText: {
    fontSize: 13,
    color: colors.textMuted,
  },
  bold: {
    fontWeight: '800',
    color: colors.text,
  },
  limitText: {
    fontSize: 13,
    color: colors.textMuted,
  },
  progressBarTrack: {
    height: 8,
    backgroundColor: colors.bg,
    borderRadius: 4,
    overflow: 'hidden',
    marginBottom: 6,
  },
  progressBarFill: {
    height: '100%',
    borderRadius: 4,
  },
  progressLabel: {
    fontSize: 11,
    color: colors.textMuted,
    fontWeight: '600',
  },
  billCard: {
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
  billLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    flex: 1,
  },
  billIconWrap: {
    width: 36,
    height: 36,
    borderRadius: 10,
    backgroundColor: colors.bg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  billIcon: {
    fontSize: 16,
  },
  billName: {
    fontSize: 14,
    fontWeight: '700',
    color: colors.text,
  },
  billMeta: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 2,
  },
  billRight: {
    alignItems: 'flex-end',
    gap: 4,
  },
  billAmount: {
    fontSize: 14,
    fontWeight: '800',
    color: colors.text,
  },
  billStatusPill: {
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 4,
  },
  billStatusText: {
    fontSize: 9,
    fontWeight: '800',
  },
});
