import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Switch,
  ActivityIndicator,
  Pressable,
  Alert,
} from 'react-native';
import { colors } from '../theme/colors';
import { api } from '../api/client';
import { InAppNotification, NotificationPreferences } from '../types';

export const NotificationPrefsScreen: React.FC = () => {
  const [prefs, setPrefs] = useState<NotificationPreferences | null>(null);
  const [notifications, setNotifications] = useState<InAppNotification[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<'inbox' | 'preferences'>('inbox');

  const loadData = async () => {
    try {
      const [pRes, nRes] = await Promise.all([
        api.getNotificationPreferences(),
        api.getInAppNotifications(),
      ]);
      setPrefs(pRes);
      setNotifications(nRes);
    } catch (err) {
      console.warn('Error fetching notifications:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleToggle = async (key: keyof NotificationPreferences) => {
    if (!prefs) return;
    const updated = { ...prefs, [key]: !prefs[key] };
    setPrefs(updated);
    try {
      await api.updateNotificationPreferences({ [key]: updated[key] });
    } catch (err) {
      Alert.alert('Error', 'Failed to update preferences on server.');
    }
  };

  const handleMarkRead = async (id: string) => {
    await api.markNotificationRead(id);
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, is_read: true } : n))
    );
  };

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={styles.loadingText}>Syncing notification channels...</Text>
      </View>
    );
  }

  const preferenceItems: { key: keyof NotificationPreferences; title: string; desc: string }[] = [
    { key: 'weekly_digest', title: 'Weekly Financial Digest', desc: 'Summary of weekly outflows, inflows, and budget health.' },
    { key: 'budget_alerts', title: 'Budget Limit Warnings', desc: 'Alert when category spend hits 80% or exceeds 100% ceiling.' },
    { key: 'savings_milestones', title: 'Savings Milestones', desc: 'Celebrates when you cross 25%, 50%, 75% or 100% of a target goal.' },
    { key: 'monthly_summary', title: 'Monthly Statement & Score', desc: 'End-of-month financial health score report and breakdown.' },
    { key: 'bill_reminders', title: 'Bill Due Date Reminders', desc: 'Early warning before rent, electricity, or estate levies are due.' },
    { key: 'ajo_reminders', title: 'Ajo / Esusu Contribution Reminders', desc: 'Reminders for your cycle contribution and payout dates.' },
    { key: 'challenge_checkins', title: 'Discipline Streak Reminders', desc: 'Daily nudge to record your challenge progress and keep streaks.' },
  ];

  return (
    <View style={styles.container}>
      {/* Tab Switcher */}
      <View style={styles.tabBar}>
        <Pressable
          style={[styles.tabBtn, activeTab === 'inbox' && styles.tabBtnActive]}
          onPress={() => setActiveTab('inbox')}
        >
          <Text style={[styles.tabBtnText, activeTab === 'inbox' && styles.tabBtnTextActive]}>
            📬 In-App Alerts ({notifications.filter((n) => !n.is_read).length})
          </Text>
        </Pressable>
        <Pressable
          style={[styles.tabBtn, activeTab === 'preferences' && styles.tabBtnActive]}
          onPress={() => setActiveTab('preferences')}
        >
          <Text
            style={[styles.tabBtnText, activeTab === 'preferences' && styles.tabBtnTextActive]}
          >
            ⚙️ Preferences
          </Text>
        </Pressable>
      </View>

      <ScrollView contentContainerStyle={styles.content}>
        {activeTab === 'inbox' ? (
          /* In-App Notifications List */
          <View>
            {notifications.length === 0 ? (
              <View style={styles.emptyState}>
                <Text style={styles.emptyTitle}>Inbox Zero 🎉</Text>
                <Text style={styles.emptySubtitle}>No pending financial alerts.</Text>
              </View>
            ) : (
              notifications.map((notif) => (
                <Pressable
                  key={notif.id}
                  style={[styles.notifCard, !notif.is_read && styles.notifCardUnread]}
                  onPress={() => handleMarkRead(notif.id)}
                >
                  <View style={styles.notifHeader}>
                    <Text style={styles.notifTitle}>{notif.title}</Text>
                    {!notif.is_read && <View style={styles.unreadDot} />}
                  </View>
                  <Text style={styles.notifMessage}>{notif.message}</Text>
                  <Text style={styles.notifDate}>
                    {new Date(notif.created_at).toLocaleDateString()}
                  </Text>
                </Pressable>
              ))
            )}
          </View>
        ) : (
          /* Granular Preference Toggles */
          <View>
            {/* Mandatory Security Banner */}
            <View style={styles.securityBanner}>
              <Text style={styles.securityIcon}>🔒</Text>
              <View style={styles.securityTextWrap}>
                <Text style={styles.securityTitle}>Essential Security Protection</Text>
                <Text style={styles.securityDesc}>
                  Account password changes, new logins, and critical audit alerts are always delivered to your email to protect your vault.
                </Text>
              </View>
            </View>

            {prefs && (
              <View style={styles.togglesCard}>
                {preferenceItems.map((item) => (
                  <View key={item.key} style={styles.toggleRow}>
                    <View style={styles.toggleTextCol}>
                      <Text style={styles.toggleTitle}>{item.title}</Text>
                      <Text style={styles.toggleDesc}>{item.desc}</Text>
                    </View>
                    <Switch
                      value={prefs[item.key]}
                      onValueChange={() => handleToggle(item.key)}
                      trackColor={{ false: '#CBD5E1', true: colors.primary }}
                      thumbColor="#FFFFFF"
                    />
                  </View>
                ))}
              </View>
            )}
          </View>
        )}
      </ScrollView>
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: colors.bg,
  },
  tabBar: {
    flexDirection: 'row',
    backgroundColor: colors.card,
    padding: 4,
    marginHorizontal: 16,
    marginTop: 12,
    borderRadius: 12,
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
  emptyState: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 30,
    alignItems: 'center',
    borderWidth: 1,
    borderColor: colors.border,
    marginTop: 20,
  },
  emptyTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
    marginBottom: 4,
  },
  emptySubtitle: {
    fontSize: 13,
    color: colors.textMuted,
  },
  notifCard: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: colors.border,
  },
  notifCardUnread: {
    backgroundColor: '#F5F3FF',
    borderColor: '#C7D2FE',
  },
  notifHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 4,
  },
  notifTitle: {
    fontSize: 14,
    fontWeight: '800',
    color: colors.text,
  },
  unreadDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: colors.primary,
  },
  notifMessage: {
    fontSize: 12,
    color: colors.textMuted,
    lineHeight: 18,
  },
  notifDate: {
    fontSize: 10,
    color: colors.textLight,
    marginTop: 6,
  },
  securityBanner: {
    flexDirection: 'row',
    backgroundColor: '#FEF3C7',
    borderRadius: 12,
    padding: 14,
    marginBottom: 16,
    gap: 12,
    borderWidth: 1,
    borderColor: '#FDE68A',
  },
  securityIcon: {
    fontSize: 20,
  },
  securityTextWrap: {
    flex: 1,
  },
  securityTitle: {
    fontSize: 13,
    fontWeight: '800',
    color: '#92400E',
    marginBottom: 2,
  },
  securityDesc: {
    fontSize: 11,
    color: '#B45309',
    lineHeight: 16,
  },
  togglesCard: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
  },
  toggleRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  toggleTextCol: {
    flex: 1,
    marginRight: 16,
  },
  toggleTitle: {
    fontSize: 14,
    fontWeight: '700',
    color: colors.text,
  },
  toggleDesc: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 2,
    lineHeight: 15,
  },
});
