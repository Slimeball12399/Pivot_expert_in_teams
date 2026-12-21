// Pivot components for React Native: same variant names as the design system's
// pv-* classes (Button, Card, TextField, Badge, ListItem), built on the tokens.
import React, { useState } from 'react';
import {
  ActivityIndicator,
  Platform,
  Pressable,
  ScrollView,
  StatusBar,
  StyleSheet,
  Text as RNText,
  TextInput,
  TextInputProps,
  TextStyle,
  View,
  ViewStyle,
} from 'react-native';

import { Icon, IconName } from './Icon';
import { Logo } from './Logo';
import { radius, space, Theme, typography, useTheme } from '../theme';

// ---------------------------------------------------------------- Text
type TextVariant = keyof typeof typography;

export function Text({
  variant = 'body',
  muted,
  color,
  style,
  children,
  center,
}: {
  variant?: TextVariant;
  muted?: boolean;
  color?: string;
  style?: TextStyle;
  children: React.ReactNode;
  center?: boolean;
}) {
  const t = useTheme();
  return (
    <RNText
      style={[typography[variant], { color: color ?? (muted ? t.inkMuted : t.ink) }, center && { textAlign: 'center' }, style]}
    >
      {children}
    </RNText>
  );
}

// ---------------------------------------------------------------- Button
type ButtonVariant = 'primary' | 'secondary' | 'quiet' | 'danger';

function buttonColors(t: Theme, v: ButtonVariant) {
  switch (v) {
    case 'primary':
      return { bg: t.primaryFill, fg: t.primaryText, border: t.primaryFill };
    case 'secondary':
      return { bg: t.rose, fg: t.navy, border: t.rose };
    case 'danger':
      return { bg: 'transparent', fg: t.ink, border: t.error };
    default:
      return { bg: 'transparent', fg: t.ink, border: t.inkMuted };
  }
}

export function Button({
  label,
  onPress,
  variant = 'primary',
  icon,
  disabled,
  loading,
  large,
}: {
  label: string;
  onPress: () => void;
  variant?: ButtonVariant;
  icon?: IconName;
  disabled?: boolean;
  loading?: boolean;
  large?: boolean;
}) {
  const t = useTheme();
  const c = buttonColors(t, variant);
  const inactive = disabled || loading;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: inactive, busy: loading }}
      onPress={onPress}
      disabled={inactive}
      style={({ pressed }) => [
        styles.btn,
        { height: large ? 56 : 48, backgroundColor: c.bg, borderColor: c.border, opacity: inactive ? 0.5 : pressed ? 0.85 : 1 },
      ]}
    >
      {loading ? (
        <ActivityIndicator color={c.fg} />
      ) : (
        <>
          {icon && <Icon name={icon} size={20} color={variant === 'danger' ? t.error : c.fg} />}
          <RNText style={[typography.body, styles.btnLabel, { color: c.fg }]}>{label}</RNText>
        </>
      )}
    </Pressable>
  );
}

// ---------------------------------------------------------------- Card
export function Card({
  eyebrow,
  title,
  explain,
  children,
  style,
}: {
  eyebrow?: string;
  title?: string;
  explain?: boolean;
  children?: React.ReactNode;
  style?: ViewStyle;
}) {
  const t = useTheme();
  return (
    <View style={[styles.card, { backgroundColor: explain ? t.rose : t.surfaceRaised }, style]}>
      {eyebrow && (
        <Text variant="caption" color={explain ? t.navy : t.inkMuted} style={styles.eyebrow}>
          {eyebrow.toUpperCase()}
        </Text>
      )}
      {title && (
        <Text variant="statement" color={explain ? t.navy : undefined} style={{ marginBottom: space[2] }}>
          {title}
        </Text>
      )}
      {children}
    </View>
  );
}

