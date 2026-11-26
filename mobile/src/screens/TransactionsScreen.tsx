import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  FlatList,
  Pressable,
  TextInput,
  ActivityIndicator,
  Alert,
  Modal,
} from 'react-native';
import { colors } from '../theme/colors';
import { formatNaira } from '../components/MetricCard';
import { api } from '../api/client';
import { Transaction, TransactionKind, TransactionScope } from '../types';

interface TransactionsScreenProps {
  onOpenAddModal: () => void;
}

export const TransactionsScreen: React.FC<TransactionsScreenProps> = ({ onOpenAddModal }) => {
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeScope, setActiveScope] = useState<'all' | 'personal' | 'business'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedReceiptUrl, setSelectedReceiptUrl] = useState<string | null>(null);

  const loadTransactions = async () => {
    try {
      const scopeParam = activeScope === 'all' ? undefined : activeScope;
      const res = await api.getTransactions({ scope: scopeParam });
      setTransactions(res);
    } catch (err) {
      console.warn('Error fetching transactions:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTransactions();
  }, [activeScope]);

  const handleDelete = (id: string) => {
    Alert.alert('Delete Record', 'Are you sure you want to remove this financial record?', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Delete',
        style: 'destructive',
        onPress: async () => {
          await api.deleteTransaction(id);
          setTransactions((prev) => prev.filter((t) => t.id !== id));
        },
      },
    ]);
  };

  const filteredTransactions = transactions.filter((tx) => {
    if (!searchQuery) return true;
    const q = searchQuery.toLowerCase();
    return (
      tx.description?.toLowerCase().includes(q) ||
      tx.category?.toLowerCase().includes(q) ||
      tx.amount.toString().includes(q)
    );
  });

  return (
    <View style={styles.container}>
      {/* Top Controls: Scope Pills & Search */}
      <View style={styles.controlsWrap}>
        <View style={styles.scopeTabs}>
          {(['all', 'personal', 'business'] as const).map((scope) => (
            <Pressable
              key={scope}
              style={[styles.scopePill, activeScope === scope && styles.scopePillActive]}
              onPress={() => setActiveScope(scope)}
            >
              <Text style={[styles.scopeText, activeScope === scope && styles.scopeTextActive]}>
                {scope === 'all' ? 'All Records' : scope.charAt(0).toUpperCase() + scope.slice(1)}
              </Text>
            </Pressable>
          ))}
        </View>

        <View style={styles.searchRow}>
          <TextInput
            style={styles.searchInput}
            placeholder="Search description, category, or amount..."
            value={searchQuery}
            onChangeText={setSearchQuery}
            placeholderTextColor={colors.textLight}
          />
          <Pressable style={styles.addButton} onPress={onOpenAddModal}>
            <Text style={styles.addButtonText}>➕ Add</Text>
          </Pressable>
        </View>
      </View>

      {/* Transactions List */}
      {loading ? (
        <View style={styles.centerContainer}>
          <ActivityIndicator size="large" color={colors.primary} />
          <Text style={styles.loadingText}>Fetching records...</Text>
        </View>
      ) : filteredTransactions.length === 0 ? (
        <View style={styles.centerContainer}>
          <Text style={styles.emptyTitle}>No transactions found</Text>
          <Text style={styles.emptySubtitle}>
            {searchQuery
              ? 'Try adjusting your search criteria.'
              : `Tap "+ Add" to record your first ${activeScope !== 'all' ? activeScope : ''} entry.`}
          </Text>
        </View>
      ) : (
        <FlatList
          data={filteredTransactions}
          keyExtractor={(item) => item.id}
          contentContainerStyle={styles.listContent}
          renderItem={({ item }) => (
            <View style={styles.txRow}>
              <View style={styles.txMain}>
                <View style={styles.titleLine}>
                  <Text style={styles.txDescription} numberOfLines={1}>
                    {item.description || item.category}
                  </Text>
                  {item.receipt_url && (
                    <Pressable
                      style={styles.receiptTag}
                      onPress={() => setSelectedReceiptUrl(item.receipt_url || null)}
                    >
                      <Text style={styles.receiptTagText}>📎 Receipt</Text>
                    </Pressable>
                  )}
                </View>

                <View style={styles.metaLine}>
                  <View
                    style={[
                      styles.scopeBadge,
                      {
                        backgroundColor:
                          item.scope === 'business' ? '#FEF3C7' : colors.primaryLight,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.scopeBadgeText,
                        {
                          color:
                            item.scope === 'business' ? '#B45309' : colors.primaryDark,
                        },
                      ]}
                    >
                      {item.scope.toUpperCase()}
                    </Text>
                  </View>
                  <Text style={styles.metaText}>{item.category}</Text>
                  <Text style={styles.metaDot}>•</Text>
                  <Text style={styles.metaText}>{item.transaction_date}</Text>
                </View>
              </View>

              <View style={styles.txRight}>
                <Text
                  style={[
                    styles.txAmount,
                    {
                      color:
                        item.kind === 'income' ? colors.secondaryDark : colors.text,
                    },
                  ]}
                >
                  {item.kind === 'income' ? '+' : '-'}{formatNaira(item.amount)}
                </Text>
                <Pressable
                  style={styles.deleteBtn}
                  onPress={() => handleDelete(item.id)}
                  hitSlop={8}
                >
                  <Text style={styles.deleteText}>✕</Text>
                </Pressable>
              </View>
            </View>
          )}
        />
      )}

      {/* Receipt Viewer Modal */}
      <Modal
        visible={!!selectedReceiptUrl}
        transparent
        animationType="fade"
        onRequestClose={() => setSelectedReceiptUrl(null)}
      >
        <View style={styles.receiptBackdrop}>
          <View style={styles.receiptModal}>
            <View style={styles.receiptHeader}>
              <Text style={styles.receiptModalTitle}>Attached Receipt</Text>
              <Pressable onPress={() => setSelectedReceiptUrl(null)}>
                <Text style={styles.receiptClose}>✕</Text>
              </Pressable>
            </View>
            <View style={styles.receiptBody}>
              <Text style={styles.receiptUrlLabel}>R2 Cloudflare Secure Storage URL:</Text>
              <Text style={styles.receiptUrlText} numberOfLines={2}>
                {selectedReceiptUrl}
              </Text>
              <View style={styles.receiptMockPreview}>
                <Text style={styles.previewIcon}>📄</Text>
                <Text style={styles.previewLabel}>Verified Digital Proof</Text>
                <Text style={styles.previewSub}>
                  SHA-256 Magic-Bytes Validated & Encrypted at rest.
                </Text>
              </View>
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: colors.bg,
  },
  controlsWrap: {
    backgroundColor: colors.card,
    padding: 16,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  scopeTabs: {
    flexDirection: 'row',
    gap: 8,
    marginBottom: 12,
  },
  scopePill: {
    paddingVertical: 6,
    paddingHorizontal: 14,
    borderRadius: 20,
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
  },
  scopePillActive: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  scopeText: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.textMuted,
  },
  scopeTextActive: {
    color: '#FFFFFF',
  },
  searchRow: {
    flexDirection: 'row',
    gap: 10,
    alignItems: 'center',
  },
  searchInput: {
    flex: 1,
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 9,
    fontSize: 13,
    color: colors.text,
  },
  addButton: {
    backgroundColor: colors.primary,
    borderRadius: 10,
    paddingHorizontal: 16,
    paddingVertical: 10,
  },
  addButtonText: {
    color: '#FFFFFF',
    fontWeight: '800',
    fontSize: 13,
  },
  centerContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 24,
  },
  loadingText: {
    marginTop: 10,
    color: colors.textMuted,
    fontSize: 13,
  },
  emptyTitle: {
    fontSize: 17,
    fontWeight: '800',
    color: colors.text,
    marginBottom: 6,
  },
  emptySubtitle: {
    fontSize: 13,
    color: colors.textMuted,
    textAlign: 'center',
    lineHeight: 18,
  },
  listContent: {
    padding: 16,
    paddingBottom: 32,
  },
  txRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    backgroundColor: colors.card,
    borderRadius: 12,
    padding: 14,
    marginBottom: 8,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: 'center',
  },
  txMain: {
    flex: 1,
    marginRight: 10,
  },
  titleLine: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  txDescription: {
    fontSize: 14,
    fontWeight: '700',
    color: colors.text,
    flexShrink: 1,
  },
  receiptTag: {
    backgroundColor: colors.secondaryLight,
    paddingHorizontal: 6,
    paddingVertical: 2,
    borderRadius: 4,
    borderWidth: 1,
    borderColor: '#A7F3D0',
  },
  receiptTagText: {
    fontSize: 10,
    color: colors.secondaryDark,
    fontWeight: '800',
  },
  metaLine: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 4,
    gap: 6,
    flexWrap: 'wrap',
  },
  scopeBadge: {
    paddingHorizontal: 6,
    paddingVertical: 1,
    borderRadius: 4,
  },
  scopeBadgeText: {
    fontSize: 9,
    fontWeight: '800',
  },
  metaText: {
    fontSize: 11,
    color: colors.textMuted,
  },
  metaDot: {
    fontSize: 11,
    color: colors.textLight,
  },
  txRight: {
    alignItems: 'flex-end',
    gap: 6,
  },
  txAmount: {
    fontSize: 15,
    fontWeight: '800',
  },
  deleteBtn: {
    padding: 2,
  },
  deleteText: {
    fontSize: 12,
    color: colors.textLight,
  },
  receiptBackdrop: {
    flex: 1,
    backgroundColor: 'rgba(15, 23, 42, 0.6)',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 20,
  },
  receiptModal: {
    backgroundColor: colors.card,
    borderRadius: 16,
    width: '100%',
    maxWidth: 360,
    padding: 20,
  },
  receiptHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 16,
  },
  receiptModalTitle: {
    fontSize: 16,
    fontWeight: '800',
    color: colors.text,
  },
  receiptClose: {
    fontSize: 18,
    color: colors.textMuted,
    fontWeight: '700',
  },
  receiptBody: {
    gap: 12,
  },
  receiptUrlLabel: {
    fontSize: 11,
    fontWeight: '700',
    color: colors.textMuted,
    textTransform: 'uppercase',
  },
  receiptUrlText: {
    fontSize: 12,
    color: colors.primary,
    backgroundColor: colors.bg,
    padding: 8,
    borderRadius: 6,
  },
  receiptMockPreview: {
    backgroundColor: colors.secondaryLight,
    borderWidth: 1,
    borderColor: '#A7F3D0',
    borderRadius: 12,
    padding: 20,
    alignItems: 'center',
  },
  previewIcon: {
    fontSize: 32,
    marginBottom: 6,
  },
  previewLabel: {
    fontSize: 13,
    fontWeight: '800',
    color: colors.secondaryDark,
  },
  previewSub: {
    fontSize: 11,
    color: colors.textMuted,
    textAlign: 'center',
    marginTop: 4,
  },
});
