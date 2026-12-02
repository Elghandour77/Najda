# NAJDA driver app (Flutter, Android)

```bash
flutter create --org eg.najda --platforms android .   # generates android/ around lib/ and pubspec.yaml
flutter pub get
flutter run                                           # phone connected by USB, same Wi-Fi as the backend
```

Add to `android/app/src/main/AndroidManifest.xml` inside `<manifest>`:

```xml
<uses-permission android:name="android.permission.INTERNET"/>
<uses-permission android:name="android.permission.BLUETOOTH_SCAN" android:usesPermissionFlags="neverForLocation"/>
<uses-permission android:name="android.permission.BLUETOOTH_CONNECT"/>
<uses-permission android:name="android.permission.ACCESS_FINE_LOCATION"/>
```
and on `<application>` add `android:usesCleartextTraffic="true"` (the demo server is plain ws://).
Set `minSdkVersion 21` in `android/app/build.gradle`.

In the app: server = `ws://<laptop IP>:8000`, vehicle = `phone-1` (or `phone-2`). Press "تجربة التنبيه" to test the voice.
Arabic voice: install Google "Speech Services" and the Arabic voice on the phone if it is silent.
