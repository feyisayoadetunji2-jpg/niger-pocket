import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  ActivityIndicator,
  RefreshControl,
} from 'react-native';
import { colors } from '../theme/colors';
import { formatNaira } from '../components/MetricCard';
import { api } from '../api/client';
import { FinancialHealthScore, IrregularIncomeForecast, RuleBasedInsight } from '../types';

export const ReportsScreen: React.FC = () => {
  const [healthScore, setHealthScore] = useState<FinancialHealthScore | null>(null);
  const [forecast, setForecast] = useState<IrregularIncomeForecast | null>(null);
  const [insights, setInsights] = useState<RuleBasedInsight[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const loadData = async () => {
    try {
      const [hRes, fRes, iRes] = await Promise.all([
        api.getFinancialHealthScore(),
        api.getIrregularIncomeForecast(),
        api.getRuleBasedInsights(),
      ]);
      setHealthScore(hRes);
      setForecast(fRes);
      setInsights(iRes);
    } catch (err) {
      console.warn('Error loading reports:', err);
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

  if (loading && !healthScore) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={styles.loadingText}>Generating financial intelligence...</Text>
      </View>
    );
  }

  const score = healthScore?.total_score || 0;
  const ratingBand = healthScore?.rating_band || 'Good';

  return (
    <ScrollView
      style={styles.container}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      {/* 100-Point Financial Health Score Card */}
      <View style={styles.scoreCard}>
        <View style={styles.scoreTopRow}>
          <View>
            <Text style={styles.scoreTitle}>100-Point Health Score</Text>
            <Text style={styles.scoreBandText}>{ratingBand}</Text>
          </View>
          <View style={styles.scoreCircle}>
            <Text style={styles.scoreVal}>{score}</Text>
            <Text style={styles.scoreMax}>/100</Text>
          </View>
        </View>

        {/* 5 Pillar Breakdown */}
        {healthScore?.pillars && (
          <View style={styles.pillarsContainer}>
            {Object.entries(healthScore.pillars).map(([key, pillar]) => (
              <View key={key} style={styles.pillarRow}>
                <View style={styles.pillarHeader}>
                  <Text style={styles.pillarName}>
                    {key.replace(/_/g, ' ').toUpperCase()}
                  </Text>
                  <Text style={styles.pillarScore}>
                    {pillar.score}/{pillar.max}
                  </Text>
                </View>
                <View style={styles.pillarTrack}>
                  <View
                    style={[
                      styles.pillarFill,
                      {
                        width: `${(pillar.score / pillar.max) * 100}%`,
                        backgroundColor: colors.secondary,
                      },
                    ]}
                  />
                </View>
                <Text style={styles.pillarDesc}>{pillar.label}</Text>
              </View>
            ))}
          </View>
        )}

        {/* Strict Non-Credit-Score Disclaimer */}
        <View style={styles.disclaimerBox}>
          <Text style={styles.disclaimerText}>
            ⚠️ {healthScore?.disclaimer || 'Educational estimate only. This is NOT an official credit score.'}
          </Text>
        </View>
      </View>

      {/* Irregular Income & Dry Month Forecast */}
      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>Irregular Income Forecast</Text>
        <Text style={styles.sectionSubtitle}>
          Tailored for freelancers, traders, and SME owners
        </Text>
      </View>

      {forecast && (
        <View style={styles.forecastCard}>
          <View style={styles.forecastRow}>
            <View style={styles.forecastCol}>
              <Text style={styles.forecastLabel}>Projected Monthly Inflow</Text>
              <Text style={styles.forecastVal}>
                {formatNaira(forecast.projected_monthly_inflow)}
              </Text>
            </View>
            <View style={styles.forecastCol}>
              <Text style={styles.forecastLabel}>Volatility Rating</Text>
              <Text
                style={[
                  styles.volatilityVal,
                  {
                    color:
                      forecast.volatility_rating === 'Low'
                        ? colors.secondaryDark
                        : forecast.volatility_rating === 'Moderate'
                        ? colors.warning
                        : colors.danger,
                  },
                ]}
              >
                {forecast.volatility_rating}
              </Text>
            </View>
          </View>

          <View style={styles.bufferBox}>
            <Text style={styles.bufferTitle}>
              Suggested Dry Month Buffer: {formatNaira(forecast.suggested_dry_month_buffer)}
            </Text>
            <Text style={styles.bufferSub}>
              Multiplier: {forecast.buffer_multiplier}x essential monthly spending. {forecast.confidence_note}
            </Text>
          </View>
        </View>
      )}

      {/* Rule-Based Financial Insights */}
      <View style={[styles.sectionHeader, { marginTop: 20 }]}>
        <Text style={styles.sectionTitle}>Rule-Based Financial Insights</Text>
        <Text style={styles.sectionSubtitle}>
          Deterministic facts, projections, and recommendations
        </Text>
      </View>

      {insights.map((insight, idx) => {
        const tagBg =
          insight.tag === 'Fact'
            ? colors.primaryLight
            : insight.tag === 'Estimate'
            ? colors.warningLight
            : colors.secondaryLight;
        const tagColor =
          insight.tag === 'Fact'
            ? colors.primaryDark
            : insight.tag === 'Estimate'
            ? colors.warning
            : colors.secondaryDark;

        return (
          <View key={idx} style={styles.insightCard}>
            <View style={styles.insightTop}>
              <View style={styles.insightTitleRow}>
                <Text style={styles.insightIcon}>{insight.icon}</Text>
                <Text style={styles.insightTitle}>{insight.title}</Text>
              </View>
              <View style={[styles.insightTag, { backgroundColor: tagBg }]}>
                <Text style={[styles.insightTagText, { color: tagColor }]}>
                  {insight.tag.toUpperCase()}
                </Text>
              </View>
            </View>
            <Text style={styles.insightText}>{insight.text}</Text>
          </View>
        );
      })}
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
  scoreCard: {
    backgroundColor: colors.card,
    borderRadius: 18,
    padding: 20,
    marginBottom: 20,
    borderWidth: 1,
    borderColor: colors.border,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.05,
    shadowRadius: 6,
    elevation: 3,
  },
  scoreTopRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 16,
  },
  scoreTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
  },
  scoreBandText: {
    fontSize: 22,
    fontWeight: '900',
    color: colors.primary,
    marginTop: 4,
  },
  scoreCircle: {
    width: 68,
    height: 68,
    borderRadius: 34,
    backgroundColor: colors.primaryLight,
    borderWidth: 3,
    borderColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  scoreVal: {
    fontSize: 22,
    fontWeight: '900',
    color: colors.primaryDark,
  },
  scoreMax: {
    fontSize: 10,
    fontWeight: '700',
    color: colors.textMuted,
  },
  pillarsContainer: {
    gap: 10,
    marginBottom: 16,
  },
  pillarRow: {
    marginBottom: 4,
  },
  pillarHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 4,
  },
  pillarName: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.textMuted,
  },
  pillarScore: {
    fontSize: 11,
    fontWeight: '800',
    color: colors.text,
  },
  pillarTrack: {
    height: 6,
    backgroundColor: colors.bg,
    borderRadius: 3,
    overflow: 'hidden',
    marginBottom: 4,
  },
  pillarFill: {
    height: '100%',
    borderRadius: 3,
  },
  pillarDesc: {
    fontSize: 10,
    color: colors.textLight,
  },
  disclaimerBox: {
    backgroundColor: '#FFFBEB',
    padding: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#FDE68A',
  },
  disclaimerText: {
    fontSize: 10,
    color: '#92400E',
    lineHeight: 14,
    fontWeight: '600',
  },
  sectionHeader: {
    marginBottom: 10,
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
  forecastCard: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
    marginBottom: 12,
  },
  forecastRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 12,
  },
  forecastCol: {
    flex: 1,
  },
  forecastLabel: {
    fontSize: 10,
    fontWeight: '700',
    color: colors.textMuted,
    textTransform: 'uppercase',
  },
  forecastVal: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
    marginTop: 4,
  },
  volatilityVal: {
    fontSize: 16,
    fontWeight: '800',
    marginTop: 4,
  },
  bufferBox: {
    backgroundColor: colors.secondaryLight,
    padding: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#A7F3D0',
  },
  bufferTitle: {
    fontSize: 13,
    fontWeight: '800',
    color: colors.secondaryDark,
  },
  bufferSub: {
    fontSize: 11,
    color: colors.textMuted,
    marginTop: 4,
    lineHeight: 16,
  },
  insightCard: {
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: colors.border,
  },
  insightTop: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 6,
  },
  insightTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    flex: 1,
  },
  insightIcon: {
    fontSize: 16,
  },
  insightTitle: {
    fontSize: 14,
    fontWeight: '800',
    color: colors.text,
  },
  insightTag: {
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 4,
  },
  insightTagText: {
    fontSize: 9,
    fontWeight: '800',
  },
  insightText: {
    fontSize: 12,
    color: colors.textMuted,
    lineHeight: 18,
  },
});
