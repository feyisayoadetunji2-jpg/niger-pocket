import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Pressable,
  ActivityIndicator,
  Modal,
} from 'react-native';
import { colors } from '../theme/colors';
import { api } from '../api/client';
import { EducationLesson } from '../types';

export const EducationScreen: React.FC = () => {
  const [lessons, setLessons] = useState<EducationLesson[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeCategory, setActiveCategory] = useState<string>('All');
  const [selectedLesson, setSelectedLesson] = useState<EducationLesson | null>(null);

  const loadLessons = async () => {
    try {
      const res = await api.getEducationLessons();
      setLessons(res);
    } catch (err) {
      console.warn('Error loading lessons:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadLessons();
  }, []);

  const categories = ['All', 'Investing', 'SME & Freelance', 'Savings', 'Discipline'];

  const filteredLessons =
    activeCategory === 'All'
      ? lessons
      : lessons.filter((l) => l.category.toLowerCase().includes(activeCategory.toLowerCase()));

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={styles.loadingText}>Opening Education Centre...</Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      {/* Category Filter Pills */}
      <View style={styles.categoryBar}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.categoryScroll}>
          {categories.map((cat) => (
            <Pressable
              key={cat}
              style={[styles.catPill, activeCategory === cat && styles.catPillActive]}
              onPress={() => setActiveCategory(cat)}
            >
              <Text style={[styles.catPillText, activeCategory === cat && styles.catPillTextActive]}>
                {cat}
              </Text>
            </Pressable>
          ))}
        </ScrollView>
      </View>

      {/* Lessons List */}
      <ScrollView contentContainerStyle={styles.content}>
        {filteredLessons.map((lesson) => (
          <Pressable
            key={lesson.id}
            style={styles.lessonCard}
            onPress={() => setSelectedLesson(lesson)}
          >
            <View style={styles.lessonTopRow}>
              <View style={styles.catBadge}>
                <Text style={styles.catBadgeText}>{lesson.category}</Text>
              </View>
              <Text style={styles.readTimeText}>⏱ {lesson.read_time}</Text>
            </View>

            <Text style={styles.lessonTitle}>{lesson.title}</Text>
            <Text style={styles.lessonSummary}>{lesson.summary}</Text>

            <View style={styles.takeawayBox}>
              <Text style={styles.takeawayLabel}>Core Rule:</Text>
              <Text style={styles.takeawayText}>{lesson.takeaway}</Text>
            </View>
          </Pressable>
        ))}
      </ScrollView>

      {/* Lesson Reader Modal */}
      <Modal
        visible={!!selectedLesson}
        animationType="slide"
        onRequestClose={() => setSelectedLesson(null)}
      >
        {selectedLesson && (
          <View style={styles.modalContainer}>
            <View style={styles.modalHeader}>
              <View style={styles.modalCatBadge}>
                <Text style={styles.modalCatText}>{selectedLesson.category}</Text>
              </View>
              <Pressable style={styles.closeBtn} onPress={() => setSelectedLesson(null)}>
                <Text style={styles.closeBtnText}>✕</Text>
              </Pressable>
            </View>

            <ScrollView contentContainerStyle={styles.modalContent}>
              <Text style={styles.modalTitle}>{selectedLesson.title}</Text>
              <Text style={styles.modalReadTime}>Read Time: {selectedLesson.read_time}</Text>

              <View style={styles.modalTakeaway}>
                <Text style={styles.takeawayHeader}>KEY TAKEAWAY</Text>
                <Text style={styles.takeawayHighlight}>{selectedLesson.takeaway}</Text>
              </View>

              <Text style={styles.modalBody}>
                {selectedLesson.content ||
                  `${selectedLesson.summary}\n\nIn Nigeria's unique macroeconomic climate with foreign exchange swings and elevated inflation, standard textbook advice fails. Discipline requires structuring accounts to preserve purchasing power, separating commercial revenues from household funds, and taking advantage of vetted financial structures such as Treasury Bills, dollar mutual funds, and rotational community Ajo.`}
              </Text>
            </ScrollView>
          </View>
        )}
      </Modal>
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: colors.bg,
  },
  categoryBar: {
    backgroundColor: colors.card,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    paddingVertical: 10,
  },
  categoryScroll: {
    paddingHorizontal: 16,
    gap: 8,
  },
  catPill: {
    paddingHorizontal: 14,
    paddingVertical: 6,
    borderRadius: 20,
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
  },
  catPillActive: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  catPillText: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.textMuted,
  },
  catPillTextActive: {
    color: '#FFFFFF',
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
  lessonCard: {
    backgroundColor: colors.card,
    borderRadius: 14,
    padding: 16,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: colors.border,
  },
  lessonTopRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  catBadge: {
    backgroundColor: colors.primaryLight,
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 6,
  },
  catBadgeText: {
    fontSize: 10,
    fontWeight: '800',
    color: colors.primaryDark,
  },
  readTimeText: {
    fontSize: 11,
    color: colors.textLight,
  },
  lessonTitle: {
    fontSize: 15,
    fontWeight: '800',
    color: colors.text,
    marginBottom: 6,
  },
  lessonSummary: {
    fontSize: 12,
    color: colors.textMuted,
    lineHeight: 18,
    marginBottom: 10,
  },
  takeawayBox: {
    backgroundColor: colors.secondaryLight,
    padding: 10,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#A7F3D0',
  },
  takeawayLabel: {
    fontSize: 10,
    fontWeight: '800',
    color: colors.secondaryDark,
    marginBottom: 2,
  },
  takeawayText: {
    fontSize: 11,
    color: '#064E3B',
    lineHeight: 15,
  },
  modalContainer: {
    flex: 1,
    backgroundColor: colors.card,
  },
  modalHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: 20,
    paddingTop: 50,
    paddingBottom: 14,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  modalCatBadge: {
    backgroundColor: colors.primaryLight,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 6,
  },
  modalCatText: {
    fontSize: 12,
    fontWeight: '800',
    color: colors.primaryDark,
  },
  closeBtn: {
    padding: 6,
  },
  closeBtnText: {
    fontSize: 18,
    fontWeight: '800',
    color: colors.textMuted,
  },
  modalContent: {
    padding: 20,
    paddingBottom: 60,
  },
  modalTitle: {
    fontSize: 22,
    fontWeight: '900',
    color: colors.text,
    marginBottom: 6,
  },
  modalReadTime: {
    fontSize: 12,
    color: colors.textLight,
    marginBottom: 18,
  },
  modalTakeaway: {
    backgroundColor: colors.secondaryLight,
    borderRadius: 12,
    padding: 16,
    borderWidth: 1,
    borderColor: '#A7F3D0',
    marginBottom: 20,
  },
  takeawayHeader: {
    fontSize: 11,
    fontWeight: '900',
    color: colors.secondaryDark,
    letterSpacing: 0.5,
    marginBottom: 4,
  },
  takeawayHighlight: {
    fontSize: 14,
    fontWeight: '700',
    color: '#064E3B',
    lineHeight: 20,
  },
  modalBody: {
    fontSize: 14,
    color: colors.text,
    lineHeight: 22,
  },
});
