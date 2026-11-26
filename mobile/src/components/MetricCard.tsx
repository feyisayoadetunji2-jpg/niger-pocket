import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { colors } from '../theme/colors';

interface MetricCardProps {
  title: string;
  amount: number;
  subtitle?: string;
  tone?: 'default' | 'positive' | 'negative' | 'warning';
  icon?: string;
}

export const formatNaira = (amount: number): string => {
  return '₦' + (amount || 0).toLocaleString('en-NG', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
};

export const MetricCard: React.FC<MetricCardProps> = ({
  title,
  amount,
  subtitle,
  tone = 'default',
  icon,
}) => {
  const getToneColor = () => {
    switch (tone) {
      case 'positive':
        return colors.secondaryDark;
      case 'negative':
        return colors.danger;
      case 'warning':
        return colors.warning;
      default:
        return colors.primaryDark;
    }
  };

  const getToneBackground = () => {
    switch (tone) {
      case 'positive':
        return colors.secondaryLight;
      case 'negative':
        return colors.dangerLight;
      case 'warning':
        return colors.warningLight;
      default:
        return colors.primaryLight;
    }
  };

  return (
    <View style={styles.card}>
      <View style={styles.header}>
        <Text style={styles.title}>{title}</Text>
        {icon && (
          <View style={[styles.iconWrap, { backgroundColor: getToneBackground() }]}>
            <Text style={styles.icon}>{icon}</Text>
          </View>
        )}
      </View>
      <Text style={[styles.amount, { color: getToneColor() }]}>{formatNaira(amount)}</Text>
      {subtitle && <Text style={styles.subtitle}>{subtitle}</Text>}
    </View>
  );
};

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.04,
    shadowRadius: 3,
    elevation: 2,
    flex: 1,
    minWidth: 140,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  title: {
    fontSize: 12,
    fontWeight: '600',
    color: colors.textMuted,
    textTransform: 'uppercase',
    letterSpacing: 0.4,
  },
  iconWrap: {
    width: 28,
    height: 28,
    borderRadius: 8,
    alignItems: 'center',
    justifyContent: 'center',
  },
  icon: {
    fontSize: 14,
  },
  amount: {
    fontSize: 20,
    fontWeight: '800',
    letterSpacing: -0.5,
  },
  subtitle: {
    fontSize: 11,
    color: colors.textLight,
    marginTop: 4,
  },
});
