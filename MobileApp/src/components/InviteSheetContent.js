import { Pressable, StyleSheet, Text, View } from 'react-native';

import { useTheme } from '../providers/ThemeProvider';
import { Button } from '../ui/Button';
import { initialsFromName } from '../utils/format';
import { InviteDetailRow } from './InviteDetailRow';

export function InviteSheetContent({ invite, onAccept, onDecline }) {
  const { theme } = useTheme();
  const initials = initialsFromName(`${invite.trainerName ?? ''} ${invite.trainerLastName ?? ''}`);
  return (
    <View>
      <View style={styles.inviteHeaderRow}>
        <View style={[styles.avatar, { backgroundColor: theme.colors.primary }]}>
          <Text style={[styles.avatarText, { color: theme.colors.primaryText }]}>{initials}</Text>
        </View>
        <View>
          <Text style={[theme.styles.text.heading, { color: theme.colors.text }]}>
            {invite.trainerName} started a session
          </Text>
          <Text style={[styles.body, { color: theme.colors.textSecondary, marginTop: 2 }]}>Just now</Text>
        </View>
      </View>

      <View style={[styles.inviteDetails, { backgroundColor: theme.colors.background }]}>
        <InviteDetailRow
          label="Board"
          value={[invite.boardName, invite.boardLocation].filter(Boolean).join(' · ') || 'Not set'}
        />
        <InviteDetailRow label="On your phone" value="Live balance" />
        <InviteDetailRow label="Recorded" value="Voice and board movement" />
      </View>

      <Text style={[styles.body, { color: theme.colors.textSecondary, marginVertical: 20 }]}>
        Step onto the board when you are ready. Your trainer starts and ends each talk.
      </Text>

      <Button title="Accept and join" onPress={onAccept} style={styles.action} />
      <Pressable onPress={onDecline} style={styles.notNow}>
        <Text style={[styles.notNowText, { color: theme.colors.text }]}>Not now</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  inviteHeaderRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    marginBottom: 20,
  },
  avatar: {
    width: 48,
    height: 48,
    borderRadius: 24,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: {
    fontSize: 16,
    fontWeight: '700',
  },
  inviteDetails: {
    borderRadius: 14,
    padding: 14,
  },
  body: {
    fontSize: 14,
    lineHeight: 20,
    marginTop: 12,
  },
  action: {
    marginTop: 10,
  },
  notNow: {
    alignItems: 'center',
    marginTop: 14,
  },
  notNowText: {
    fontSize: 15,
    fontWeight: '700',
  },
});
