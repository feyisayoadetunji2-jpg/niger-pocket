import React from 'react';
import { View, Text, StyleSheet, Pressable } from 'react-native';
import { colors } from '../theme/colors';
import { FinancialPersona } from '../types';

interface BrandHeaderProps {
  persona?: FinancialPersona;
  unreadCount?: number;
  onNotificationsPress?: () => void;
  onProfilePress?: () => void;
}

export const BrandHeader: React.FC<BrandHeaderProps> = ({
  persona = 'general',
  unreadCount = 0,
  onNotificationsPress,
  onProfilePress,
}) => {
  const personaLabels: Record<FinancialPersona, string> = {
    general: 'Personal',
    salary_earner: 'Salary Earner',
    freelancer: 'Freelancer',
    trader: 'Trader',
    business_owner: 'Business Owner',
    student: 'Student',
  };

  return (
    <View style={styles.header}>
      <View style={styles.leftContainer}>
        <View style={styles.logoBadge}>
          <Text style={styles.logoBadgeText}>₦</Text>
        </View>
        <View>
          <Text style={styles.brandTitle}>NaijaPocket</Text>
          <Text style={styles.brandSubtitle}>Your Money. Your Future.</Text>
        </View>
      </View>

      <View style={styles.rightContainer}>
        <Pressable style={styles.personaBadge} onPress={onProfilePress}>
          <Text style={styles.personaText}>{personaLabels[persona]}</Text>
        </Pressable>

        <Pressable style={styles.bellButton} onPress={onNotificationsPress}>
          <Text style={styles.bellIcon}>🔔</Text>
          {unreadCount > 0 && (
            <View style={styles.badgeCount}>
              <Text style={styles.badgeText}>{unreadCount > 9 ? '9+' : unreadCount}</Text>
            </View>
          )}
        </Pressable>
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingVertical: 12,
    backgroundColor: colors.card,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  leftContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
  },
  logoBadge: {
    width: 38,
    height: 38,
    borderRadius: 10,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  logoBadgeText: {
    color: '#FFFFFF',
    fontSize: 22,
    fontWeight: '800',
  },
  brandTitle: {
    fontSize: 18,
    fontWeight: '800',
    color: colors.primaryDark,
    letterSpacing: -0.3,
  },
  brandSubtitle: {
    fontSize: 10,
    color: colors.textMuted,
    fontWeight: '600',
    letterSpacing: 0.5,
  },
  rightContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  personaBadge: {
    backgroundColor: colors.primaryLight,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: '#C7D2FE',
  },
  personaText: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.primary,
  },
  bellButton: {
    position: 'relative',
    padding: 6,
    borderRadius: 8,
    backgroundColor: colors.bg,
  },
  bellIcon: {
    fontSize: 18,
  },
  badgeCount: {
    position: 'absolute',
    top: 2,
    right: 2,
    backgroundColor: colors.danger,
    borderRadius: 8,
    minWidth: 16,
    height: 16,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 2,
  },
  badgeText: {
    color: '#FFFFFF',
    fontSize: 9,
    fontWeight: '800',
  },
});