// ---------------------------------------------------------------- TextField
export function TextField({
  label,
  hint,
  error,
  secure,
  style,
  ...input
}: TextInputProps & { label: string; hint?: string; error?: string | null; secure?: boolean }) {
  const t = useTheme();
  const [focused, setFocused] = useState(false);
  const [reveal, setReveal] = useState(false);
  return (
    <View style={{ marginBottom: space[4] }}>
      <Text variant="small" style={styles.fieldLabel}>
        {label}
      </Text>
      <View
        style={[
          styles.fieldControl,
          {
            backgroundColor: t.surfaceRaised,
            borderColor: error ? t.error : focused ? t.ink : t.inkMuted,
            borderWidth: focused ? 2 : 1,
          },
        ]}
      >
        <TextInput
          {...input}
          secureTextEntry={secure && !reveal}
          onFocus={(e) => {
            setFocused(true);
            input.onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocused(false);
            input.onBlur?.(e);
          }}
          placeholderTextColor={t.inkMuted}
          style={[typography.body, styles.input, { color: t.ink }, style]}
        />
        {secure && (
          <Pressable onPress={() => setReveal((r) => !r)} hitSlop={8} accessibilityRole="button">
            <Text variant="small" muted>
              {reveal ? 'Hide' : 'Show'}
            </Text>
          </Pressable>
        )}
      </View>
      {error ? (
        <View style={styles.fieldMsg}>
          <Icon name="x-mark" size={16} color={t.errorText} />
          <Text variant="small" color={t.errorText}>
            {error}
          </Text>
        </View>
      ) : hint ? (
        <Text variant="small" muted style={{ marginTop: space[1] }}>
          {hint}
        </Text>
      ) : null}
    </View>
  );
}

// ---------------------------------------------------------------- Badge
export type BadgeTone = 'success' | 'warning' | 'error' | 'info' | 'neutral';

export function Badge({ tone, label }: { tone: BadgeTone; label: string }) {
  const t = useTheme();
  const dot = { success: t.success, warning: t.warning, error: t.error, info: t.info, neutral: t.inkMuted }[tone];
  return (
    <View style={[styles.badge, { borderColor: t.line }]}>
      <View style={[styles.badgeDot, { backgroundColor: dot }]} />
      <Text variant="caption">{label}</Text>
    </View>
  );
}

// ---------------------------------------------------------------- ListItem
export function ListItem({
  icon,
  title,
  meta,
  right,
  onPress,
  selected,
}: {
  icon: IconName;
  title: string;
  meta?: string;
  right?: React.ReactNode;
  onPress?: () => void;
  selected?: boolean;
}) {
  const t = useTheme();
  return (
    <Pressable
      onPress={onPress}
      disabled={!onPress}
      accessibilityRole={onPress ? 'button' : undefined}
      style={({ pressed }) => [
        styles.li,
        { backgroundColor: selected ? t.rose : pressed ? t.line : 'transparent' },
      ]}
    >
      <View style={[styles.liTile, { backgroundColor: selected ? t.surfaceRaised : t.rose }]}>
        <Icon name={icon} color={t.navy} />
      </View>
      <View style={{ flex: 1 }}>
        <Text variant="body" color={selected ? t.navy : undefined} style={{ fontWeight: '600' }}>
          {title}
        </Text>
        {meta && (
          <Text variant="small" color={selected ? t.navy : t.inkMuted}>
            {meta}
          </Text>
        )}
      </View>
      {right}
      {onPress && <Icon name="chevron-right" size={20} color={selected ? t.navy : t.inkMuted} />}
    </Pressable>
  );
}

// ---------------------------------------------------------------- Notice (inline toast)
export function Notice({ tone, title, message }: { tone: 'success' | 'warning' | 'error' | 'info'; title: string; message?: string }) {
  const t = useTheme();
  const map = {
    success: { icon: 'check' as IconName, color: t.successText, bg: t.successSoft },
    warning: { icon: 'exclamation-triangle' as IconName, color: t.warningText, bg: t.surfaceRaised },
    error: { icon: 'exclamation-triangle' as IconName, color: t.errorText, bg: t.errorSoft },
    info: { icon: 'signal' as IconName, color: t.info, bg: t.surfaceRaised },
  }[tone];
  return (
    <View
      accessibilityRole={tone === 'error' ? 'alert' : undefined}
      style={[styles.notice, { backgroundColor: map.bg, borderColor: t.line }]}
    >
      <Icon name={map.icon} size={20} color={map.color} />
      <View style={{ flex: 1 }}>
        <Text variant="body" style={{ fontWeight: '600' }}>
          {title}
        </Text>
        {message && (
          <Text variant="small" muted>
            {message}
          </Text>
        )}
      </View>
    </View>
  );
}

