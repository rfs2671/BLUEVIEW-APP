import React, { useState, useEffect } from 'react';
import {
  View,
  Text,
  StyleSheet,
  Animated,
  ActivityIndicator,
  Platform,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import AsyncStorage from '@react-native-async-storage/async-storage';
import {
  Nfc,
  CheckCircle,
  XCircle,
  MapPin,
  User,
  AlertCircle,
} from 'lucide-react-native';
import AnimatedBackground from '../../src/components/AnimatedBackground';
import { GlassCard, IconPod } from '../../src/components/GlassCard';
import GlassButton from '../../src/components/GlassButton';
import GlassInput from '../../src/components/GlassInput';
import OfflineNotice from '../../src/components/OfflineNotice';
import { settleFetch, isOfflineError } from '../../src/utils/offlineState';
import { useToast } from '../../src/components/Toast';
import { useCheckIns } from '../../src/hooks/useCheckIns';
import { useProjects } from '../../src/hooks/useProjects';
import OfflineIndicator from '../../src/components/OfflineIndicator';
import apiClient from '../../src/utils/api';
import { spacing, borderRadius, typography } from '../../src/styles/theme';
import { semantic, withAlpha } from '../../src/styles/semanticColors';
import { useTheme } from '../../src/context/ThemeContext';
import { backOr } from '../../src/utils/goBack';

const WORKER_PROFILE_KEY = 'blueview_worker_profile';
const WORKER_ID_KEY = 'blueview_worker_id';

export default function NfcCheckInScreen() {
  const { colors, isDark } = useTheme();
  const s = buildStyles(colors, isDark);
  const router = useRouter();
  const { tag: tagId, projectId } = useLocalSearchParams();
  const toast = useToast();
  const { createCheckIn } = useCheckIns();
  const { getProjectById } = useProjects();

  // States for the check-in flow
  const [status, setStatus] = useState('loading'); // loading, register, checking_in, success, error
  const [tagInfo, setTagInfo] = useState(null);
  const [workerProfile, setWorkerProfile] = useState(null);
  const [errorMessage, setErrorMessage] = useState('');
  // OFFLINE vs EMPTY, at the gate. 'tag' = the server answered and the tag is
  // not usable ("not registered"). 'offline' / 'error' = we never got an
  // answer. To a worker standing at a turnstile those mean opposite things:
  // one is "your badge is wrong", the other is "we can't reach the server".
  const [errorKind, setErrorKind] = useState('tag');
  const [pulseAnim] = useState(new Animated.Value(1));

  // Registration form fields
  const [formPhone, setFormPhone] = useState('');
  const [formName, setFormName] = useState('');
  const [formTrade, setFormTrade] = useState('');
  const [formCompany, setFormCompany] = useState('');
  const [registering, setRegistering] = useState(false);

  // Check-in result
  const [checkInResult, setCheckInResult] = useState(null);

  useEffect(() => {
    initializeCheckIn();
  }, [tagId]);

  useEffect(() => {
    if (status === 'checking_in') {
      startPulseAnimation();
    }
  }, [status]);

  const startPulseAnimation = () => {
    Animated.loop(
      Animated.sequence([
        Animated.timing(pulseAnim, {
          toValue: 1.2,
          duration: 600,
          useNativeDriver: true,
        }),
        Animated.timing(pulseAnim, {
          toValue: 1,
          duration: 600,
          useNativeDriver: true,
        }),
      ])
    ).start();
  };

  const initializeCheckIn = async () => {
    try {
      if (!tagId) {
        setStatus('error');
        setErrorKind('tag');
        setErrorMessage('No NFC tag detected. Please tap an NFC tag to check in.');
        return;
      }

      // The tag lookup is the discriminator: a 404 means this tag is not
      // registered to a site; an offline failure means we never asked.
      const lookup = await settleFetch(() => apiClient.get(`/api/nfc/tags/${tagId}`));
      if (lookup.status !== 'ok') {
        console.error('Failed to look up NFC tag:', lookup.error);
        setStatus('error');
        setErrorKind(lookup.status);
        setErrorMessage(
          lookup.status === 'offline'
            ? 'This tag could not be checked because the server is unreachable. The tag may well be valid — do not treat this as an unregistered badge.'
            : (lookup.error?.response?.data?.detail || 'Could not find this NFC tag. Contact site admin.')
        );
        return;
      }
      setTagInfo(lookup.data?.data);

      const storedProfile = await AsyncStorage.getItem(WORKER_PROFILE_KEY);
      const storedWorkerId = await AsyncStorage.getItem(WORKER_ID_KEY);

      if (storedProfile && storedWorkerId) {
        const profile = JSON.parse(storedProfile);
        setWorkerProfile(profile);
        await performCheckIn(storedWorkerId, profile.phone);
      } else {
        setStatus('register');
      }
    } catch (error) {
      console.error('Failed to initialize check-in:', error);
      setStatus('error');
      setErrorKind(isOfflineError(error) ? 'offline' : 'tag');
      setErrorMessage(error.response?.data?.detail || 'Could not find this NFC tag. Contact site admin.');
    }
  };

  const performCheckIn = async (workerId, phone) => {
    setStatus('checking_in');
    try {
      const result = await createCheckIn({
        worker_id: workerId,
        tag_id: tagId,
        phone: phone,
        project_id: tagInfo?.project_id || projectId,
      });

      setCheckInResult(result);
      setStatus('success');

      setTimeout(() => {
        if (Platform.OS === 'web') {
          window.close();
        }
      }, 3000);
    } catch (error) {
      console.error('Check-in failed:', error);
      setStatus('error');
      setErrorKind(isOfflineError(error) ? 'offline' : 'tag');
      setErrorMessage(
        isOfflineError(error)
          ? 'The check-in could not reach the server, so you are NOT checked in. Reconnect and tap again — nothing was recorded on this device.'
          : (error.response?.data?.detail || 'Check-in failed. Please try again.')
      );
    }
  };

  const handleRegister = async () => {
    if (!formPhone.trim() || !formName.trim() || !formTrade.trim() || !formCompany.trim()) {
      toast.error('Error', 'Please fill in all fields');
      return;
    }

    setRegistering(true);
    try {
      const deviceId = `WEB_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;

      const result = await apiClient.post('/api/nfc/register-worker', {
        phone: formPhone,
        name: formName,
        trade: formTrade,
        company: formCompany,
        device_id: deviceId,
      });

      const profile = {
        phone: formPhone,
        name: formName,
        trade: formTrade,
        company: formCompany,
        deviceId: deviceId,
        registeredAt: new Date().toISOString(),
      };

      await AsyncStorage.setItem(WORKER_PROFILE_KEY, JSON.stringify(profile));
      await AsyncStorage.setItem(WORKER_ID_KEY, result.data.worker_id);

      setWorkerProfile(profile);
      await performCheckIn(result.data.worker_id, formPhone);
    } catch (error) {
      console.error('Registration failed:', error);
      // Registration mints a server-side worker_id — nothing is stored locally
      // on failure, so the worker is not registered and not checked in.
      if (isOfflineError(error)) {
        toast.error('Offline', 'Registration needs a connection. You are not registered and not checked in.');
      } else {
        toast.error('Error', error.response?.data?.detail || 'Registration failed. Please try again.');
      }
      setRegistering(false);
    }
  };

  // Loading state
  if (status === 'loading') {
    return (
      <AnimatedBackground>
        <SafeAreaView style={s.container} edges={['top']}>
          <View style={s.centerContent}>
            <ActivityIndicator size="large" color={colors.text.primary} />
            <Text style={s.loadingText}>Detecting site...</Text>
          </View>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  // Error state. A connectivity failure gets the neutral offline treatment —
  // the red "Check-In Failed" badge reads as "this tag/worker was rejected",
  // which is a different (and unearned) accusation.
  if (status === 'error') {
    const isConnectivity = errorKind === 'offline' || errorKind === 'error';
    return (
      <AnimatedBackground>
        <SafeAreaView style={s.container} edges={['top']}>
          <View style={s.centerContent}>
            {isConnectivity ? (
              <OfflineNotice mode={errorKind} detail={errorMessage} />
            ) : (
              <>
                <View style={s.errorIcon}>
                  <XCircle size={80} strokeWidth={1.5} color={colors.status.error} />
                </View>
                <Text style={s.errorTitle}>Check-In Failed</Text>
                <Text style={s.errorMessage}>{errorMessage}</Text>
              </>
            )}
            <GlassButton
              title="Try Again"
              onPress={() => backOr(router, '/')}
              style={s.actionBtn}
            />
          </View>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  // Registration form
  if (status === 'register') {
    return (
      <AnimatedBackground>
        <SafeAreaView style={s.container} edges={['top', 'bottom']}>
          <View style={s.registerContent}>
            {/* Site Info */}
            {tagInfo && (
              <GlassCard style={s.siteCard}>
                <View style={s.siteIcon}>
                  <MapPin size={24} strokeWidth={1.5} color={semantic.neutral} />
                </View>
                <Text style={s.siteName}>{tagInfo.project_name || 'Job Site'}</Text>
                <Text style={s.siteLocation}>{tagInfo.location_description || 'Check-In Point'}</Text>
              </GlassCard>
            )}

            {/* Registration Form */}
            <GlassCard style={s.formCard}>
              <View style={s.formHeader}>
                <User size={24} strokeWidth={1.5} color={colors.text.primary} />
                <Text style={s.formTitle}>Worker Registration</Text>
              </View>
              <Text style={s.formDesc}>
                First time here? Register to check in automatically next time.
              </Text>

              <GlassInput
                value={formPhone}
                onChangeText={setFormPhone}
                placeholder="Phone Number"
                keyboardType="phone-pad"
                style={s.input}
              />
              <GlassInput
                value={formName}
                onChangeText={setFormName}
                placeholder="Full Name"
                style={s.input}
              />
              <GlassInput
                value={formTrade}
                onChangeText={setFormTrade}
                placeholder="Trade (e.g., Electrician, Carpenter)"
                style={s.input}
              />
              <GlassInput
                value={formCompany}
                onChangeText={setFormCompany}
                placeholder="Company Name"
                style={s.input}
              />

              <GlassButton
                title={registering ? 'Registering...' : 'Register & Check In'}
                onPress={handleRegister}
                loading={registering}
                disabled={registering}
                style={s.registerBtn}
              />
            </GlassCard>
          </View>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  // Checking in state
  if (status === 'checking_in') {
    return (
      <AnimatedBackground>
        <SafeAreaView style={s.container} edges={['top']}>
          <View style={s.centerContent}>
            <Animated.View style={[s.checkingIcon, { transform: [{ scale: pulseAnim }] }]}>
              <Nfc size={60} strokeWidth={1} color={colors.primary} />
            </Animated.View>
            <Text style={s.checkingTitle}>Checking you in...</Text>
            <Text style={s.checkingName}>{workerProfile?.name || 'Worker'}</Text>
            <ActivityIndicator size="large" color={colors.primary} style={s.spinner} />
          </View>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  // Success state
  if (status === 'success') {
    return (
      <AnimatedBackground>
        <SafeAreaView style={s.container} edges={['top']}>
          <View style={s.centerContent}>
            <View style={s.successIcon}>
              <CheckCircle size={100} strokeWidth={1.5} color={semantic.verified} />
            </View>
            <Text style={s.successTitle}>Checked In!</Text>
            <Text style={s.successMessage}>All books signed.</Text>
            
            {checkInResult && (
              <GlassCard style={s.resultCard}>
                <Text style={s.resultName}>{checkInResult.worker_name || workerProfile?.name}</Text>
                <Text style={s.resultProject}>{checkInResult.project_name || tagInfo?.project_name}</Text>
                <Text style={s.resultTime}>
                  {new Date(checkInResult.timestamp || Date.now()).toLocaleTimeString('en-US', {
                    hour: '2-digit',
                    minute: '2-digit',
                  })}
                </Text>
              </GlassCard>
            )}

            <Text style={s.autoCloseText}>This page will close automatically...</Text>
          </View>
        </SafeAreaView>
      </AnimatedBackground>
    );
  }

  return null;
}

function buildStyles(colors, isDark) {
  return StyleSheet.create({
  container: {
    flex: 1,
  },
  centerContent: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: spacing.xl,
  },
  loadingText: {
    color: colors.text.muted,
    fontSize: 16,
    marginTop: spacing.lg,
  },
  // Error styles
  errorIcon: {
    marginBottom: spacing.xl,
  },
  errorTitle: {
    fontSize: 24,
    fontFamily: typography.display, fontWeight: '800',
    color: colors.status.error,
    marginBottom: spacing.sm,
  },
  errorMessage: {
    fontSize: 14,
    color: colors.text.muted,
    textAlign: 'center',
    maxWidth: 300,
    marginBottom: spacing.xl,
    lineHeight: 22,
  },
  actionBtn: {
    minWidth: 160,
  },
  // Register styles
  registerContent: {
    flex: 1,
    padding: spacing.lg,
    justifyContent: 'center',
  },
  siteCard: {
    alignItems: 'center',
    marginBottom: spacing.xl,
  },
  siteIcon: {
    width: 56,
    height: 56,
    borderRadius: borderRadius.full,
    backgroundColor: withAlpha('#94a3b8', 0.2),
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: spacing.md,
  },
  siteName: {
    fontSize: 24,
    fontWeight: '400',
    color: colors.text.primary,
    marginBottom: spacing.xs,
  },
  siteLocation: {
    fontSize: 14,
    color: colors.text.muted,
  },
  formCard: {
    padding: spacing.lg,
  },
  formHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    marginBottom: spacing.sm,
  },
  formTitle: {
    fontSize: 20,
    fontWeight: '500',
    color: colors.text.primary,
  },
  formDesc: {
    fontSize: 14,
    color: colors.text.muted,
    marginBottom: spacing.lg,
  },
  input: {
    marginBottom: spacing.md,
  },
  registerBtn: {
    marginTop: spacing.md,
    backgroundColor: semantic.verified,
    borderColor: semantic.verified,
  },
  // Checking in styles
  checkingIcon: {
    width: 120,
    height: 120,
    borderRadius: 60,
    backgroundColor: withAlpha(colors.primary, 0.1),
    borderWidth: 2,
    borderColor: withAlpha(colors.primary, 0.3),
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: spacing.xl,
  },
  checkingTitle: {
    fontSize: 20,
    fontFamily: typography.display, fontWeight: '800',
    color: colors.text.primary,
    marginBottom: spacing.xs,
  },
  checkingName: {
    fontSize: 18,
    color: colors.primary,
    fontWeight: '500',
    marginBottom: spacing.lg,
  },
  spinner: {
    marginTop: spacing.md,
  },
  // Success styles
  successIcon: {
    marginBottom: spacing.xl,
  },
  successTitle: {
    fontSize: 32,
    fontFamily: typography.display, fontWeight: '800',
    color: semantic.verified,
    marginBottom: spacing.xs,
  },
  successMessage: {
    fontSize: 18,
    color: colors.text.muted,
    marginBottom: spacing.xl,
  },
  resultCard: {
    alignItems: 'center',
    minWidth: 280,
    marginBottom: spacing.xl,
  },
  resultName: {
    fontSize: 22,
    fontWeight: '400',
    color: colors.text.primary,
    marginBottom: spacing.xs,
  },
  resultProject: {
    fontSize: 14,
    color: colors.text.muted,
    marginBottom: spacing.md,
  },
  resultTime: {
    fontSize: 48,
    fontFamily: typography.num, fontWeight: '600',
    color: colors.text.primary,
  },
  autoCloseText: {
    fontSize: 12,
    color: colors.text.subtle,
    fontStyle: 'italic',
  },
});
}
