import React, { useState } from 'react';
import { SafeAreaView, StatusBar, StyleSheet, View } from 'react-native';
import { colors } from './src/theme/colors';
import { BrandHeader } from './src/components/BrandHeader';
import { BottomTabBar, TabKey } from './src/components/BottomTabBar';
import { AddTransactionModal } from './src/components/AddTransactionModal';
import { AuthScreen } from './src/screens/AuthScreen';
import { OverviewScreen } from './src/screens/OverviewScreen';
import { TransactionsScreen } from './src/screens/TransactionsScreen';
import { BudgetsScreen } from './src/screens/BudgetsScreen';
import { SavingsScreen } from './src/screens/SavingsScreen';
import { LoansScreen } from './src/screens/LoansScreen';
import { ReportsScreen } from './src/screens/ReportsScreen';
import { EducationScreen } from './src/screens/EducationScreen';
import { NotificationPrefsScreen } from './src/screens/NotificationPrefsScreen';
import { ProfileScreen } from './src/screens/ProfileScreen';
import { FinancialPersona, Transaction } from './src/types';
import { api } from './src/api/client';

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState<boolean>(false);
  const [userEmail, setUserEmail] = useState<string>('demo@naijapocket.ng');
  const [currentPersona, setCurrentPersona] = useState<FinancialPersona>('general');
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  const [moreSubScreen, setMoreSubScreen] = useState<
    'profile' | 'loans' | 'reports' | 'education' | 'notifications'
  >('profile');
  const [isAddModalVisible, setIsAddModalVisible] = useState<boolean>(false);
  const [unreadNotifications, setUnreadNotifications] = useState<number>(2);

  const handleAuthenticated = (userId: string, email: string) => {
    setIsAuthenticated(true);
    setUserEmail(email);
    api.setUserId(userId);
    api.setToken(`test-user-${userId}`);
  };

  const handleLogout = () => {
    setIsAuthenticated(false);
    api.setToken(null);
  };

  const handleTransactionAdded = (_tx: Transaction) => {
    // Transaction successfully persisted to backend
  };

  if (!isAuthenticated) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  return (
    <SafeAreaView style={styles.safeArea}>
      <StatusBar barStyle="dark-content" backgroundColor={colors.card} />

      {/* Global Brand Header */}
      <BrandHeader
        persona={currentPersona}
        unreadCount={unreadNotifications}
        onNotificationsPress={() => {
          setActiveTab('more');
          setMoreSubScreen('notifications');
        }}
        onProfilePress={() => {
          setActiveTab('more');
          setMoreSubScreen('profile');
        }}
      />

      {/* Main Screen Body */}
      <View style={styles.screenContainer}>
        {activeTab === 'overview' && (
          <OverviewScreen
            onNavigateTab={(tab) => {
              if (tab === 'more') {
                setActiveTab('more');
                setMoreSubScreen('reports');
              } else {
                setActiveTab(tab);
              }
            }}
            onOpenQuickAdd={() => setIsAddModalVisible(true)}
          />
        )}

        {activeTab === 'transactions' && (
          <TransactionsScreen onOpenAddModal={() => setIsAddModalVisible(true)} />
        )}

        {activeTab === 'budgets' && <BudgetsScreen />}

        {activeTab === 'savings' && <SavingsScreen />}

        {activeTab === 'more' && (
          <>
            {moreSubScreen === 'profile' && (
              <ProfileScreen
                currentPersona={currentPersona}
                userEmail={userEmail}
                onPersonaChange={setCurrentPersona}
                onLogout={handleLogout}
                onNavigateSection={(sec) => setMoreSubScreen(sec)}
              />
            )}
            {moreSubScreen === 'loans' && <LoansScreen />}
            {moreSubScreen === 'reports' && <ReportsScreen />}
            {moreSubScreen === 'education' && <EducationScreen />}
            {moreSubScreen === 'notifications' && <NotificationPrefsScreen />}
          </>
        )}
      </View>

      {/* Reusable Add Transaction Sheet */}
      <AddTransactionModal
        visible={isAddModalVisible}
        onClose={() => setIsAddModalVisible(false)}
        onTransactionAdded={handleTransactionAdded}
      />

      {/* 5-Tab Bottom Navigation Bar */}
      <BottomTabBar
        activeTab={activeTab}
        onTabChange={(tab) => {
          setActiveTab(tab);
          if (tab === 'more') {
            setMoreSubScreen('profile');
          }
        }}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.card,
  },
  screenContainer: {
    flex: 1,
    backgroundColor: colors.bg,
  },
});
