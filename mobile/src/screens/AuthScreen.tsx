import React, { useState } from 'react';
import { View, Text, TextInput, Pressable, StyleSheet, ActivityIndicator, Alert, SafeAreaView, ScrollView } from 'react-native';
import { colors } from '../theme/colors';

interface AuthScreenProps {
  onAuthenticated: (userId: string, email: string) => void;
}

export const AuthScreen: React.FC<AuthScreenProps> = ({ onAuthenticated }) => {
  const [isLogin, setIsLogin] = useState(true);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async () => {
    if (!email || !password) {
      Alert.alert('Missing Fields', 'Please enter both email and password.');
      return;
    }
    setLoading(true);
    // Simulate Supabase or direct auth
    setTimeout(() => {
      setLoading(false);
      onAuthenticated('user_' + Date.now(), email);
    }, 600);
  };

  const handleBypassDemo = () => {
    onAuthenticated('demo_user_phase10', 'demo@naijapocket.ng');
  };

  return (
    <SafeAreaView style={styles.safeArea}>
      <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
        <View style={styles.brandBox}>
          <View style={styles.logoBadge}>
            <Text style={styles.logoText}>₦</Text>
          </View>
          <Text style={styles.brandName}>NaijaPocket</Text>
          <Text style={styles.tagline}>YOUR MONEY. YOUR CONTROL. YOUR FUTURE.</Text>
        </View>

        <View style={styles.card}>
          <Text style={styles.formTitle}>
            {isLogin ? 'Sign In to Your Vault' : 'Create Free Account'}
          </Text>
          <Text style={styles.formSubtitle}>
            {isLogin
              ? 'Access your personal and business naira records securely.'
              : 'Join thousands building financial resilience across Nigeria.'}
          </Text>

          {!isLogin && (
            <View style={styles.inputGroup}>
              <Text style={styles.label}>Full Name / Business Name</Text>
              <TextInput
                style={styles.input}
                placeholder="e.g. Chinedu Okafor"
                value={fullName}
                onChangeText={setFullName}
                placeholderTextColor={colors.textLight}
              />
            </View>
          )}

          <View style={styles.inputGroup}>
            <Text style={styles.label}>Email Address</Text>
            <TextInput
              style={styles.input}
              placeholder="e.g. you@example.ng"
              keyboardType="email-address"
              autoCapitalize="none"
              value={email}
              onChangeText={setEmail}
              placeholderTextColor={colors.textLight}
            />
          </View>

          <View style={styles.inputGroup}>
            <Text style={styles.label}>Password</Text>
            <TextInput
              style={styles.input}
              placeholder="••••••••"
              secureTextEntry
              value={password}
              onChangeText={setPassword}
              placeholderTextColor={colors.textLight}
            />
          </View>

          <Pressable
            style={[styles.primaryButton, loading && styles.buttonDisabled]}
            onPress={handleSubmit}
            disabled={loading}
          >
            {loading ? (
              <ActivityIndicator color="#FFFFFF" />
            ) : (
              <Text style={styles.primaryButtonText}>
                {isLogin ? 'Sign In to Account' : 'Create Account'}
              </Text>
            )}
          </Pressable>

          <Pressable style={styles.switchModeBtn} onPress={() => setIsLogin(!isLogin)}>
            <Text style={styles.switchModeText}>
              {isLogin ? "Don't have an account? Sign Up" : 'Already have an account? Sign In'}
            </Text>
          </Pressable>

          <View style={styles.divider}>
            <View style={styles.dividerLine} />
            <Text style={styles.dividerText}>OR QUICK PREVIEW</Text>
            <View style={styles.dividerLine} />
          </View>

          <Pressable style={styles.demoButton} onPress={handleBypassDemo}>
            <Text style={styles.demoButtonText}>⚡ Instant Preview (Test & Review Mode)</Text>
          </Pressable>
        </View>

        <View style={styles.footerNote}>
          <Text style={styles.footerText}>
            🔒 100% Non-Custodial Record Keeping. We never hold your deposits or debit your bank.
          </Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.bg,
  },
  container: {
    padding: 24,
    justifyContent: 'center',
    flexGrow: 1,
  },
  brandBox: {
    alignItems: 'center',
    marginBottom: 28,
  },
  logoBadge: {
    width: 64,
    height: 64,
    borderRadius: 18,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 12,
    shadowColor: colors.primary,
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.3,
    shadowRadius: 8,
    elevation: 4,
  },
  logoText: {
    color: '#FFFFFF',
    fontSize: 34,
    fontWeight: '900',
  },
  brandName: {
    fontSize: 28,
    fontWeight: '900',
    color: colors.primaryDark,
    letterSpacing: -0.5,
  },
  tagline: {
    fontSize: 10,
    fontWeight: '700',
    color: colors.secondaryDark,
    letterSpacing: 1.5,
    marginTop: 6,
  },
  card: {
    backgroundColor: colors.card,
    borderRadius: 18,
    padding: 24,
    borderWidth: 1,
    borderColor: colors.border,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.05,
    shadowRadius: 6,
    elevation: 3,
  },
  formTitle: {
    fontSize: 20,
    fontWeight: '800',
    color: colors.text,
    marginBottom: 4,
  },
  formSubtitle: {
    fontSize: 13,
    color: colors.textMuted,
    marginBottom: 20,
    lineHeight: 18,
  },
  inputGroup: {
    marginBottom: 16,
  },
  label: {
    fontSize: 12,
    fontWeight: '700',
    color: colors.textMuted,
    marginBottom: 6,
    textTransform: 'uppercase',
  },
  input: {
    backgroundColor: colors.bg,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 15,
    color: colors.text,
  },
  primaryButton: {
    backgroundColor: colors.primary,
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: 'center',
    marginTop: 6,
  },
  buttonDisabled: {
    opacity: 0.7,
  },
  primaryButtonText: {
    color: '#FFFFFF',
    fontSize: 15,
    fontWeight: '800',
  },
  switchModeBtn: {
    alignItems: 'center',
    marginTop: 14,
    paddingVertical: 4,
  },
  switchModeText: {
    fontSize: 13,
    color: colors.primary,
    fontWeight: '700',
  },
  divider: {
    flexDirection: 'row',
    alignItems: 'center',
    marginVertical: 20,
  },
  dividerLine: {
    flex: 1,
    height: 1,
    backgroundColor: colors.border,
  },
  dividerText: {
    fontSize: 10,
    fontWeight: '700',
    color: colors.textLight,
    paddingHorizontal: 10,
    letterSpacing: 0.5,
  },
  demoButton: {
    backgroundColor: colors.secondaryLight,
    borderWidth: 1,
    borderColor: '#A7F3D0',
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: 'center',
  },
  demoButtonText: {
    color: colors.secondaryDark,
    fontSize: 13,
    fontWeight: '800',
  },
  footerNote: {
    marginTop: 24,
    paddingHorizontal: 16,
    alignItems: 'center',
  },
  footerText: {
    fontSize: 11,
    color: colors.textMuted,
    textAlign: 'center',
    lineHeight: 16,
  },
});
