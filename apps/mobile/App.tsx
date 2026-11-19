import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StatusBar as NativeStatusBar,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import * as Location from 'expo-location';
import * as SecureStore from 'expo-secure-store';
import * as Crypto from 'expo-crypto';
import { bearingDegrees, deriveSpeedKph, distanceMeters, normalizeHeading, shouldAcceptAccuracy } from './src/geo.mjs';

type Probe = {
  sample_id: string;
  latitude: number;
  longitude: number;
  speed_kph: number;
  observed_at: string;
  gps_accuracy_m: number;
  heading_deg: number;
};

type StoredConfig = { apiBaseUrl: string; ingestKey: string };
type Metrics = { captured: number; uploaded: number; rejected: number; unmatched: number; duplicates: number; failures: number };

const CONFIG_KEY = 'trafiku.collector.config.v1';
const CONTRIBUTOR_KEY = 'trafiku.collector.contributor.v1';
const BATCH_SIZE = 8;
const MAX_QUEUE = 100;
const FLUSH_INTERVAL_MS = 15000;

const initialMetrics: Metrics = { captured: 0, uploaded: 0, rejected: 0, unmatched: 0, duplicates: 0, failures: 0 };

function cleanBaseUrl(value: string): string {
  const trimmed = value.trim().replace(/\/+$/, '');
  const parsed = new URL(trimmed);
  if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('Use an http:// or https:// server address.');
  if (parsed.username || parsed.password || parsed.search || parsed.hash) throw new Error('The server URL must not contain credentials, query strings or fragments.');
  return trimmed;
}

function formatCoordinate(value: number | null): string {
  return value === null ? '—' : value.toFixed(6);
}

function formatSeconds(startedAt: number | null): string {
  if (!startedAt) return '00:00';
  const total = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  return hours > 0
    ? `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
    : `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
}

