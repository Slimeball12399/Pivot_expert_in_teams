import { Feather } from '@expo/vector-icons';
import { router } from 'expo-router';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { ChecklistRow } from '../components/ChecklistRow';
import { ScreenContainer } from '../components/ScreenContainer';
import { WifiListSkeleton } from '../components/WifiListSkeleton';
import { WifiNetworkPicker } from '../components/WifiNetworkPicker';
import { useAddBoard } from '../hooks/useAddBoard';
import { useTheme } from '../providers/ThemeProvider';
import { Button } from '../ui/Button';
import { ScreenHeader } from '../ui/ScreenHeader';
import { TextInput } from '../ui/TextInput';

export function AddBoardScreen() {
  const { theme } = useTheme();
  const {
    step,
    scanning,
    scanError,
    foundDevices,
    connecting,
    handleConnect,
    networks,
    loadingNetworks,
    manualEntry,
    setManualEntry,
    manualSsid,
    setManualSsid,
    selectedSsid,
    setSelectedSsid,
    password,
    setPassword,
    sending,
    canSend,
    checking,
    health,
    location,
    setLocation,
    registering,
    handleRegisterAndConfigure,
    handleSendToBoard,
    handleSkip,
  } = useAddBoard();

  return (
    <ScreenContainer scroll>
      {step === 1 && (
        <>
          <ScreenHeader kicker="Step 1 of 4 · Bluetooth" title="Find the board" onBack={() => router.back()} />

          <View style={[styles.scanCard, { backgroundColor: theme.colors.surface }]}>
            <View style={[styles.bluetoothIcon, { backgroundColor: theme.colors.primary + '33' }]}>
              <Feather name="bluetooth" size={28} color={theme.colors.primary} />
            </View>
            <Text style={[theme.styles.text.heading, styles.scanTitle, { color: theme.colors.text }]}>
              {scanning ? 'Looking for boards nearby' : 'Scan complete'}
            </Text>
            <Text style={[styles.scanHelper, { color: theme.colors.textSecondary }]}>
              Switch the board on and hold its button for 3 seconds until the light blinks blue.
            </Text>
            {scanning && <ActivityIndicator color={theme.colors.primary} style={styles.scanSpinner} />}
          </View>

          {scanError && (
            <Text style={[styles.scanHelper, { color: theme.colors.danger, marginBottom: 16 }]}>{scanError}</Text>
          )}

          {!scanning && !scanError && foundDevices.length === 0 && (
            <Text style={[styles.scanHelper, { color: theme.colors.textSecondary, marginBottom: 16 }]}>
              No boards found nearby. Make sure it&apos;s on and in setup mode, then try again.
            </Text>
          )}

          {!scanning && foundDevices.length > 0 && (
            <>
              <Text style={[styles.foundLabel, { color: theme.colors.textSecondary }]}>
                FOUND {foundDevices.length} BOARD{foundDevices.length === 1 ? '' : 'S'}
              </Text>
              {foundDevices.map((device) => (
                <View
                  key={device.name}
                  style={[
                    styles.boardRow,
                    styles.boardRowHighlight,
                    { backgroundColor: theme.colors.surface, borderColor: theme.colors.primary },
                  ]}
                >
                  <View style={styles.boardRowText}>
                    <Text style={[styles.boardRowTitle, { color: theme.colors.text }]}>{device.name}</Text>
                    <Text style={[styles.boardRowMeta, { color: theme.colors.textSecondary }]}>New board</Text>
                  </View>
                  <Button
                    title="Connect"
                    onPress={() => handleConnect(device)}
                    loading={connecting}
                    style={styles.connectButton}
                  />
                </View>
              ))}
            </>
          )}

          <Text style={[styles.footerHelper, { color: theme.colors.textSecondary }]}>
            Keep your phone within a few metres of the board. Bluetooth must be on.
          </Text>
        </>
      )}

      {step === 2 && (
        <>
          <ScreenHeader kicker="Step 2 of 4 · Connect" title="Set up this board" onBack={() => router.back()} />
          <View style={[styles.connectedPill, { backgroundColor: theme.colors.success + '26' }]}>
            <View style={[styles.connectedDot, { backgroundColor: theme.colors.success }]} />
            <Text style={[styles.connectedText, { color: theme.colors.success }]}>Connected over Bluetooth</Text>
          </View>

          <TextInput
            label="Where is this board?"
            value={location}
            onChangeText={setLocation}
            placeholder="e.g. Studio C"
          />
          <Text style={[styles.scanHelper, { color: theme.colors.textSecondary, textAlign: 'left', marginTop: -8 }]}>
            Shown to trainers when they pick a board for a session.
          </Text>

          <Button
            title="Continue"
            onPress={handleRegisterAndConfigure}
            loading={registering}
            style={styles.primaryAction}
          />
        </>
      )}

      {step === 3 && (
        <>
          <ScreenHeader kicker="Step 3 of 4 · Wi-Fi" title="Connect the board to Wi-Fi" onBack={() => router.back()} />

          {loadingNetworks ? (
            <WifiListSkeleton />
          ) : manualEntry ? (
            <TextInput
              label="Network name"
              value={manualSsid}
              onChangeText={setManualSsid}
              placeholder="e.g. Studio-WiFi"
            />
          ) : (
            <>
              <Text style={[styles.scanHelper, { color: theme.colors.textSecondary, marginBottom: 12 }]}>
                Networks the board can see. Pick the one in the room where it will be used.
              </Text>
              <WifiNetworkPicker
                networks={networks}
                selectedSsid={selectedSsid}
                onSelect={setSelectedSsid}
                password={password}
                onChangePassword={setPassword}
              />
            </>
          )}

          <Pressable onPress={() => setManualEntry((prev) => !prev)} style={styles.manualLink}>
            <Text style={[styles.manualLinkText, { color: theme.colors.text }]}>
              {manualEntry ? 'Pick from the list instead' : 'Network not listed? Enter it by hand'}
            </Text>
          </Pressable>

          <Button
            title="Send to board"
            onPress={handleSendToBoard}
            disabled={!canSend}
            loading={sending}
            style={styles.primaryAction}
          />
        </>
      )}

      {step === 4 && (
        <>
          <ScreenHeader
            kicker="Step 4 of 4 · Check"
            title={checking
              ? 'Checking the board…'
              : (health?.serverReachable ? 'The board is set up' : 'The board has not reached the server')}
          />

          <View style={styles.checkIconWrap}>
            {checking ? (
              <ActivityIndicator color={theme.colors.primary} size="large" />
            ) : (
              <View style={[styles.checkCircle, {
                backgroundColor: (health?.serverReachable ? theme.colors.success : theme.colors.danger) + '33',
              }]}>
                <Feather
                  name={health?.serverReachable ? 'check' : 'alert-triangle'}
                  size={32}
                  color={health?.serverReachable ? theme.colors.success : theme.colors.danger}
                />
              </View>
            )}
          </View>

          {!checking && health && (
            <View style={[styles.checklist, { backgroundColor: theme.colors.surface }]}>
              <ChecklistRow label="Bluetooth" value="Paired" />
              <ChecklistRow label="Wi-Fi" value={health.wifi ?? '—'} />
              <ChecklistRow label="Pivot server" value={health.serverReachable ? 'Reachable' : 'Not seen yet'} />
              <ChecklistRow label="Sensors" value={health.sensors} />
            </View>
          )}

          {!checking && health && !health.serverReachable && (
            <Text style={[theme.styles.text.body, styles.checkHint]}>
              The settings were sent over Bluetooth, but the board has not connected to the
              server yet. Check the Wi-Fi password, or give it a moment and open the board
              again from the list.
            </Text>
          )}

          {!checking && (
            <Button title="Done" onPress={handleSkip} style={styles.primaryAction} />
          )}
        </>
      )}
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  scanCard: {
    borderRadius: 20,
    padding: 24,
    alignItems: 'center',
    marginBottom: 20,
  },
  bluetoothIcon: {
    width: 64,
    height: 64,
    borderRadius: 32,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 16,
  },
  scanTitle: {
    marginBottom: 8,
  },
  scanHelper: {
    fontSize: 13,
    textAlign: 'center',
    lineHeight: 18,
  },
  scanSpinner: {
    marginTop: 16,
  },

  foundLabel: {
    fontSize: 12,
    fontWeight: '700',
    letterSpacing: 0.5,
    marginBottom: 8,
  },
  boardRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    borderRadius: 14,
    padding: 16,
    marginBottom: 10,
    borderWidth: 0,
  },
  boardRowHighlight: {
    borderWidth: 2,
  },
  boardRowText: {
    flex: 1,
    marginRight: 12,
  },
  boardRowTitle: {
    fontSize: 16,
    fontWeight: '700',
  },
  boardRowMeta: {
    fontSize: 12,
    marginTop: 2,
  },
  connectButton: {
    minHeight: 40,
    paddingHorizontal: 16,
    flexShrink: 0,
  },
  footerHelper: {
    fontSize: 12,
    textAlign: 'center',
    marginTop: 24,
  },

  connectedPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    alignSelf: 'flex-start',
    borderRadius: 20,
    paddingVertical: 6,
    paddingHorizontal: 12,
    marginBottom: 16,
  },
  connectedDot: {
    width: 7,
    height: 7,
    borderRadius: 3.5,
  },
  connectedText: {
    fontSize: 13,
    fontWeight: '700',
  },

  manualLink: {
    marginBottom: 20,
  },
  manualLinkText: {
    fontSize: 14,
    fontWeight: '700',
    textDecorationLine: 'underline',
  },
  primaryAction: {
    marginTop: 4,
  },

  checkIconWrap: {
    alignItems: 'center',
    marginVertical: 24,
  },
  checkHint: {
    textAlign: 'center',
    marginTop: 12,
    opacity: 0.8,
  },
  checkCircle: {
    width: 80,
    height: 80,
    borderRadius: 40,
    alignItems: 'center',
    justifyContent: 'center',
  },
  checklist: {
    borderRadius: 14,
    padding: 4,
    marginBottom: 20,
  },
});
