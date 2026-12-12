# FuelWise AI — Cross-Platform Build & Shareable Deployment Guide

## 1. Hosting Options, Costs & Limitations

| Component | Recommended Free/Student Hosting | Costs & Limitations |
| :--- | :--- | :--- |
| **FastAPI Backend + ML** | **Render.com** (`render.yaml` + `Dockerfile`) or **Railway** / **Fly.io** | Render Free Web Service sleeps after 15 min of inactivity (~30–50s cold-start wakeup). Render Free Postgres expires after 30 days on the free tier; use Railway/Supabase/Neon free Postgres for longer persistence. |
| **Flutter Web Demo** | **Netlify**, **Cloudflare Pages**, or **Firebase Hosting** | Free HTTPS static hosting with custom/shareable `.netlify.app` / `.pages.dev` URLs; no cold starts. |
| **Google Maps APIs** | **Google Cloud Platform** | Monthly \$200 free credit covers student demos; requires billing enabled on GCP and strict key restrictions. |

---

## 2. Step-by-Step Backend Deployment (Render.com)

1. Push the `fuelwise_ai` repository to a private or public GitHub repository (ensure `.env` and `*.jks` are never committed).
2. In Render Dashboard → **New** → **Blueprint**, connect the repo and select `render.yaml`.
3. Set secret environment variables in Render:
   - `GOOGLE_MAPS_API_KEY` (server-restricted key for Routes, Places, Geocoding)
   - `FUEL_PRICE_API_KEY` (optional)
4. Verify your deployed backend URL:
   ```
   https://<your-backend>.onrender.com/health
   ```

---

## 3. Step-by-Step Shareable Web Demo Deployment

1. Build the Flutter web bundle pointed at your deployed HTTPS backend:
   ```powershell
   cd C:\Users\VINODKUMAR\.gemini\antigravity\scratch\fuelwise_ai\frontend
   C:\flutter\bin\flutter.bat build web --release --pwa-strategy=none `
     --dart-define=ENV=production `
     --dart-define=API_BASE_URL=https://<your-backend>.onrender.com `
     --dart-define=GOOGLE_MAPS_API_KEY=<YOUR_WEB_RESTRICTED_MAPS_KEY>
   ```
   *(If enabling Google Maps Web tiles, also uncomment the `<script>` tag in `frontend/web/index.html` with your HTTP-referrer-restricted Web key.)*
2. Deploy `frontend/build/web/` to Netlify Drop, Cloudflare Pages, or Firebase Hosting.
3. Generate a faculty-ready QR page for your live URL:
   ```powershell
   python docs/generate_qr.py https://<your-demo-url>
   ```

---

## 4. Android APK & Play Store AAB Build Instructions

*(Requires Android Studio / Android SDK API 34 and Java JDK 17 installed locally.)*

1. Set your Android-restricted Google Maps SDK key in `frontend/android/local.properties`:
   ```properties
   GOOGLE_MAPS_API_KEY=your_android_restricted_key
   ```
2. **Debug APK**:
   ```powershell
   flutter build apk --debug --dart-define=ENV=production --dart-define=API_BASE_URL=https://<your-backend>.onrender.com
   ```
3. **Signed Release APK (for direct phone sharing)** & **AAB (for Google Play)**:
   - Generate keystore:
     ```powershell
     keytool -genkey -v -keystore fuelwise-release.jks -keyalg RSA -keysize 2048 -validity 10000 -alias fuelwise
     ```
   - Build Release APK:
     ```powershell
     flutter build apk --release --dart-define=ENV=production --dart-define=API_BASE_URL=https://<your-backend>.onrender.com
     ```
   - Build Android App Bundle (AAB):
     ```powershell
     flutter build appbundle --release --dart-define=ENV=production --dart-define=API_BASE_URL=https://<your-backend>.onrender.com
     ```

---

## 5. iOS Build & TestFlight Instructions (Requires macOS + Xcode)

The `frontend/ios/` project is already configured (`CFBundleDisplayName`: `FuelWise AI`, `NSLocationWhenInUseUsageDescription`, `GMSApiKey`, `AppDelegate.swift`, `1024x1024` app icon).

Because Apple requires **macOS and Xcode** to compile and sign iOS binaries, complete the iOS build on a Mac or via **Codemagic CI/CD**:
1. On macOS with Xcode 15+ and CocoaPods:
   ```bash
   cd frontend/ios && pod install && cd ..
   flutter build ipa --release \
     --dart-define=ENV=production \
     --dart-define=API_BASE_URL=https://<your-backend>.onrender.com
   ```
2. Open `build/ios/archive/Runner.xcarchive` in Xcode Organizer (or use Transporter) to upload to **App Store Connect → TestFlight** for faculty iPhone testing.
3. On Windows without a Mac, connect your GitHub repo to **Codemagic** (free macOS M2 build minutes) to run the exact `flutter build ipa` command above in the cloud.
