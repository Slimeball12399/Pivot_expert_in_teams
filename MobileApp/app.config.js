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
        backgroundColor: '#FFFFFF',
        foregroundImage: './assets/images/android-icon-foreground.png',
        backgroundImage: './assets/images/android-icon-background.png',
        monochromeImage: './assets/images/android-icon-monochrome.png',
      },
      softwareKeyboardLayoutMode: 'pan',
      package: 'com.powerzamp.pivot',
      permissions: [
        'android.permission.BLUETOOTH_SCAN',
        'android.permission.BLUETOOTH_CONNECT',
        'android.permission.ACCESS_FINE_LOCATION',
      ],
    },
    plugins: [
      'expo-router',
      'expo-status-bar',
      'expo-secure-store',
      'expo-font',
      ['@orbital-systems/react-native-esp-idf-provisioning', { transport: 'ble', neverForLocation: true }],
      '@config-plugins/react-native-webrtc',
      ...(process.platform === 'win32'
        ? [['expo-build-properties', { android: { cmakeVersion: '4.1.2' } }]]
        : ['expo-build-properties']),
    ],
    scheme: 'mobileapp',
  },
};