// ---------------------------------------------------------------- Screen
export const STEPS = ['Board', 'Connect', 'Server', 'Wi-Fi'] as const;

export function Screen({
  step,
  title,
  intro,
  onBack,
  children,
  footer,
}: {
  step?: number; // 0-based index into STEPS
  title: string;
  intro?: string;
  onBack?: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const t = useTheme();
  const top = Platform.OS === 'android' ? (StatusBar.currentHeight ?? 24) : 48;
  return (
    <View style={{ flex: 1, backgroundColor: t.surface }}>
      <StatusBar barStyle={t.dark ? 'light-content' : 'dark-content'} translucent backgroundColor="transparent" />
      <View style={[styles.topBar, { paddingTop: top + space[2], borderBottomColor: t.line }]}>
        {onBack ? (
          <Pressable onPress={onBack} hitSlop={12} accessibilityRole="button" accessibilityLabel="Back">
            <Icon name="arrow-left" color={t.ink} />
          </Pressable>
        ) : (
          <View style={{ width: 24 }} />
        )}
        <Logo ink={t.ink} width={96} />
        <View style={{ width: 24 }} />
      </View>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        {step !== undefined && <Steps current={step} />}
        <Text variant="heading" style={{ marginBottom: space[2] }}>
          {title}
        </Text>
        {intro && (
          <Text variant="body" muted style={{ marginBottom: space[6] }}>
            {intro}
          </Text>
        )}
        {children}
      </ScrollView>
      {footer && <View style={[styles.footer, { borderTopColor: t.line, backgroundColor: t.surface }]}>{footer}</View>}
    </View>
  );
}

function Steps({ current }: { current: number }) {
  const t = useTheme();
  return (
    <View style={styles.steps} accessibilityLabel={`Step ${current + 1} of ${STEPS.length}: ${STEPS[current]}`}>
      {STEPS.map((s, i) => {
        const active = i === current;
        const done = i < current;
        return (
          <View
            key={s}
            style={[
              styles.stepPill,
              { backgroundColor: active ? t.rose : 'transparent', borderColor: active ? t.rose : t.line },
            ]}
          >
            {done && <Icon name="check" size={14} color={t.successText} />}
            <Text variant="caption" color={active ? t.navy : done ? t.ink : t.inkMuted}>
              {s}
            </Text>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  btn: {
    borderRadius: radius.md,
    borderWidth: 2,
    paddingHorizontal: space[4],
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space[2],
    alignSelf: 'stretch',
  },
  btnLabel: { fontWeight: '600' },
  card: { borderRadius: radius.lg, padding: space[6], marginBottom: space[4] },
  eyebrow: { letterSpacing: 0.6, marginBottom: space[1] },
  fieldLabel: { fontWeight: '600', marginBottom: space[1] },
  fieldControl: {
    minHeight: 48,
    borderRadius: radius.md,
    paddingHorizontal: space[3],
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[2],
  },
  input: { flex: 1, paddingVertical: space[2] },
  fieldMsg: { flexDirection: 'row', alignItems: 'center', gap: space[1], marginTop: space[1] },
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[1] + 2,
    borderWidth: 1,
    borderRadius: 999,
    paddingHorizontal: space[2],
    paddingVertical: 2,
    alignSelf: 'flex-start',
  },
  badgeDot: { width: 8, height: 8, borderRadius: 4 },
  li: {
    minHeight: 72,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[3],
    paddingHorizontal: space[2],
    borderRadius: radius.md,
  },
  liTile: { width: 44, height: 44, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  notice: {
    flexDirection: 'row',
    gap: space[3],
    padding: space[4],
    borderRadius: radius.md,
    borderWidth: 1,
    marginBottom: space[4],
    alignItems: 'flex-start',
  },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: space[4],
    paddingBottom: space[2],
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  content: { padding: space[4], paddingBottom: space[8] },
  footer: { padding: space[4], paddingBottom: space[6], gap: space[3], borderTopWidth: StyleSheet.hairlineWidth },
  steps: { flexDirection: 'row', flexWrap: 'wrap', gap: space[2], marginBottom: space[6] },
  stepPill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space[1],
    borderWidth: 1,
    borderRadius: 999,
    paddingHorizontal: space[3],
    paddingVertical: space[1],
  },
});
