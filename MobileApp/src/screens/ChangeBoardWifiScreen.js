import { Feather } from '@expo/vector-icons';
import { router } from 'expo-router';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { ChecklistRow } from '../components/ChecklistRow';
import { LoadErrorState } from '../components/LoadErrorState';
import { ScreenContainer } from '../components/ScreenContainer';
import { ScreenHeader } from '../components/ScreenHeader';
import { WifiListSkeleton } from '../components/WifiListSkeleton';
import { WifiNetworkPicker } from '../components/WifiNetworkPicker';
import { useChangeBoardWifi } from '../hooks/useChangeBoardWifi';
import { useTheme } from '../providers/ThemeProvider';
import { Button } from '../ui/Button';
import { TextInput } from '../ui/TextInput';

export function ChangeBoardWifiScreen({ boardId }) {
  const { theme } = useTheme();
  const {
    board,
    loadingBoard,
    loadError,
    step,
    scanning,
    scanError,
    foundDevice,
    connecting,
    handleScan,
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
    handleSave,
    checking,
    health,
    handleDone,
  } = useChangeBoardWifi(boardId);

  if (loadError) {
    return (
      <ScreenContainer scroll>
        <ScreenHeader kicker={boardId} title="Change Wi-Fi" onBack={() => router.back()} />
        <LoadErrorState message={loadError} />
      </ScreenContainer>
    );
  }

  if (loadingBoard || !board) {
    return (
      <ScreenContainer scroll>
        <ScreenHeader kicker={boardId} title="Change Wi-Fi" onBack={() => router.back()} />
        <WifiListSkeleton />
      </ScreenContainer>
    );
  }

  return (
    <ScreenContainer scroll>
      {step === 1 && (
        <>
          <ScreenHeader kicker="Step 1 of 3 · Bluetooth" title={`Reconnect to ${board.name}`} onBack={() => router.back()} />

          <View style={[styles.scanCard, { backgroundColor: theme.colors.surface }]}>
            <View style={[styles.bluetoothIcon, { backgroundColor: theme.colors.primary + '33' }]}>
              <Feather name="bluetooth" size={28} color={theme.colors.primary} />
            </View>
            <Text style={[theme.styles.text.heading, styles.scanTitle, { color: theme.colors.text }]}>
              Put the board back in setup mode
            </Text>
            <Text style={[styles.scanHelper, { color: theme.colors.textSecondary }]}>
              A paired board only opens Bluetooth again after a reset: power it off and on three
              times in a row, within about 10 seconds. Then tap Scan.
            </Text>
          </View>

          {!foundDevice && (
            <Button title="Scan for it" onPress={handleScan} loading={scanning} style={styles.primaryAction} />
          )}

          {scanError && (
            <Text style={[styles.scanHelper, { color: theme.colors.danger, marginTop: 16 }]}>{scanError}</Text>
          )}

          {foundDevice && (
            <View style={[styles.boardRow, styles.boardRowHighlight, { backgroundColor: theme.colors.surface, borderColor: theme.colors.primary }]}>
              <View style={styles.boardRowText}>
                <Text style={[styles.boardRowTitle, { color: theme.colors.text }]}>{foundDevice.name}</Text>
                <Text style={[styles.boardRowMeta, { color: theme.colors.textSecondary }]}>Found nearby</Text>
              </View>
              <Button title="Connect" onPress={handleConnect} loading={connecting} style={styles.connectButton} />
            </View>
          )}
        </>
      )}

      {step === 2 && (
        <>
          <ScreenHeader kicker="Step 2 of 3 · Wi-Fi" title="Connect the board to Wi-Fi" onBack={() => router.back()} />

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

          <Button title="Send to board" onPress={handleSave} disabled={!canSend} loading={sending} style={styles.primaryAction} />
        </>
      )}

      {step === 3 && (
        <>
          <ScreenHeader kicker="Step 3 of 3 · Check" title={checking ? 'Checking the board…' : 'Wi-Fi updated'} />

          <View style={styles.checkIconWrap}>
            {checking ? (
              <ActivityIndicator color={theme.colors.primary} size="large" />
            ) : (
              <View style={[styles.checkCircle, { backgroundColor: theme.colors.success + '33' }]}>
                <Feather name="check" size={32} color={theme.colors.success} />
              </View>
            )}
          </View>

          {!checking && health && (
            <View style={[styles.checklist, { backgroundColor: theme.colors.surface }]}>
              <ChecklistRow label="Wi-Fi" value={health.wifi ?? '—'} />
              <ChecklistRow label="Pivot server" value={health.serverReachable ? 'Reachable' : 'Not seen yet'} />
            </View>
          )}

          {!checking && <Button title="Done" onPress={handleDone} style={styles.primaryAction} />}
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
  primaryAction: {
    marginTop: 4,
  },
  boardRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    borderRadius: 14,
    padding: 16,
    marginTop: 16,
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
  manualLink: {
    marginBottom: 20,
  },
  manualLinkText: {
    fontSize: 14,
    fontWeight: '700',
    textDecorationLine: 'underline',
  },
  checkIconWrap: {
    alignItems: 'center',
    marginVertical: 24,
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
