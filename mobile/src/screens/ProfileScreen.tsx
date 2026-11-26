import React, { useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Pressable,
  Alert,
} from 'react-native';
import { colors } from '../theme/colors';
import { api } from '../api/client';
import { FinancialPersona } from '../types';

interface ProfileScreenProps {
  currentPersona: FinancialPersona;
  userEmail?: string;
  onPersonaChange: (persona: FinancialPersona) => void;
  onLogout: () => void;
  onNavigateSection: (section: 'loans' | 'reports' | 'education' | 'notifications') => void;
}

export const ProfileScreen: React.FC<ProfileScreenProps> = ({
  currentPersona,
  userEmail = 'user@naijapocket.ng',
  onPersonaChange,
  onLogout,
  onNavigateSection,
}) => {
  const [selectedPersona, setSelectedPersona] = useState<FinancialPersona>(currentPersona);
  const [savingPersona, setSavingPersona] = useState(false);

  const personas: { id: FinancialPersona; title: string; desc: string; icon: string }[] = [
    {
      id: 'salary_earner',
      title: 'Salary Earner',
      desc: 'Predictable monthly inflow. Focus on monthly rent, pension, and emergency buffering.',
      icon: '👔',
    },
    {
      id: 'freelancer',
      title: 'Freelancer / Consultant',
      desc: 'Lumpy foreign exchange and naira income. Emphasizes dry-month buffer & FX stability.',
      icon: '💻',
    },
    {
      id: 'trader',
      title: 'Trader / Merchant',
      desc: 'High inventory turnover. Prioritizes separating business cash from personal chop-money.',
      icon: '🛒',
    },
    {
      id: 'business_owner',
      title: 'Business Owner / SME',
      desc: 'Corporate cash flow, supplier payables, payroll tracking, and tax records.',
      icon: '🏢',
    },
    {
      id: 'student',
      title: 'Student / Youth Corper',
      desc: 'Allowance budgeting, micro-savings, and avoiding deceptive high-yield schemes.',
      icon: '🎓',
    },
    {
      id: 'general',
      title: 'General Household',
      desc: 'Standard personal budgeting and household expense tracking.',
      icon: '🏡',
    },
  ];

  const handleSelectPersona = async (p: FinancialPersona) => {
    setSelectedPersona(p);
    setSavingPersona(true);
    try {
      await api.updatePersona(p);
      onPersonaChange(p);
      Alert.alert('Persona Updated', `Your financial view has been customized for ${p.replace('_', ' ')}.`);
    } catch (err) {
      onPersonaChange(p); // local change
    } finally {
      setSavingPersona(false);
    }
  };

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      {/* User Info Card */}
      <View style={styles.userCard}>
        <View style={styles.avatarWrap}>
          <Text style={styles.avatarText}>₦</Text>
        </View>
        <View style={styles.userInfo}>
          <Text style={styles.userEmail}>{userEmail}</Text>
          <View style={styles.activePersonaTag}>
            <Text style={styles.activePersonaText}>
              Persona: {currentPersona.replace('_', ' ').toUpperCase()}
            </Text>
          </View>
        </View>
      </View>

      {/* Quick Navigation Sections */}
      <View style={styles.menuCard}>
        <Pressable style={styles.menuItem} onPress={() => onNavigateSection('loans')}>
          <View style={styles.menuLeft}>
            <Text style={styles.menuIcon}>🤔</Text>
            <View>
              <Text style={styles.menuTitle}>Can I Afford It? & Loan Tools</Text>
              <Text style={styles.menuSub}>Purchase simulator and reducing balance comparison</Text>
            </View>
          </View>
          <Text style={styles.chevron}>›</Text>
        </Pressable>

        <Pressable style={styles.menuItem} onPress={() => onNavigateSection('reports')}>
          <View style={styles.menuLeft}>
            <Text style={styles.menuIcon}>📊</Text>
            <View>
              <Text style={styles.menuTitle}>100-Point Score & Dry Month Forecast</Text>
              <Text style={styles.menuSub}>Financial health pillars and income volatility</Text>
            </View>
          </View>
          <Text style={styles.chevron}>›</Text>
        </Pressable>

        <Pressable style={styles.menuItem} onPress={() => onNavigateSection('education')}>
          <View style={styles.menuLeft}>
            <Text style={styles.menuIcon}>📚</Text>
            <View>
              <Text style={styles.menuTitle}>Nigerian Financial Literacy Hub</Text>
              <Text style={styles.menuSub}>8 vetted lessons on inflation, Treasury Bills & Ajo</Text>
            </View>
          </View>
          <Text style={styles.chevron}>›</Text>
        </Pressable>

        <Pressable style={[styles.menuItem, { borderBottomWidth: 0 }]} onPress={() => onNavigateSection('notifications')}>
          <View style={styles.menuLeft}>
            <Text style={styles.menuIcon}>🔔</Text>
            <View>
              <Text style={styles.menuTitle}>Notification Preferences</Text>
              <Text style={styles.menuSub}>7 granular alerts & in-app updates</Text>
            </View>
          </View>
          <Text style={styles.chevron}>›</Text>
        </Pressable>
      </View>

      {/* Financial Persona Selector */}
      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Financial Persona</Text>
        <Text style={styles.sectionSubtitle}>
          Customizes recommendations and buffer multipliers for your lifestyle
        </Text>
      </View>

      <View style={styles.personaGrid}>
        {personas.map((p) => {
          const isSelected = selectedPersona === p.id;
          return (
            <Pressable
              key={p.id}
              style={[styles.personaCard, isSelected && styles.personaCardSelected]}
              onPress={() => handleSelectPersona(p.id)}
            >
              <View style={styles.personaCardHeader}>
                <Text style={styles.personaIcon}>{p.icon}</Text>
                <Text style={[styles.personaTitle, isSelected && styles.personaTitleSelected]}>
                  {p.title}
                </Text>
              </View>
              <Text style={styles.personaDesc}>{p.desc}</Text>
            </Pressable>
          );
        })}
      </View>

      {/* Storage and System Info */}
      <View style={styles.systemCard}>
        <View style={styles.sysRow}>
          <Text style={styles.sysLabel}>Cloud Engine</Text>
          <Text style={styles.sysVal}>Django 5.2 + Supabase PostgreSQL</Text>
        </View>
        <View style={styles.sysRow}>
          <Text style={styles.sysLabel}>Receipt Storage</Text>
          <Text style={styles.sysVal}>Cloudflare R2 Encrypted Bucket</Text>
        </View>
        <View style={styles.sysRow}>
          <Text style={styles.sysLabel}>Data Integrity</Text>
          <Text style={styles.sysVal}>100% Non-Custodial Record Keeping</Text>
        </View>
      </View>

      {/* Logout Button */}
      <Pressable style={styles.logoutBtn} onPress={onLogout}>
        <Text style={styles.logoutBtnText}>Sign Out of Vault</Text>
      </Pressable>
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
  userCard: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: colors.card,
    borderRadius: 16,
    padding: 16,
    marginBottom: 16,
    borderWidth: 1,
    borderColor: colors.border,
    gap: 14,
  },
  avatarWrap: {
    width: 48,
    height: 48,
    borderRadius: 14,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: {
    color: '#FFFFFF',
    fontSize: 24,
    fontWeight: '900',
  },
  userInfo: {
    flex: 1,
  },
  userEmail: {
    fontSize: 15,
    fontWeight: '800',
    color: colors.text,
  },
  activePersonaTag: {
    alignSelf: 'flex-start',
    backgroundColor: colors.primaryLight,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 6,
    marginTop: 4,
  },
  activePersonaText: {
    fontSize: 10,
    fontWeight: '800',
    color: colors.primaryDark,
  },
  menuCard: {
    backgroundColor: colors.card,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.border,
    marginBottom: 20,
    overflow: 'hidden',
  },
  menuItem: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: 14,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  menuLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    flex: 1,
  },
  menuIcon: {
    fontSize: 22,
  },
  menuTitle: {
    fontSize: 13,
    fontWeight: '800',
    color: colors.text,
  },
  menuSub: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 2,
  },
  chevron: {
    fontSize: 20,
    color: colors.textLight,
    fontWeight: '700',
  },
  sectionHeader: {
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
  personaGrid: {
    gap: 10,
    marginBottom: 20,
  },
  personaCard: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    borderWidth: 1.5,
    borderColor: colors.border,
  },
  personaCardSelected: {
    borderColor: colors.primary,
    backgroundColor: '#F5F3FF',
  },
  personaCardHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginBottom: 4,
  },
  personaIcon: {
    fontSize: 18,
  },
  personaTitle: {
    fontSize: 14,
    fontWeight: '800',
    color: colors.text,
  },
  personaTitleSelected: {
    color: colors.primaryDark,
  },
  personaDesc: {
    fontSize: 11,
    color: colors.textMuted,
    lineHeight: 16,
  },
  systemCard: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    marginBottom: 20,
    borderWidth: 1,
    borderColor: colors.border,
    gap: 8,
  },
  sysRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
  },
  sysLabel: {
    fontSize: 11,
    color: colors.textMuted,
    fontWeight: '600',
  },
  sysVal: {
    fontSize: 11,
    color: colors.text,
    fontWeight: '700',
  },
  logoutBtn: {
    backgroundColor: colors.dangerLight,
    borderWidth: 1,
    borderColor: '#FECACA',
    paddingVertical: 12,
    borderRadius: 10,
    alignItems: 'center',
  },
  logoutBtnText: {
    color: colors.danger,
    fontSize: 13,
    fontWeight: '800',
  },
});
