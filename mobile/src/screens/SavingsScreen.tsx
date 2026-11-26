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
import { SavingsGoal, AjoGroup, FinancialChallenge } from '../types';

export const SavingsScreen: React.FC = () => {
  const [goals, setGoals] = useState<SavingsGoal[]>([]);
  const [ajoGroups, setAjoGroups] = useState<AjoGroup[]>([]);
  const [challenges, setChallenges] = useState<FinancialChallenge[]>([]);
  const [loading, setLoading] = useState(true);

  // Contribute Modal/State
  const [contributeGoalId, setContributeGoalId] = useState<string | null>(null);
  const [contributeAmount, setContributeAmount] = useState('');

  // New Goal State
  const [showAddGoal, setShowAddGoal] = useState(false);
  const [goalName, setGoalName] = useState('');
  const [goalTarget, setGoalTarget] = useState('');

  // 3-Month Emergency Fund Calculator State
  const [monthlyEssential, setMonthlyEssential] = useState('180000');
  const [currentEmergencySaved, setCurrentEmergencySaved] = useState('250000');

  const loadData = async () => {
    try {
      const [gRes, aRes, cRes] = await Promise.all([
        api.getSavingsGoals(),
        api.getAjoGroups(),
        api.getChallenges(),
      ]);
      setGoals(gRes);
      setAjoGroups(aRes);
      setChallenges(cRes);
    } catch (err) {
      console.warn('Error fetching savings & ajo:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleContribute = async (goalId: string) => {
    const amt = parseFloat(contributeAmount);
    if (isNaN(amt) || amt <= 0) {
      Alert.alert('Invalid Amount', 'Please enter a valid deposit amount.');
      return;
    }
    try {
      const updated = await api.contributeToSavingsGoal(goalId, amt);
      setGoals((prev) => prev.map((g) => (g.id === goalId ? { ...g, current_saved: (g.current_saved || 0) + amt } : g)));
      setContributeGoalId(null);
      setContributeAmount('');
      Alert.alert('Deposit Logged', `Successfully contributed ${formatNaira(amt)} to goal.`);
    } catch (err: any) {
      Alert.alert('Error', err.message || 'Contribution failed.');
    }
  };

  const handleCreateGoal = async () => {
    const target = parseFloat(goalTarget);
    if (!goalName.trim() || isNaN(target) || target <= 0) {
      Alert.alert('Invalid Input', 'Please enter a valid goal name and target amount.');
      return;
    }
    try {
      const created = await api.createSavingsGoal({
        name: goalName.trim(),
        target_amount: target,
        current_saved: 0,
      });
      setGoals((prev) => [...prev, created]);
      setGoalName('');
      setGoalTarget('');
      setShowAddGoal(false);
    } catch (err: any) {
      Alert.alert('Error', err.message || 'Failed to create savings goal.');
    }
  };

  const handleCheckin = async (id: string) => {
    try {
      await api.checkinChallenge(id);
      setChallenges((prev) =>
        prev.map((c) =>
          c.id === id ? { ...c, current_streak: c.current_streak + 1, is_checked_in_today: true } : c
        )
      );
      Alert.alert('Streak Updated! 🔥', 'Keep the discipline going!');
    } catch (err: any) {
      Alert.alert('Error', err.message || 'Checkin failed.');
    }
  };

  // Emergency Fund Calculations
  const essentialNum = parseFloat(monthlyEssential) || 0;
  const emergencyTarget = essentialNum * 3;
  const savedEmergencyNum = parseFloat(currentEmergencySaved) || 0;
  const emergencyProgress =
    emergencyTarget > 0 ? Math.min(Math.round((savedEmergencyNum / emergencyTarget) * 100), 100) : 0;

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={styles.loadingText}>Loading savings & Ajo circles...</Text>
      </View>
    );
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      {/* 3-Month Emergency Fund Planner Card */}
      <View style={styles.emergencyCard}>
        <View style={styles.emergencyHeader}>
          <Text style={styles.emergencyBadge}>SURVIVAL BUFFER</Text>
          <Text style={styles.emergencyTitle}>3-Month Emergency Fund</Text>
        </View>
        <Text style={styles.emergencyDesc}>
          Protects you against Nigeria's economic shocks, delayed client payments, or sudden medical emergencies.
        </Text>

        <View style={styles.emergencyInputs}>
          <View style={styles.emergencyInputCol}>
            <Text style={styles.inputMiniLabel}>Monthly Survival Cost</Text>
            <TextInput
              style={styles.miniInput}
              keyboardType="numeric"
              value={monthlyEssential}
              onChangeText={setMonthlyEssential}
            />
          </View>
          <View style={styles.emergencyInputCol}>
            <Text style={styles.inputMiniLabel}>Current Buffer Saved</Text>
            <TextInput
              style={styles.miniInput}
              keyboardType="numeric"
              value={currentEmergencySaved}
              onChangeText={setCurrentEmergencySaved}
            />
          </View>
        </View>

        <View style={styles.emergencyStats}>
          <Text style={styles.emergencyStatText}>
            Target: <Text style={styles.bold}>{formatNaira(emergencyTarget)}</Text>
          </Text>
          <Text style={styles.emergencyStatText}>{emergencyProgress}% Funded</Text>
        </View>

        <View style={styles.progressBarTrack}>
          <View style={[styles.progressBarFill, { width: `${emergencyProgress}%`, backgroundColor: colors.secondary }]} />
        </View>
      </View>

      {/* Savings Goals Section */}
      <View style={styles.sectionHeader}>
        <View>
          <Text style={styles.sectionTitle}>Target Savings Goals</Text>
          <Text style={styles.sectionSubtitle}>Lump-sum projects & capital acquisition</Text>
        </View>
        <Pressable style={styles.headerBtn} onPress={() => setShowAddGoal(!showAddGoal)}>
          <Text style={styles.headerBtnText}>{showAddGoal ? 'Cancel' : '+ New Goal'}</Text>
        </Pressable>
      </View>

      {showAddGoal && (
        <View style={styles.formCard}>
          <Text style={styles.formTitle}>Create Target Savings</Text>
          <TextInput
            style={styles.input}
            placeholder="Goal Name (e.g. Solar Inverter System)"
            value={goalName}
            onChangeText={setGoalName}
            placeholderTextColor={colors.textLight}
          />
          <TextInput
            style={styles.input}
            placeholder="Target Amount in ₦ (e.g. 850000)"
            keyboardType="numeric"
            value={goalTarget}
            onChangeText={setGoalTarget}
            placeholderTextColor={colors.textLight}
          />
          <Pressable style={styles.submitBtn} onPress={handleCreateGoal}>
            <Text style={styles.submitBtnText}>Start Savings Goal</Text>
          </Pressable>
        </View>
      )}

      {goals.map((g) => {
        const saved = g.current_saved || 0;
        const target = g.target_amount || 1;
        const pct = Math.min(Math.round((saved / target) * 100), 100);
        return (
          <View key={g.id} style={styles.goalCard}>
            <View style={styles.cardTop}>
              <Text style={styles.goalName}>{g.name}</Text>
              <Text style={styles.goalPct}>{pct}%</Text>
            </View>

            <View style={styles.numbersRow}>
              <Text style={styles.mutedText}>
                Saved: <Text style={styles.bold}>{formatNaira(saved)}</Text>
              </Text>
              <Text style={styles.mutedText}>Target: {formatNaira(target)}</Text>
            </View>

            <View style={styles.progressBarTrack}>
              <View style={[styles.progressBarFill, { width: `${pct}%`, backgroundColor: colors.primary }]} />
            </View>

            {contributeGoalId === g.id ? (
              <View style={styles.contributeInlineRow}>
                <TextInput
                  style={styles.contributeInput}
                  placeholder="₦ Amount"
                  keyboardType="numeric"
                  value={contributeAmount}
                  onChangeText={setContributeAmount}
                  placeholderTextColor={colors.textLight}
                />
                <Pressable style={styles.contributeConfirmBtn} onPress={() => handleContribute(g.id)}>
                  <Text style={styles.contributeConfirmText}>Deposit</Text>
                </Pressable>
                <Pressable style={styles.contributeCancelBtn} onPress={() => setContributeGoalId(null)}>
                  <Text style={styles.contributeCancelText}>✕</Text>
                </Pressable>
              </View>
            ) : (
              <Pressable style={styles.contributeBtn} onPress={() => setContributeGoalId(g.id)}>
                <Text style={styles.contributeBtnText}>+ Record Deposit</Text>
              </Pressable>
            )}
          </View>
        );
      })}

      {/* Ajo / Esusu Rotations Section */}
      <View style={[styles.sectionHeader, { marginTop: 24 }]}>
        <View>
          <Text style={styles.sectionTitle}>Ajo & Esusu Rotations</Text>
          <Text style={styles.sectionSubtitle}>Community rotational savings & payout schedule</Text>
        </View>
      </View>

      {ajoGroups.map((ajo) => (
        <View key={ajo.id} style={styles.ajoCard}>
          <View style={styles.ajoTop}>
            <View>
              <Text style={styles.ajoName}>{ajo.name}</Text>
              <Text style={styles.ajoFreq}>
                {ajo.cycle_frequency.toUpperCase()} • {formatNaira(ajo.contribution_amount)}/cycle
              </Text>
            </View>
            <View style={styles.slotBadge}>
              <Text style={styles.slotText}>
                Slot #{ajo.my_slot} of {ajo.total_slots}
              </Text>
            </View>
          </View>

          <View style={styles.payoutGrid}>
            <View style={styles.payoutBox}>
              <Text style={styles.payoutLabel}>Next Pool Payout</Text>
              <Text style={styles.payoutValue}>{ajo.next_payout_date || 'Upcoming'}</Text>
            </View>
            <View style={styles.payoutBox}>
              <Text style={styles.payoutLabel}>Your Payout Turn</Text>
              <Text style={[styles.payoutValue, { color: colors.secondaryDark }]}>
                {ajo.my_payout_date || 'Scheduled'}
              </Text>
            </View>
          </View>
        </View>
      ))}

      {/* Financial Discipline Challenges Section */}
      <View style={[styles.sectionHeader, { marginTop: 24 }]}>
        <View>
          <Text style={styles.sectionTitle}>Financial Discipline Streaks</Text>
          <Text style={styles.sectionSubtitle}>Daily and weekly accountability challenges</Text>
        </View>
      </View>

      {challenges.map((ch) => (
        <View key={ch.id} style={styles.challengeCard}>
          <View style={styles.challengeHeader}>
            <View style={styles.challengeLeft}>
              <Text style={styles.challengeStreak}>🔥 {ch.current_streak} Days</Text>
              <Text style={styles.challengeName}>{ch.name}</Text>
              <Text style={styles.challengeDesc}>{ch.description}</Text>
            </View>
            <Pressable
              style={[styles.checkinBtn, ch.is_checked_in_today && styles.checkinBtnDone]}
              onPress={() => !ch.is_checked_in_today && handleCheckin(ch.id)}
              disabled={ch.is_checked_in_today}
            >
              <Text style={[styles.checkinText, ch.is_checked_in_today && styles.checkinTextDone]}>
                {ch.is_checked_in_today ? 'Checked In ✓' : 'Daily Check-in'}
              </Text>
            </Pressable>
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
  emergencyCard: {
    backgroundColor: '#0F172A',
    borderRadius: 18,
    padding: 18,
    marginBottom: 20,
  },
  emergencyHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginBottom: 4,
  },
  emergencyBadge: {
    backgroundColor: colors.secondary,
    color: '#FFFFFF',
    fontSize: 9,
    fontWeight: '800',
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 4,
  },
  emergencyTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: '#FFFFFF',
  },
  emergencyDesc: {
    fontSize: 12,
    color: '#94A3B8',
    marginBottom: 14,
    lineHeight: 16,
  },
  emergencyInputs: {
    flexDirection: 'row',
    gap: 12,
    marginBottom: 12,
  },
  emergencyInputCol: {
    flex: 1,
  },
  inputMiniLabel: {
    fontSize: 10,
    fontWeight: '700',
    color: '#94A3B8',
    marginBottom: 4,
  },
  miniInput: {
    backgroundColor: '#1E293B',
    color: '#FFFFFF',
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 6,
    fontSize: 13,
    fontWeight: '700',
    borderWidth: 1,
    borderColor: '#334155',
  },
  emergencyStats: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 6,
  },
  emergencyStatText: {
    fontSize: 12,
    color: '#E2E8F0',
  },
  bold: {
    fontWeight: '800',
  },
  progressBarTrack: {
    height: 8,
    backgroundColor: colors.border,
    borderRadius: 4,
    overflow: 'hidden',
    marginBottom: 6,
  },
  progressBarFill: {
    height: '100%',
    borderRadius: 4,
  },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginBottom: 12,
  },
  sectionTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
  },
  sectionSubtitle: {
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
  formTitle: {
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
  goalCard: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 16,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: colors.border,
  },
  cardTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 6,
  },
  goalName: {
    fontSize: 15,
    fontWeight: '800',
    color: colors.text,
  },
  goalPct: {
    fontSize: 13,
    fontWeight: '800',
    color: colors.primary,
  },
  numbersRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  mutedText: {
    fontSize: 12,
    color: colors.textMuted,
  },
  contributeBtn: {
    backgroundColor: colors.bg,
    paddingVertical: 8,
    borderRadius: 8,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: colors.border,
    marginTop: 6,
  },
  contributeBtnText: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.primary,
  },
  contributeInlineRow: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 8,
    alignItems: 'center',
  },
  contributeInput: {
    flex: 1,
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 10,
    paddingVertical: 6,
    fontSize: 13,
    color: colors.text,
  },
  contributeConfirmBtn: {
    backgroundColor: colors.primary,
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 8,
  },
  contributeConfirmText: {
    color: '#FFFFFF',
    fontWeight: '700',
    fontSize: 12,
  },
  contributeCancelBtn: {
    padding: 6,
  },
  contributeCancelText: {
    color: colors.textMuted,
    fontSize: 14,
  },
  ajoCard: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 16,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: colors.border,
  },
  ajoTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginBottom: 12,
  },
  ajoName: {
    fontSize: 15,
    fontWeight: '800',
    color: colors.text,
  },
  ajoFreq: {
    fontSize: 12,
    color: colors.textMuted,
    marginTop: 2,
  },
  slotBadge: {
    backgroundColor: '#EEF2FF',
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 6,
  },
  slotText: {
    fontSize: 11,
    fontWeight: '800',
    color: colors.primary,
  },
  payoutGrid: {
    flexDirection: 'row',
    gap: 10,
  },
  payoutBox: {
    flex: 1,
    backgroundColor: colors.bg,
    padding: 10,
    borderRadius: 8,
  },
  payoutLabel: {
    fontSize: 10,
    color: colors.textMuted,
    fontWeight: '700',
  },
  payoutValue: {
    fontSize: 13,
    fontWeight: '800',
    color: colors.text,
    marginTop: 2,
  },
  challengeCard: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 14,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: colors.border,
  },
  challengeHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  challengeLeft: {
    flex: 1,
    marginRight: 10,
  },
  challengeStreak: {
    fontSize: 12,
    fontWeight: '800',
    color: colors.warning,
    marginBottom: 2,
  },
  challengeName: {
    fontSize: 14,
    fontWeight: '700',
    color: colors.text,
  },
  challengeDesc: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 2,
  },
  checkinBtn: {
    backgroundColor: colors.primary,
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderRadius: 8,
  },
  checkinBtnDone: {
    backgroundColor: colors.secondaryLight,
  },
  checkinText: {
    color: '#FFFFFF',
    fontWeight: '800',
    fontSize: 11,
  },
  checkinTextDone: {
    color: colors.secondaryDark,
  },
});
