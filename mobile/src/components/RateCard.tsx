import React from 'react';
import { View, Text, StyleSheet } from 'react-native';
import { colors } from '../theme/colors';
import { EconomicRateCard } from '../types';

interface RateCardProps {
  card: EconomicRateCard;
  titleOverride?: string;
  testID?: string;
}

export const RateCard: React.FC<RateCardProps> = ({ card, titleOverride, testID }) => {
  const isUnavailable = card.status === 'unavailable' || card.value === null;
  const isStale = card.status === 'stale';
  const isFresh = card.status === 'fresh' && !isUnavailable;

  // Format display value: never show an unavailable/expired value as a current rate!
  const renderValue = () => {
    if (isUnavailable) {
      if (card.last_known_value !== undefined && card.last_known_value !== null) {
        return (
          <View>
            <Text style={styles.unavailableValue} testID="rate-unavailable-label">
              [Unavailable as Current Rate]
            </Text>
            <Text style={styles.lastKnownValue} testID="rate-last-known-text">
              Last known: {card.last_known_value} {card.unit} ({card.last_known_as_of || 'prior date'})
            </Text>
          </View>
        );
      }
      return (
        <Text style={styles.unavailableValue} testID="rate-unavailable-label">
          Rate Temporarily Unavailable
        </Text>
      );
    }

    return (
      <Text style={styles.currentValue} testID="rate-current-value">
        {typeof card.value === 'number' ? card.value.toLocaleString('en-US', { maximumFractionDigits: 2 }) : card.value}
        <Text style={styles.unitText}> {card.unit}</Text>
      </Text>
    );
  };

  // Status textual badge: accessible (text not color alone)
  const renderBadge = () => {
    if (isUnavailable) {
      return (
        <View style={[styles.badge, styles.badgeUnavailable]} testID="badge-unavailable">
          <Text style={styles.badgeTextUnavailable}>[STATUS: UNAVAILABLE]</Text>
        </View>
      );
    }
    if (isStale) {
      return (
        <View style={[styles.badge, styles.badgeStale]} testID="badge-stale">
          <Text style={styles.badgeTextStale}>[STATUS: STALE / DELAYED]</Text>
        </View>
      );
    }
    return (
      <View style={[styles.badge, styles.badgeFresh]} testID="badge-fresh">
        <Text style={styles.badgeTextFresh}>[STATUS: FRESH]</Text>
      </View>
    );
  };

  return (
    <View
      style={[
        styles.cardContainer,
        isUnavailable && styles.cardMuted,
        isStale && styles.cardStaleBorder,
      ]}
      testID={testID || `rate-card-${card.indicator_code || 'item'}`}
    >
      <View style={styles.headerRow}>
        <Text style={styles.cardTitle}>{titleOverride || card.name || card.indicator_code || 'Market Rate'}</Text>
        {renderBadge()}
      </View>

      <View style={styles.valueRow}>
        {renderValue()}
      </View>

      <View style={styles.footerRow}>
        <Text style={styles.sourceText} testID="rate-source-text">
          Source: {card.source || 'External Provider'}
        </Text>
        <Text style={styles.asOfText} testID="rate-as-of-text">
          As of: {card.as_of ? String(card.as_of).slice(0, 19).replace('T', ' ') : 'N/A'}
        </Text>
      </View>

      {card.display_message ? (
        <Text style={styles.displayMessageText} testID="rate-display-message">
          {card.display_message}
        </Text>
      ) : null}
    </View>
  );
};

const styles = StyleSheet.create({
  cardContainer: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 16,
    marginVertical: 8,
    borderWidth: 1,
    borderColor: colors.border,
    shadowColor: '#000',
    shadowOpacity: 0.04,
    shadowRadius: 4,
    elevation: 2,
  },
  cardMuted: {
    backgroundColor: '#F1F5F9',
    borderColor: '#CBD5E1',
    opacity: 0.85,
  },
  cardStaleBorder: {
    borderColor: colors.warning,
  },
  headerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  cardTitle: {
    fontSize: 15,
    fontWeight: '700',
    color: colors.text,
    flex: 1,
    marginRight: 8,
  },
  badge: {
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 6,
    borderWidth: 1,
  },
  badgeFresh: {
    backgroundColor: colors.secondaryLight,
    borderColor: colors.secondaryDark,
  },
  badgeTextFresh: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.secondaryDark,
  },
  badgeStale: {
    backgroundColor: colors.warningLight,
    borderColor: colors.warning,
  },
  badgeTextStale: {
    fontSize: 11,
    fontWeight: '700',
    color: '#92400E',
  },
  badgeUnavailable: {
    backgroundColor: '#E2E8F0',
    borderColor: '#64748B',
  },
  badgeTextUnavailable: {
    fontSize: 11,
    fontWeight: '700',
    color: '#475569',
  },
  valueRow: {
    marginVertical: 6,
  },
  currentValue: {
    fontSize: 22,
    fontWeight: '800',
    color: colors.primaryDark,
  },
  unitText: {
    fontSize: 14,
    fontWeight: '600',
    color: colors.textMuted,
  },
  unavailableValue: {
    fontSize: 16,
    fontWeight: '700',
    color: '#64748B',
    fontStyle: 'italic',
  },
  lastKnownValue: {
    fontSize: 12,
    fontWeight: '500',
    color: '#64748B',
    marginTop: 4,
  },
  footerRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginTop: 10,
    paddingTop: 8,
    borderTopWidth: 1,
    borderTopColor: colors.border,
  },
  sourceText: {
    fontSize: 11,
    color: colors.textMuted,
    fontWeight: '500',
  },
  asOfText: {
    fontSize: 11,
    color: colors.textMuted,
    fontWeight: '500',
  },
  displayMessageText: {
    fontSize: 11,
    color: colors.textLight,
    marginTop: 6,
    fontStyle: 'italic',
  },
});
