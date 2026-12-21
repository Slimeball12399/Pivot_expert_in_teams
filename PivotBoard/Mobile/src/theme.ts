// Pivot design tokens (from the Pivot design system, tokens.json).
// UI code uses the theme-aware aliases (surface, ink, ...) rather than brand colors.
import { useColorScheme } from 'react-native';

const brand = {
  navy: '#123048',
  rose: '#E3B7CB',
  paper: '#F0F0F0',
  optimalGreen: '#5CBF8D',
  publishedYellow: '#C09B27',
  recordingRed: '#F03F41',
};

export type Theme = {
  dark: boolean;
  surface: string;
  surfaceRaised: string;
  ink: string;
  inkMuted: string;
  line: string;
  rose: string;
  navy: string;
  paper: string;
  // primary button: navy fill on light, paper fill on dark
  primaryFill: string;
  primaryText: string;
  success: string;
  successText: string;
  successSoft: string;
  warning: string;
  warningText: string;
  error: string;
  errorText: string;
  errorSoft: string;
  info: string;
};

export const light: Theme = {
  dark: false,
  surface: brand.paper,
  surfaceRaised: '#FFFFFF',
  ink: brand.navy,
  inkMuted: '#4A5E70',
  line: '#D3D8DE',
  rose: brand.rose,
  navy: brand.navy,
  paper: brand.paper,
  primaryFill: brand.navy,
  primaryText: brand.paper,
  success: brand.optimalGreen,
  successText: '#2A7550',
  successSoft: '#DDF2E7',
  warning: brand.publishedYellow,
  warningText: '#7F6100',
  error: brand.recordingRed,
  errorText: '#C2262A',
  errorSoft: '#FBE1E2',
  info: '#183B89',
};

export const dark: Theme = {
  dark: true,
  surface: brand.navy,
  surfaceRaised: '#1B3B57',
  ink: brand.paper,
  inkMuted: '#A9B6C3',
  line: '#2A4660',
  rose: brand.rose,
  navy: brand.navy,
  paper: brand.paper,
  primaryFill: brand.paper,
  primaryText: brand.navy,
  success: brand.optimalGreen,
  successText: '#6FCC9C',
  successSoft: '#1E4A45',
  warning: brand.publishedYellow,
  warningText: '#D6B23E',
  error: brand.recordingRed,
  errorText: '#FF8A8B',
  errorSoft: '#4A2A3E',
  info: '#8FAAE8',
};

export function useTheme(): Theme {
  return useColorScheme() === 'dark' ? dark : light;
}

export const space = { 1: 4, 2: 8, 3: 12, 4: 16, 6: 24, 8: 32 } as const;
export const radius = { sm: 4, md: 8, lg: 16 } as const;

// Futura (display) and Garet (text) are licensed and not bundled yet. Drop the
// font files in assets/fonts, load them with expo-font, and set the names here.
export const fonts = {
  display: undefined as string | undefined,
  text: undefined as string | undefined,
};

export const typography = {
  title: { fontFamily: fonts.display, fontSize: 40, lineHeight: 46, fontWeight: '700' as const },
  heading: { fontFamily: fonts.display, fontSize: 28, lineHeight: 34, fontWeight: '600' as const },
  statement: { fontFamily: fonts.display, fontSize: 23.2, lineHeight: 32, fontWeight: '500' as const },
  body: { fontFamily: fonts.text, fontSize: 16, lineHeight: 24, fontWeight: '400' as const },
  small: { fontFamily: fonts.text, fontSize: 14, lineHeight: 20, fontWeight: '400' as const },
  caption: { fontFamily: fonts.text, fontSize: 12, lineHeight: 16, fontWeight: '500' as const },
};
