module.exports = {
  expo: {
    platforms: [
      'ios',
      'android',
    ],
    name: 'MobileApp',
    slug: 'MobileApp',
    version: '1.0.0',
    orientation: 'portrait',
    icon: './assets/images/icon.png',
    userInterfaceStyle: 'automatic',
    ios: {
      supportsTablet: true,
    },
    android: {
      adaptiveIcon: {
        backgroundColor: '#E6F4FE',
        foregroundImage: './assets/images/android-icon-foreground.png',
        backgroundImage: './assets/images/android-icon-background.png',
        monochromeImage: './assets/images/android-icon-monochrome.png',
      },
      softwareKeyboardLayoutMode: 'pan',
      package: 'com.powerzamp.pivot',
    },
    plugins: [
      'expo-router',
      'expo-status-bar',
      'expo-secure-store',
      'expo-font',
      ...(process.platform === 'win32'
        ? [['expo-build-properties', { android: { cmakeVersion: '4.1.2' } }]]
        : ['expo-build-properties']),
    ],
    scheme: 'mobileapp',
  },
};