export default function App() {
  const [apiBaseUrl, setApiBaseUrl] = useState('http://192.168.1.100:8091');
  const [ingestKey, setIngestKey] = useState('');
  const [configSaved, setConfigSaved] = useState(false);
  const [serverStatus, setServerStatus] = useState<'unknown' | 'checking' | 'connected' | 'offline'>('unknown');
  const [consent, setConsent] = useState(false);
  const [tracking, setTracking] = useState(false);
  const [tripStopped, setTripStopped] = useState(false);
  const [tripStartedAt, setTripStartedAt] = useState<number | null>(null);
  const [metrics, setMetrics] = useState<Metrics>(initialMetrics);
  const [pendingCount, setPendingCount] = useState(0);
  const [lastFix, setLastFix] = useState<{ latitude: number; longitude: number; accuracy: number; speed: number } | null>(null);
  const [gpsStatus, setGpsStatus] = useState('GPS not active');
  const [message, setMessage] = useState('Configure your local server to begin.');
  const [busy, setBusy] = useState(false);
  const [tripElapsed, setTripElapsed] = useState('00:00');

  const watcherRef = useRef<Location.LocationSubscription | null>(null);
  const previousLocationRef = useRef<Location.LocationObject | null>(null);
  const lastHeadingRef = useRef<number | null>(null);
  const lastHeadingAtRef = useRef<number>(0);
  const queueRef = useRef<Probe[]>([]);
  const flushBusyRef = useRef(false);
  const tripTokenRef = useRef<string | null>(null);
  const contributorTokenRef = useRef<string | null>(null);
  const configRef = useRef<StoredConfig>({ apiBaseUrl, ingestKey });

  useEffect(() => { configRef.current = { apiBaseUrl, ingestKey }; }, [apiBaseUrl, ingestKey]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [storedConfig, storedContributor] = await Promise.all([
          SecureStore.getItemAsync(CONFIG_KEY),
          SecureStore.getItemAsync(CONTRIBUTOR_KEY),
        ]);
        if (!active) return;
        if (storedConfig) {
          const parsed = JSON.parse(storedConfig) as StoredConfig;
          setApiBaseUrl(parsed.apiBaseUrl || '');
          setIngestKey(parsed.ingestKey || '');
          setConfigSaved(Boolean(parsed.apiBaseUrl && parsed.ingestKey));
        }
        if (storedContributor) contributorTokenRef.current = storedContributor;
        else {
          const token = `${Crypto.randomUUID()}${Crypto.randomUUID()}`;
          await SecureStore.setItemAsync(CONTRIBUTOR_KEY, token);
          contributorTokenRef.current = token;
        }
      } catch (error) {
        setMessage(`Secure storage error: ${error instanceof Error ? error.message : 'Unknown error'}`);
      }
    })();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!tracking || !tripStartedAt) return;
    const timer = setInterval(() => setTripElapsed(formatSeconds(tripStartedAt)), 1000);
    return () => clearInterval(timer);
  }, [tracking, tripStartedAt]);

  const baseUrl = useCallback(() => cleanBaseUrl(configRef.current.apiBaseUrl), []);

  const checkServer = useCallback(async (urlOverride?: string) => {
    setServerStatus('checking');
    try {
      const url = urlOverride ? cleanBaseUrl(urlOverride) : baseUrl();
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 7000);
      try {
        const response = await fetch(`${url}/health`, { method: 'GET', signal: controller.signal });
        if (!response.ok) throw new Error(`Server returned HTTP ${response.status}`);
        const body = await response.json();
        if (body.status !== 'ok' || body.database !== 'connected') throw new Error('API responded, but its database is not connected.');
        setServerStatus('connected');
        setMessage(`Connected to ${body.database_name}.`);
        return true;
      } finally {
        clearTimeout(timeout);
      }
    } catch (error) {
      setServerStatus('offline');
      setMessage(error instanceof Error ? error.message : 'Could not reach the server.');
      return false;
    }
  }, [baseUrl]);

  const saveSettings = useCallback(async () => {
    try {
      const url = cleanBaseUrl(apiBaseUrl);
      if (ingestKey.trim().length < 16) throw new Error('The ingest key must be at least 16 characters.');
      setBusy(true);
      await SecureStore.setItemAsync(CONFIG_KEY, JSON.stringify({ apiBaseUrl: url, ingestKey: ingestKey.trim() }));
      setApiBaseUrl(url);
      setConfigSaved(true);
      const ok = await checkServer(url);
      if (ok) setMessage('Server connected. The scoped ingest key is stored securely on this device.');
    } catch (error) {
      setServerStatus('offline');
      setMessage(error instanceof Error ? error.message : 'Could not save settings.');
    } finally {
      setBusy(false);
    }
  }, [apiBaseUrl, ingestKey, checkServer]);

  const flushQueue = useCallback(async (): Promise<boolean> => {
    if (flushBusyRef.current) return false;
    if (!queueRef.current.length) return true;
    if (!tripTokenRef.current || !contributorTokenRef.current) return false;
    flushBusyRef.current = true;
    let allSucceeded = true;
    try {
      while (queueRef.current.length > 0) {
        const batch = queueRef.current.splice(0, BATCH_SIZE);
        setPendingCount(queueRef.current.length + batch.length);
        try {
          const url = baseUrl();
          const response = await fetch(`${url}/v1/observations/batch`, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'X-Ingest-Key': configRef.current.ingestKey,
              'X-Contributor-Token': contributorTokenRef.current,
            },
            body: JSON.stringify({ trip_token: tripTokenRef.current, samples: batch, dry_run: false }),
          });
          if (!response.ok) {
            const bodyText = await response.text();
            throw new Error(`Upload failed (HTTP ${response.status}): ${bodyText.slice(0, 180)}`);
          }
          const body = await response.json();
          const counts = body.counts || {};
          setMetrics((current) => ({
            ...current,
            uploaded: current.uploaded + Number(counts.stored || 0),
            rejected: current.rejected + Number(counts.rejected || 0),
            unmatched: current.unmatched + Number(counts.unmatched || 0),
            duplicates: current.duplicates + Number(counts.duplicates || 0),
          }));
          setPendingCount(queueRef.current.length);
          setMessage(`Uploaded ${Number(counts.stored || 0)} observations. Unmatched: ${Number(counts.unmatched || 0)}.`);
        } catch (error) {
          queueRef.current = [...batch, ...queueRef.current].slice(0, MAX_QUEUE);
          setPendingCount(queueRef.current.length);
          setMetrics((current) => ({ ...current, failures: current.failures + 1 }));
          setServerStatus('offline');
          setMessage(error instanceof Error ? error.message : 'Upload failed. Samples are held in memory for retry.');
          allSucceeded = false;
          break;
        }
      }
    } finally {
      flushBusyRef.current = false;
    }
    if (allSucceeded && queueRef.current.length === 0) setPendingCount(0);
    return allSucceeded && queueRef.current.length === 0;
  }, [baseUrl]);

  const onLocation = useCallback((position: Location.LocationObject) => {
    const { latitude, longitude, accuracy, speed, heading } = position.coords;
    const safeAccuracy = accuracy ?? 999;
    setLastFix({ latitude, longitude, accuracy: safeAccuracy, speed: Math.max(0, (speed ?? 0) * 3.6) });
    setGpsStatus(shouldAcceptAccuracy(safeAccuracy) ? 'GPS signal received' : 'Waiting for a more accurate GPS fix');
    if (!shouldAcceptAccuracy(safeAccuracy)) return;

    const previous = previousLocationRef.current;
    let speedKph: number | null = Number.isFinite(speed) && speed !== null && speed >= 0
      ? speed * 3.6
      : deriveSpeedKph(previous, position);
    if (speedKph === null) speedKph = 0;
    if (!Number.isFinite(speedKph) || speedKph > 180) return;

    let course = Number.isFinite(heading) && heading !== null && heading >= 0
      ? normalizeHeading(heading)
      : null;
    if (previous && distanceMeters(previous.coords, position.coords) >= 5) {
      course = bearingDegrees(previous.coords, position.coords);
    }
    if (course !== null) {
      lastHeadingRef.current = course;
      lastHeadingAtRef.current = position.timestamp;
    } else if (lastHeadingRef.current !== null && position.timestamp - lastHeadingAtRef.current <= 60000) {
      // Reuse a recent course briefly while queued/stopped at a signal.
      course = lastHeadingRef.current;
    }
    previousLocationRef.current = position;
    if (course === null) return; // The API needs a direction to choose a directed road edge.

    const sample: Probe = {
      sample_id: Crypto.randomUUID(),
      latitude,
      longitude,
      speed_kph: Math.max(0, Math.min(180, Number(speedKph.toFixed(1)))),
      observed_at: new Date(position.timestamp).toISOString(),
      gps_accuracy_m: Number(safeAccuracy.toFixed(1)),
      heading_deg: Number(course.toFixed(1)),
    };
    queueRef.current.push(sample);
    if (queueRef.current.length > MAX_QUEUE) queueRef.current.shift();
    setPendingCount(queueRef.current.length);
    setMetrics((current) => ({ ...current, captured: current.captured + 1 }));
    if (queueRef.current.length >= BATCH_SIZE) void flushQueue();
  }, [flushQueue]);

  const startTrip = useCallback(async () => {
    if (!consent) {
      setMessage('Please confirm the location-sharing notice before starting a trip.');
      return;
    }
    if (!configSaved || !configRef.current.ingestKey) {
      setMessage('Save and test your server settings first.');
      return;
    }
    if (queueRef.current.length > 0) {
      setMessage('Upload or clear the pending samples from the previous trip before starting another.');
      return;
    }
    setBusy(true);
    try {
      const connected = await checkServer();
      if (!connected) throw new Error('The server is unreachable. Check that your phone and PC are on the same private Wi-Fi.');
      const servicesEnabled = await Location.hasServicesEnabledAsync();
      if (!servicesEnabled) throw new Error('Enable Location Services in iPhone Settings.');
      const permission = await Location.requestForegroundPermissionsAsync();
      if (permission.status !== 'granted') throw new Error('Location permission was not granted.');
      const contributor = contributorTokenRef.current || `${Crypto.randomUUID()}${Crypto.randomUUID()}`;
      contributorTokenRef.current = contributor;
      await SecureStore.setItemAsync(CONTRIBUTOR_KEY, contributor);
      tripTokenRef.current = `${Crypto.randomUUID()}-${Crypto.randomUUID()}`;
      previousLocationRef.current = null;
      lastHeadingRef.current = null;
      lastHeadingAtRef.current = 0;
      setMetrics(initialMetrics);
      setTripStartedAt(Date.now());
      setTripElapsed('00:00');
      setTripStopped(false);
      setTracking(true);
      setGpsStatus('Waiting for first GPS fix');
      setMessage('Trip recording is active. Keep this app open during this foreground-only test.');
      watcherRef.current = await Location.watchPositionAsync(
        {
          accuracy: Location.Accuracy.BestForNavigation,
          timeInterval: 5000,
          distanceInterval: 5,
          mayShowUserSettingsDialog: true,
        },
        onLocation,
        (reason) => setMessage(`GPS error: ${reason}`),
      );
    } catch (error) {
      setTracking(false);
      tripTokenRef.current = null;
      setMessage(error instanceof Error ? error.message : 'Could not start trip recording.');
    } finally {
      setBusy(false);
    }
  }, [consent, configSaved, checkServer, onLocation]);

  const stopTrip = useCallback(async () => {
    setBusy(true);
    watcherRef.current?.remove();
    watcherRef.current = null;
    setTracking(false);
    setTripStopped(true);
    setGpsStatus('GPS stopped');
    try {
      const flushed = await flushQueue();
      if (flushed) {
        tripTokenRef.current = null;
        setMessage('Trip stopped. All queued samples were processed; check the uploaded, unmatched and rejected counters.');
      } else {
        setMessage('Trip stopped, but some samples remain queued. Use Retry upload while the app stays open.');
      }
    } finally {
      setBusy(false);
    }
  }, [flushQueue]);

  const retryUpload = useCallback(async () => {
    if (!tripTokenRef.current) {
      setMessage('No pending trip token is available. Start a new trip to collect new observations.');
      return;
    }
    setBusy(true);
    const ok = await flushQueue();
    if (ok) {
      tripTokenRef.current = null;
      setMessage('Pending observations uploaded successfully.');
    }
    setBusy(false);
  }, [flushQueue]);

  useEffect(() => {
    if (!tracking) return;
    const timer = setInterval(() => { void flushQueue(); }, FLUSH_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [tracking, flushQueue]);

  useEffect(() => () => { watcherRef.current?.remove(); }, []);

  const statusColor = serverStatus === 'connected' ? '#39D98A' : serverStatus === 'checking' ? '#F6C85F' : '#F07878';
  const trackingColor = tracking ? '#39D98A' : '#8A95A8';

  return (
    <View style={styles.root}>
      <NativeStatusBar barStyle="light-content" />
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          <View style={styles.header}>
            <View>
              <Text style={styles.eyebrow}>PRISHTINA TRAFFIC INTELLIGENCE</Text>
              <Text style={styles.title}>Trafiku</Text>
              <Text style={styles.subtitle}>GPS contribution · Development collector</Text>
            </View>
            <View style={styles.versionPill}><Text style={styles.versionText}>v0.6.2</Text></View>
          </View>

          <View style={styles.statusCard}>
            <View style={styles.statusRow}>
              <View style={[styles.dot, { backgroundColor: statusColor }]} />
              <Text style={styles.statusLabel}>SERVER {serverStatus.toUpperCase()}</Text>
              <View style={styles.statusSpacer} />
              <View style={[styles.dot, { backgroundColor: trackingColor }]} />
              <Text style={styles.statusLabel}>{tracking ? 'RECORDING' : 'STOPPED'}</Text>
            </View>
            <Text style={styles.statusMessage}>{message}</Text>
          </View>

          <View style={styles.card}>
            <View style={styles.sectionHeading}>
              <Text style={styles.sectionTitle}>01 / Server connection</Text>
              <Text style={styles.sectionMeta}>Local test server</Text>
            </View>
            <Text style={styles.label}>API address</Text>
            <TextInput
              value={apiBaseUrl}
              onChangeText={(value) => { setApiBaseUrl(value); setConfigSaved(false); setServerStatus('unknown'); }}
              placeholder="http://192.168.1.20:8091"
              placeholderTextColor="#6F7B90"
              autoCapitalize="none"
              autoCorrect={false}
              keyboardType="url"
              style={styles.input}
              editable={!tracking && !busy}
            />
            <Text style={styles.label}>Mobile ingest key</Text>
            <TextInput
              value={ingestKey}
              onChangeText={(value) => { setIngestKey(value); setConfigSaved(false); }}
              placeholder="Paste MOBILE_INGEST_KEY from your .env"
              placeholderTextColor="#6F7B90"
              autoCapitalize="none"
              autoCorrect={false}
              secureTextEntry
              style={styles.input}
              editable={!tracking && !busy}
            />
            <Pressable style={[styles.secondaryButton, (busy || tracking) && styles.disabledButton]} onPress={saveSettings} disabled={busy || tracking}>
              <Text style={styles.secondaryButtonText}>{busy ? 'PLEASE WAIT…' : 'SAVE SETTINGS & TEST CONNECTION'}</Text>
            </Pressable>
            <Text style={styles.helper}>The scoped ingest key is stored in iOS Keychain / Android Keystore through SecureStore. It is not the full admin API key.</Text>
          </View>

          <View style={styles.tripCard}>
            <View style={styles.sectionHeading}>
              <Text style={styles.sectionTitle}>02 / Active trip</Text>
              <Text style={styles.sectionMeta}>{tracking ? 'LIVE SESSION' : 'NO ACTIVE SESSION'}</Text>
            </View>
            <Text style={styles.timer}>{tracking ? tripElapsed : '00:00'}</Text>
            <Text style={styles.timerCaption}>{tracking ? 'Trip recording time' : 'Start a trip when you are ready'}</Text>
            <View style={styles.metricGrid}>
              <Metric label="CAPTURED" value={String(metrics.captured)} />
              <Metric label="UPLOADED" value={String(metrics.uploaded)} />
              <Metric label="PENDING" value={String(pendingCount)} />
            </View>
            <View style={styles.gpsPanel}>
              <Text style={styles.gpsStatus}>{gpsStatus}</Text>
              <Text style={styles.gpsLine}>Latitude  {formatCoordinate(lastFix?.latitude ?? null)}</Text>
              <Text style={styles.gpsLine}>Longitude {formatCoordinate(lastFix?.longitude ?? null)}</Text>
              <Text style={styles.gpsLine}>Accuracy  {lastFix ? `${lastFix.accuracy.toFixed(1)} m` : '—'}</Text>
              <Text style={styles.gpsLine}>Speed     {lastFix ? `${lastFix.speed.toFixed(1)} km/h` : '—'}</Text>
            </View>
            <Pressable
              style={[styles.consentRow, tracking && styles.consentDisabled]}
              onPress={() => setConsent((value) => !value)}
              disabled={tracking || busy}
            >
              <View style={[styles.checkbox, consent && styles.checkboxChecked]}>{consent ? <Text style={styles.checkboxTick}>✓</Text> : null}</View>
              <Text style={styles.consentText}>I agree to share GPS samples during trips I deliberately start. I understand that accepted samples are saved in the development traffic database.</Text>
            </Pressable>
            {tracking ? (
              <Pressable style={[styles.stopButton, busy && styles.disabledButton]} onPress={stopTrip} disabled={busy}>
                <Text style={styles.stopButtonText}>{busy ? 'STOPPING…' : 'STOP TRIP'}</Text>
              </Pressable>
            ) : (
              <Pressable style={[styles.startButton, (!consent || !configSaved || serverStatus !== 'connected' || busy || pendingCount > 0) && styles.disabledButton]} onPress={startTrip} disabled={!consent || !configSaved || serverStatus !== 'connected' || busy || pendingCount > 0}>
                <Text style={styles.startButtonText}>{busy ? 'PLEASE WAIT…' : 'START GPS TRIP'}</Text>
              </Pressable>
            )}
            {!tracking && pendingCount > 0 ? (
              <Pressable style={styles.retryButton} onPress={retryUpload} disabled={busy}>
                <Text style={styles.retryButtonText}>RETRY UPLOAD ({pendingCount})</Text>
              </Pressable>
            ) : null}
            {tripStopped ? <Text style={styles.helper}>Trip stopped. Do not close the app until any pending samples are uploaded.</Text> : null}
          </View>

          <View style={styles.privacyCard}>
            <Text style={styles.privacyTitle}>Development privacy notice</Text>
            <Text style={styles.privacyText}>This build collects location only while a trip you start is active and the app remains in the foreground. It sends coordinates, speed, heading, accuracy and timestamps to your configured server. The server stores matched road observations under a rotating pseudonymous contributor token. Do not use this test with passengers' or other people's devices without their informed consent.</Text>
            <Text style={styles.privacyWarning}>Foreground-only prototype: keep the app open and the screen awake during a test drive. Background recording is not implemented in this version. Do not operate the phone while driving.</Text>
          </View>

          <View style={styles.footer}>
            <Text style={styles.footerText}>PRISHTINA TRAFFIC PLATFORM · LOCAL DEVELOPMENT</Text>
            <Text style={styles.footerText}>Failed uploads are held in memory only and may be lost if the app is closed.</Text>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </View>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.metric}>
      <Text style={styles.metricValue}>{value}</Text>
      <Text style={styles.metricLabel}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#08111F' },
  flex: { flex: 1 },
  content: { paddingHorizontal: 20, paddingTop: Platform.OS === 'ios' ? 58 : 38, paddingBottom: 44, gap: 16 },
  header: { flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: 4 },
  eyebrow: { color: '#61D5B2', fontSize: 10, fontWeight: '800', letterSpacing: 1.6 },
  title: { color: '#F4F7FB', fontSize: 34, fontWeight: '800', letterSpacing: -1.2, marginTop: 5 },
  subtitle: { color: '#91A0B5', fontSize: 13, marginTop: 3 },
  versionPill: { borderWidth: 1, borderColor: '#26384F', backgroundColor: '#111F31', borderRadius: 20, paddingHorizontal: 11, paddingVertical: 6 },
  versionText: { color: '#A8B9CC', fontSize: 11, fontWeight: '700' },
  statusCard: { backgroundColor: '#111E2F', borderColor: '#24354B', borderWidth: 1, borderRadius: 16, padding: 15, gap: 10 },
  statusRow: { flexDirection: 'row', alignItems: 'center', gap: 7 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  statusLabel: { color: '#C6D2E1', fontSize: 10, fontWeight: '800', letterSpacing: 0.8 },
  statusSpacer: { flex: 1 },
  statusMessage: { color: '#91A0B5', fontSize: 12, lineHeight: 18 },
  card: { backgroundColor: '#111E2F', borderColor: '#22354B', borderWidth: 1, borderRadius: 18, padding: 16, gap: 10 },
  sectionHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 },
  sectionTitle: { color: '#F2F6FA', fontSize: 14, fontWeight: '800' },
  sectionMeta: { color: '#73849B', fontSize: 9, fontWeight: '800', letterSpacing: 0.8 },
  label: { color: '#9EADC0', fontSize: 11, fontWeight: '700', marginTop: 4 },
  input: { backgroundColor: '#0A1422', borderColor: '#2B3E55', borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 12, color: '#F2F6FA', fontSize: 13 },
  secondaryButton: { backgroundColor: '#243A52', borderRadius: 10, paddingVertical: 13, alignItems: 'center', marginTop: 4 },
  secondaryButtonText: { color: '#DDEAF5', fontSize: 10, fontWeight: '800', letterSpacing: 0.7 },
  helper: { color: '#77899F', fontSize: 10, lineHeight: 15 },
  tripCard: { backgroundColor: '#111E2F', borderColor: '#22354B', borderWidth: 1, borderRadius: 18, padding: 16, gap: 12 },
  timer: { color: '#F5F8FC', fontSize: 42, fontWeight: '800', letterSpacing: -1.5, textAlign: 'center', marginTop: 2, fontVariant: ['tabular-nums'] },
  timerCaption: { color: '#8596AB', fontSize: 11, textAlign: 'center', marginTop: -8 },
  metricGrid: { flexDirection: 'row', backgroundColor: '#0A1422', borderRadius: 12, borderWidth: 1, borderColor: '#203149', paddingVertical: 13 },
  metric: { flex: 1, alignItems: 'center', gap: 4 },
  metricValue: { color: '#F5F8FC', fontSize: 20, fontWeight: '800', fontVariant: ['tabular-nums'] },
  metricLabel: { color: '#788BA2', fontSize: 8, fontWeight: '800', letterSpacing: 0.9 },
  gpsPanel: { backgroundColor: '#0A1422', borderRadius: 12, padding: 13, gap: 5 },
  gpsStatus: { color: '#61D5B2', fontSize: 11, fontWeight: '800', marginBottom: 3 },
  gpsLine: { color: '#A5B3C5', fontSize: 10, fontVariant: ['tabular-nums'] },
  consentRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 10, paddingVertical: 4 },
  consentDisabled: { opacity: 0.55 },
  checkbox: { width: 20, height: 20, borderWidth: 1, borderColor: '#647A91', borderRadius: 5, alignItems: 'center', justifyContent: 'center', marginTop: 1 },
  checkboxChecked: { backgroundColor: '#3BBE9B', borderColor: '#3BBE9B' },
  checkboxTick: { color: '#06151A', fontSize: 13, fontWeight: '900' },
  consentText: { color: '#A7B5C7', fontSize: 10, lineHeight: 16, flex: 1 },
  startButton: { backgroundColor: '#35C99A', borderRadius: 11, paddingVertical: 16, alignItems: 'center', marginTop: 2 },
  startButtonText: { color: '#06231D', fontSize: 12, fontWeight: '900', letterSpacing: 1.1 },
  stopButton: { backgroundColor: '#E36B73', borderRadius: 11, paddingVertical: 16, alignItems: 'center', marginTop: 2 },
  stopButtonText: { color: '#2B0910', fontSize: 12, fontWeight: '900', letterSpacing: 1.1 },
  retryButton: { borderWidth: 1, borderColor: '#D5A44B', borderRadius: 10, paddingVertical: 12, alignItems: 'center' },
  retryButtonText: { color: '#E9BE70', fontSize: 10, fontWeight: '800', letterSpacing: 0.7 },
  disabledButton: { opacity: 0.35 },
  privacyCard: { backgroundColor: '#171E2C', borderRadius: 15, borderWidth: 1, borderColor: '#35394A', padding: 15, gap: 7 },
  privacyTitle: { color: '#E8C783', fontSize: 12, fontWeight: '800' },
  privacyText: { color: '#A9B4C2', fontSize: 10, lineHeight: 16 },
  privacyWarning: { color: '#E6B96A', fontSize: 10, lineHeight: 16, fontWeight: '700' },
  footer: { alignItems: 'center', gap: 5, paddingTop: 4 },
  footerText: { color: '#5D7088', fontSize: 8, textAlign: 'center', letterSpacing: 0.5 },
});
